"""Real FAISS vector index for pyrolysis-plant recommendation.

Academic FAISS implementation (spec section 6). This module is the
ONLY place that talks to ``faiss``; it is a pure adapter (numpy in,
numpy out) with no Django imports, so it is independently testable.

Feature schema -- ONE shared 13-dimension space (spec section 6B)
------------------------------------------------------------------
A plant capability vector and a waste query vector MUST share the same
dimension with meaningful per-dimension semantics before ``IndexFlatL2``
may compare them. Dimensions 0..7 are material dimensions, 8..12 are
operational dimensions; every value is clipped to [0, 1]:

=====  ====================  ==========================  ==========================
  #     Name                  Plant value                 Waste value
=====  ====================  ==========================  ==========================
  0     hdpe                  1 accepts / 0 else          1 present / 0 else
  1     pp                    1 accepts / 0 else          1 present / 0 else
  2     ldpe                  1 accepts / 0 else          1 present / 0 else
  3     lldpe                 1 accepts / 0 else          1 present / 0 else
  4     pet                   1 accepts / 0 else          1 present / 0 else
  5     ps                    1 accepts / 0 else          1 present / 0 else
  6     pvc                   1 accepts / 0 else          1 present / 0 else
  7     other                 1 accepts / 0 else          1 present / 0 else
  8     min_quantity          min_waste_kg / 1000         total_kg / 1000
  9     batch_capacity        batch_capacity_kg / 5000    total_kg / 5000
  10    available_capacity    available_kg / 5000         total_kg / 5000
  11    contamination         limit_percent / 100         contamination_percent / 100
  12    collection_radius     radius_km / 100 (0 when     1.0 when collection is
                              no service)                 required, else 0.0
=====  ====================  ==========================  ==========================

Semantics (why this is mathematically comparable):

* Dimensions 0..7 are "required vs provided" flags in the SAME units
  (binary acceptance vs binary presence). The squared difference is 0
  for an exact match and 1 for a mismatch -- a Hamming-like material
  mismatch penalty over the shared plastic vocabulary.
* Dimensions 8..12 express the SAME physical quantity on both sides
  (kg against kg, percent against percent, km against a collection
  demand flag) after dividing by a FIXED scale constant (never
  data-dependent, so vectors are stable across index rebuilds). They
  measure operating-scale closeness as a SOFT preference only -- every
  hard constraint (min <= total <= batch, available >= total,
  contamination <= limit, radius >= distance) is enforced by the
  eligibility filter BEFORE FAISS runs, so an ineligible plant can
  never be rescued or sunk by these dimensions.
* Normalization to [0, 1] keeps every dimension equally weighted in
  the L2 sum; without it a capacity of 5000 kg would dominate the
  binary material dimensions by orders of magnitude.

``IndexFlatL2`` stores the vectors verbatim and answers queries with
exact brute-force L2 (Euclidean) distances -- no approximation, no
training. Vector row ids map to database plant ids through the JSON
sidecar written next to the index (the DB stays the source of truth;
FAISS only ranks).
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

import faiss
import numpy as np

#: The eight plastic types -- material dimensions 0..7, in order.
PLASTIC_SLUGS: tuple[str, ...] = (
    "hdpe",
    "pp",
    "ldpe",
    "lldpe",
    "pet",
    "ps",
    "pvc",
    "other",
)

#: Fixed normalization scales (documented, never data-dependent).
SCALE_MIN_QUANTITY_KG = 1000.0
SCALE_BATCH_CAPACITY_KG = 5000.0
SCALE_AVAILABLE_CAPACITY_KG = 5000.0
SCALE_CONTAMINATION_PERCENT = 100.0
SCALE_COLLECTION_RADIUS_KM = 100.0

#: Total vector dimension (8 material + 5 operational).
PLANT_FEATURE_DIMENSION = len(PLASTIC_SLUGS) + 5

#: Human-readable schema served with every recommendation/demo page.
FEATURE_SCHEMA: list[dict[str, Any]] = [
    {
        "index": i,
        "name": slug,
        "kind": "material",
        "plant": "1.0 if the plant explicitly accepts this plastic, else 0.0",
        "waste": "1.0 if this plastic is present (> 0 kg), else 0.0",
        "scale": "binary",
    }
    for i, slug in enumerate(PLASTIC_SLUGS)
] + [
    {
        "index": 8,
        "name": "min_quantity",
        "kind": "operational",
        "plant": "min_waste_kg / 1000",
        "waste": "total_kg / 1000",
        "scale": f"0..1 over {SCALE_MIN_QUANTITY_KG:g} kg",
    },
    {
        "index": 9,
        "name": "batch_capacity",
        "kind": "operational",
        "plant": "batch_capacity_kg (fallback daily) / 5000",
        "waste": "total_kg / 5000",
        "scale": f"0..1 over {SCALE_BATCH_CAPACITY_KG:g} kg",
    },
    {
        "index": 10,
        "name": "available_capacity",
        "kind": "operational",
        "plant": "available_kg / 5000",
        "waste": "total_kg / 5000",
        "scale": f"0..1 over {SCALE_AVAILABLE_CAPACITY_KG:g} kg",
    },
    {
        "index": 11,
        "name": "contamination",
        "kind": "operational",
        "plant": "max_contamination_percent / 100",
        "waste": "contamination_percent / 100",
        "scale": "0..1 over 100 %",
    },
    {
        "index": 12,
        "name": "collection",
        "kind": "operational",
        "plant": "collection_radius_km / 100 (0 when no service)",
        "waste": "1.0 when collection is required, else 0.0",
        "scale": "0..1 over 100 km (waste side: demand flag)",
    },
]

INDEX_FILE = "plants.faiss"
META_FILE = "plants_meta.json"


def _clip(values: Iterable[float]) -> np.ndarray:
    """float32 row clipped to [0, 1] (fixed scales can overflow)."""
    row = np.asarray(list(values), dtype=np.float32)
    np.clip(row, 0.0, 1.0, out=row)
    return row


def plant_feature_vector(
    *,
    accepts: set[str],
    min_waste_kg: float,
    batch_capacity_kg: float,
    available_kg: float,
    max_contamination_percent: float,
    collection_radius_km: float,
    provides_collection_service: bool,
) -> np.ndarray:
    """Build the 13-dim capability vector for one plant (see schema)."""
    accepts = {s.lower() for s in accepts}
    material = [1.0 if slug in accepts else 0.0 for slug in PLASTIC_SLUGS]
    radius = (
        float(collection_radius_km or 0.0)
        if provides_collection_service
        else 0.0
    )
    return _clip(
        material
        + [
            float(min_waste_kg or 0.0) / SCALE_MIN_QUANTITY_KG,
            float(batch_capacity_kg or 0.0) / SCALE_BATCH_CAPACITY_KG,
            float(available_kg or 0.0) / SCALE_AVAILABLE_CAPACITY_KG,
            float(max_contamination_percent or 0.0)
            / SCALE_CONTAMINATION_PERCENT,
            radius / SCALE_COLLECTION_RADIUS_KM,
        ]
    )


def waste_feature_vector(
    *,
    present: set[str],
    total_kg: float,
    contamination_percent: float,
    collection_required: bool,
) -> np.ndarray:
    """Build the 13-dim query vector for one waste submission."""
    present = {s.lower() for s in present}
    material = [1.0 if slug in present else 0.0 for slug in PLASTIC_SLUGS]
    return _clip(
        material
        + [
            float(total_kg) / SCALE_MIN_QUANTITY_KG,
            float(total_kg) / SCALE_BATCH_CAPACITY_KG,
            float(total_kg) / SCALE_AVAILABLE_CAPACITY_KG,
            float(contamination_percent or 0.0)
            / SCALE_CONTAMINATION_PERCENT,
            1.0 if collection_required else 0.0,
        ]
    )


def content_hash(rows: Sequence[tuple[int, np.ndarray]]) -> str:
    """Stable hash of the indexed plant ids + vectors (rebuild key)."""
    digest = hashlib.sha256()
    for plant_id, vector in sorted(rows, key=lambda r: r[0]):
        digest.update(str(int(plant_id)).encode())
        digest.update(np.ascontiguousarray(vector, dtype=np.float32).tobytes())
    return digest.hexdigest()


class FaissPlantIndex:
    """Persistent ``faiss.IndexFlatL2`` over plant vectors.

    * ``ensure(rows)`` rebuilds only when the content hash, the
      dimension or the file state changed (handles plant create /
      update / delete / deactivation transparently).
    * ``search(query, k)`` returns ``[(plant_id, l2_distance), ...]``
      in ascending L2 order; an empty index returns ``[]`` honestly.
    * Row ids map to plant ids through the JSON sidecar -- deleting a
      plant removes its row on the next rebuild.
    """

    def __init__(self, index_dir: str | Path, dimension: int = PLANT_FEATURE_DIMENSION):
        self.index_dir = Path(index_dir)
        self.dimension = int(dimension)
        self.index_path = self.index_dir / INDEX_FILE
        self.meta_path = self.index_dir / META_FILE
        self._index: faiss.IndexFlatL2 | None = None
        self._mapping: dict[int, int] = {}  # row -> plant id
        self._meta: dict[str, Any] = {}

    # --- persistence -------------------------------------------------
    def _load(self) -> bool:
        """Load index + sidecar from disk. False when unusable."""
        if not (self.index_path.exists() and self.meta_path.exists()):
            return False
        try:
            with open(self.meta_path, encoding="utf-8") as fh:
                meta = json.load(fh)
            index = faiss.read_index(str(self.index_path))
        except (OSError, RuntimeError, ValueError, json.JSONDecodeError):
            return False
        if index.d != self.dimension or index.ntotal == 0:
            return False
        if int(meta.get("dimension", -1)) != self.dimension:
            return False
        mapping = {int(k): int(v) for k, v in meta.get("mapping", {}).items()}
        if len(mapping) != index.ntotal:
            return False
        self._index = index
        self._mapping = mapping
        self._meta = meta
        return True

    def _save(self) -> None:
        """Atomically write index + sidecar (temp file + replace)."""
        self.index_dir.mkdir(parents=True, exist_ok=True)
        tmp_index = self.index_dir / (INDEX_FILE + ".tmp")
        faiss.write_index(self._index, str(tmp_index))
        os.replace(tmp_index, self.index_path)
        tmp_meta = self.meta_path.with_suffix(".json.tmp")
        with open(tmp_meta, "w", encoding="utf-8") as fh:
            json.dump(self._meta, fh, indent=2, sort_keys=True)
        os.replace(tmp_meta, self.meta_path)

    # --- build / refresh ---------------------------------------------
    def ensure(
        self, rows: Sequence[tuple[int, np.ndarray]]
    ) -> dict[str, Any]:
        """Load or rebuild so the index matches ``rows`` exactly.

        Returns a status dict (``rebuilt``, ``count``,
        ``content_hash``, ``dimension``, ``skipped_invalid``).
        """
        wanted_hash = content_hash(rows) if rows else ""
        if (
            self._index is not None
            and self._meta.get("content_hash") == wanted_hash
        ):
            return self._status(rebuilt=False, skipped_invalid=0)
        if self._load() and self._meta.get("content_hash") == wanted_hash:
            return self._status(rebuilt=False, skipped_invalid=0)

        valid: list[tuple[int, np.ndarray]] = []
        skipped = 0
        for plant_id, vector in rows:
            vec = np.asarray(vector, dtype=np.float32).reshape(-1)
            if vec.shape[0] != self.dimension or not np.all(np.isfinite(vec)):
                skipped += 1  # invalid vector: never indexed, counted
                continue
            valid.append((int(plant_id), vec))

        index = faiss.IndexFlatL2(self.dimension)
        if valid:
            matrix = np.vstack([v for _, v in valid]).astype(np.float32)
            index.add(matrix)
        self._index = index
        self._mapping = {row: pid for row, (pid, _) in enumerate(valid)}
        self._meta = {
            "dimension": self.dimension,
            "count": int(index.ntotal),
            "content_hash": wanted_hash,
            "built_at": datetime.now(timezone.utc).isoformat(),
            "mapping": {str(k): v for k, v in self._mapping.items()},
        }
        if valid or self.index_path.exists() or self.meta_path.exists():
            self._save()
        return self._status(rebuilt=True, skipped_invalid=skipped)

    # --- search -------------------------------------------------------
    def search(
        self, query: np.ndarray, k: int
    ) -> list[tuple[int, float]]:
        """Exact L2 search -> ``[(plant_id, distance), ...]``.

        Returns ``[]`` for an empty index or ``k <= 0``. Distances are
        RAW ``IndexFlatL2`` squared L2 values -- never converted to a
        percentage here or by any caller.
        """
        if self._index is None and not self._load():
            return []
        if self._index.ntotal == 0 or k <= 0:
            return []
        vec = np.asarray(query, dtype=np.float32).reshape(1, -1)
        if vec.shape[1] != self.dimension:
            raise ValueError(
                f"Query dimension {vec.shape[1]} does not match index "
                f"dimension {self.dimension}."
            )
        if not np.all(np.isfinite(vec)):
            raise ValueError("Query vector contains NaN or infinity.")
        k = min(int(k), int(self._index.ntotal))
        distances, ids = self._index.search(vec, k)
        out: list[tuple[int, float]] = []
        for row, distance in zip(ids[0].tolist(), distances[0].tolist()):
            if row < 0:
                continue
            plant_id = self._mapping.get(int(row))
            if plant_id is None:
                continue  # orphan row: mapping is authoritative
            out.append((plant_id, float(distance)))
        return out

    # --- status -------------------------------------------------------
    def _status(self, *, rebuilt: bool, skipped_invalid: int) -> dict[str, Any]:
        count = int(self._index.ntotal) if self._index is not None else 0
        return {
            "dimension": self.dimension,
            "count": count,
            "rebuilt": rebuilt,
            "skipped_invalid": skipped_invalid,
            "content_hash": self._meta.get("content_hash", ""),
            "built_at": self._meta.get("built_at"),
            "index_file": str(self.index_path),
            "empty": count == 0,
        }

    def status(self) -> dict[str, Any]:
        if self._index is None:
            self._load()
        if self._index is None:
            return {
                "dimension": self.dimension,
                "count": 0,
                "rebuilt": False,
                "skipped_invalid": 0,
                "content_hash": "",
                "built_at": None,
                "index_file": str(self.index_path),
                "empty": True,
            }
        return self._status(rebuilt=False, skipped_invalid=0)


__all__ = [
    "FEATURE_SCHEMA",
    "FaissPlantIndex",
    "PLANT_FEATURE_DIMENSION",
    "PLASTIC_SLUGS",
    "content_hash",
    "plant_feature_vector",
    "waste_feature_vector",
]
