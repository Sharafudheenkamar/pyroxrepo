"""Hybrid evidence + rule engine (Phase 5, MASTER_PROMPT section 5.5).

Combines three *separate* evidence sources:

1. **Visual** -- YOLO class + raw confidence (object-level only; a
   bottle is never assumed to be PET).
2. **OCR** -- raw text, normalized resin code + raw confidence.
3. **User declaration / manual review** -- optional human input.

Decision rules (versioned via ``RULES_VERSION``):

* Manual confirmation wins and is recorded as provenance
  ``human_confirmed``.
* A conflict (declared vs OCR resin, or non-plastic visual vs a resin
  marking) -> ``conflicting``, unknown + human review. A weak OCR
  string can never silently override stronger evidence.
* OCR absence / no detection with nothing else -> no evidence. Missing
  OCR is **never** treated as evidence against a polymer.
* Visual-only at or above the provisional threshold is a usable broad
  object category (``incomplete`` but not unknown); below it -> unknown
  + review.
* ``classification_confidence`` stays ``None``: no calibrated method
  exists yet. The optional ``heuristic_score`` is explicitly labelled
  uncalibrated and raw confidences are kept separate.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .ocr_adapter import OcrResult
from .resin_codes import best_resin_match, find_resin_matches, normalize_declared_resin
from .types import DetectionResult, ModelStatus

#: Version of these hand-written rules; recorded with every result.
RULES_VERSION = "rules-v1"
#: Default provisional threshold; clearly not scientifically validated.
DEFAULT_THRESHOLD = 0.55
DEFAULT_THRESHOLD_VERSION = "provisional-v1"

#: Combined-score weights (documented, deliberately conservative) --
#: the result is labelled "heuristic score (uncalibrated)".
_HEURISTIC_VISUAL_WEIGHT = 0.6
_HEURISTIC_OCR_WEIGHT = 0.4

#: Labels that mean "not a plastic object". Class ids are deliberately
#: NOT used here: the shipped weights expose a seven-class polymer map
#: (``1-PET`` ... ``7-OTHER``), so a hardcoded id would misread e.g.
#: class 5 (``6-PS``) as non-plastic.
NON_PLASTIC_LABELS = frozenset(
    {"non_plastic_unknown", "non-plastic", "non_plastic"}
)

#: Raw detector labels -> canonical polymer codes. The shipped YOLO
#: weights use numbered labels (``1-PET``, ``5-PP`` ...); legacy
#: object-only labels are accepted as well.
_POLYMER_LABELS: dict[str, str] = {
    "PET": "PET",
    "PETE": "PET",
    "HDPE": "HDPE",
    "PVC": "PVC",
    "LDPE": "LDPE",
    "LLDPE": "LLDPE",
    "PP": "PP",
    "PS": "PS",
    "OTHER": "OTHER",
    "OTHER PLASTIC OBJECT": "OTHER",
    "OTHER PLASTIC": "OTHER",
}

_LEADING_CLASS_NUMBER = re.compile(r"^\d+\s*[-_ ]\s*")


def normalize_polymer_label(label: str | None) -> str | None:
    """Map a detector label to a supported polymer code, or None.

    ``1-PET``/``PETE`` -> ``PET``; ``7-OTHER`` and the legacy
    ``other_plastic_object`` -> ``OTHER``. Object-level labels such as
    ``plastic_bottle`` and ``non_plastic_unknown`` return None: they do
    not identify a polymer.
    """
    if not label:
        return None
    text = _LEADING_CLASS_NUMBER.sub("", label.strip().upper())
    text = text.replace("_", " ").strip()
    return _POLYMER_LABELS.get(text)

EVIDENCE_CONSISTENT = "consistent"
EVIDENCE_CONFLICTING = "conflicting"
EVIDENCE_INCOMPLETE = "incomplete"
EVIDENCE_NO_DETECTION = "no_detection"
EVIDENCE_MANUAL_REVIEW = "manual_review"

HEURISTIC_SCORE_LABEL = "heuristic score (uncalibrated)"


@dataclass(frozen=True)
class HybridDecision:
    """Structured decision output -- MASTER_PROMPT section 5.5 fields."""

    predicted_category: str
    yolo_class: str | None
    yolo_confidence: float | None
    #: Canonical polymer code read from the detector label (or None).
    visual_polymer_code: str | None
    ocr_text: str | None
    ocr_resin_code: str | None
    ocr_confidence: float | None
    manual_resin_code: str | None  # human-confirmed resin (never OCR's)
    evidence_status: str
    classification_confidence: float | None  # None: not calibrated
    is_unknown: bool
    unknown_reason: str | None
    model_version: str
    recommendation: str
    needs_human_review: bool
    # --- extras: provenance + reproducibility (section 5.6) ---
    heuristic_score: float | None
    heuristic_score_label: str
    threshold_value: float
    threshold_version: str
    threshold_provisional: bool
    rules_version: str
    provenance: dict
    detail: str

    def to_dict(self) -> dict:
        return {
            "predicted_category": self.predicted_category,
            "yolo_class": self.yolo_class,
            "yolo_confidence": (
                round(self.yolo_confidence, 6)
                if self.yolo_confidence is not None
                else None
            ),
            "visual_polymer_code": self.visual_polymer_code,
            "ocr_text": self.ocr_text,
            "ocr_resin_code": self.ocr_resin_code,
            "ocr_confidence": (
                round(self.ocr_confidence, 6)
                if self.ocr_confidence is not None
                else None
            ),
            "manual_resin_code": self.manual_resin_code,
            "evidence_status": self.evidence_status,
            "classification_confidence": self.classification_confidence,
            "is_unknown": self.is_unknown,
            "unknown_reason": self.unknown_reason,
            "model_version": self.model_version,
            "recommendation": self.recommendation,
            "needs_human_review": self.needs_human_review,
            "heuristic_score": (
                round(self.heuristic_score, 6)
                if self.heuristic_score is not None
                else None
            ),
            "heuristic_score_label": self.heuristic_score_label,
            "threshold_value": self.threshold_value,
            "threshold_version": self.threshold_version,
            "threshold_provisional": self.threshold_provisional,
            "rules_version": self.rules_version,
            "provenance": self.provenance,
            "detail": self.detail,
        }


class HybridDecisionService:
    """Configurable, testable rule engine (no ML of its own)."""

    def __init__(
        self,
        threshold: float | None = None,
        threshold_version: str | None = None,
        rules_version: str | None = None,
    ) -> None:
        # Lazy settings reads so unit tests can run without Django
        # configured by passing values explicitly.
        self._threshold = threshold
        self._threshold_version = threshold_version
        self._rules_version = rules_version

    @property
    def threshold(self) -> float:
        if self._threshold is None:
            try:
                from django.conf import settings

                self._threshold = float(
                    getattr(
                        settings,
                        "CLASSIFICATION_UNKNOWN_THRESHOLD",
                        DEFAULT_THRESHOLD,
                    )
                )
            except Exception:  # ImproperlyConfigured: standalone scripts
                self._threshold = DEFAULT_THRESHOLD
        return self._threshold

    @property
    def threshold_version(self) -> str:
        if self._threshold_version is None:
            try:
                from django.conf import settings

                self._threshold_version = str(
                    getattr(
                        settings,
                        "CLASSIFICATION_THRESHOLD_VERSION",
                        DEFAULT_THRESHOLD_VERSION,
                    )
                )
            except Exception:  # ImproperlyConfigured: standalone scripts
                self._threshold_version = DEFAULT_THRESHOLD_VERSION
        return self._threshold_version

    @property
    def rules_version(self) -> str:
        if self._rules_version is None:
            try:
                from django.conf import settings

                self._rules_version = str(
                    getattr(
                        settings, "CLASSIFICATION_RULES_VERSION", RULES_VERSION
                    )
                )
            except Exception:  # ImproperlyConfigured: standalone scripts
                self._rules_version = RULES_VERSION
        return self._rules_version

    # ------------------------------------------------------------------
    def decide(
        self,
        *,
        yolo: DetectionResult | None,
        ocr: OcrResult | None,
        declared_resin: str | None = None,
        manual_category: str | None = None,
        manual_resin: str | None = None,
    ) -> HybridDecision:
        threshold = self.threshold
        visual = _best_visual(yolo) if yolo is not None else None
        visual_ready = yolo is not None and yolo.status is ModelStatus.READY
        visual_plastic = visual is not None and not _is_non_plastic(visual)
        visual_polymer = _visual_polymer(visual) if visual_plastic else None
        # "OTHER" is a valid broad plastic class but cannot corroborate
        # (or contradict) a specific polymer marking.
        visual_specific = (
            visual_polymer if visual_polymer and visual_polymer != "OTHER" else None
        )

        ocr_ready = ocr is not None and ocr.status is ModelStatus.READY
        ocr_code, ocr_text, ocr_conf = _best_ocr_evidence(ocr)

        declared_code = normalize_declared_resin(declared_resin)
        manual_code = normalize_declared_resin(manual_resin)

        yolo_version = _model_version(yolo)
        ocr_version = _model_version(ocr)
        model_version = f"yolo={yolo_version}|ocr={ocr_version}"

        base = dict(
            yolo_class=visual.label if visual else None,
            yolo_confidence=visual.confidence if visual else None,
            visual_polymer_code=visual_polymer,
            ocr_text=ocr_text,
            ocr_resin_code=ocr_code,
            ocr_confidence=ocr_conf,
            manual_resin_code=None,
            classification_confidence=None,  # never without calibration
            model_version=model_version,
            threshold_value=threshold,
            threshold_version=self.threshold_version,
            threshold_provisional=True,
            rules_version=self.rules_version,
            heuristic_score_label=HEURISTIC_SCORE_LABEL,
            provenance={
                "yolo": "model_predicted" if visual_ready else "none",
                "ocr": "model_predicted" if ocr_ready else "none",
                "declared_resin": "user_entered" if declared_code else "none",
                "manual_resin": "human_confirmed" if manual_code else "none",
                "predicted_category": "rule_derived",
                "recommendation": "rule_derived",
                "heuristic_score": "heuristic_score",
            },
        )
        heuristic = _heuristic_score(
            visual.confidence if visual else None, ocr_conf
        )

        # --- 1) Manual confirmation wins ------------------------------
        if manual_category or manual_code:
            predicted = manual_category or visual_polymer or (
                visual.label if visual else None
            ) or "unknown"
            is_unknown = predicted == "unknown"
            decision = dict(
                base,
                predicted_category=predicted,
                manual_resin_code=manual_code,
                evidence_status=EVIDENCE_MANUAL_REVIEW,
                is_unknown=is_unknown,
                unknown_reason="manual_category_missing" if is_unknown else None,
                recommendation="confirmed",
                needs_human_review=False,
                heuristic_score=heuristic,
                detail=(
                    "manual reviewer confirmation"
                    + ("" if manual_category else "; category not confirmed")
                ),
            )
            decision["provenance"] = {
                **base["provenance"],
                "predicted_category": "human_confirmed",
                "recommendation": "rule_derived",
            }
            return HybridDecision(**decision)

        # --- 2) No evidence at all ------------------------------------
        any_source = bool(visual or ocr_text or ocr_code or declared_code)
        if not any_source:
            if visual_ready:
                ocr_note = (
                    ""
                    if (ocr is None or ocr_ready)
                    else f"; ocr={ocr.status} contributed no evidence"
                )
                decision = dict(
                    base,
                    predicted_category="unknown",
                    evidence_status=EVIDENCE_NO_DETECTION,
                    is_unknown=True,
                    unknown_reason="no_evidence",
                    recommendation="collect_additional_evidence",
                    needs_human_review=True,
                    heuristic_score=heuristic,
                    detail=(
                        "visual detector ran and found no objects; no "
                        f"resin text read{ocr_note} (not a material claim)"
                    ),
                )
            else:
                statuses = (
                    f"yolo={yolo.status if yolo else 'not_run'},"
                    f"ocr={ocr.status if ocr else 'not_run'}"
                )
                decision = dict(
                    base,
                    predicted_category="unknown",
                    evidence_status=EVIDENCE_INCOMPLETE,
                    is_unknown=True,
                    unknown_reason=f"models_unavailable({statuses})",
                    recommendation="manual_intake",
                    needs_human_review=True,
                    heuristic_score=heuristic,
                    detail=(
                        "no model evidence because models are "
                        f"unavailable: {statuses}; not a no-detection"
                    ),
                )
            return HybridDecision(**decision)

        # --- 3) Known conflicts (rules) -------------------------------
        conflicts: list[str] = []
        if declared_code and ocr_code and declared_code != ocr_code:
            conflicts.append(
                f"declared {declared_code} vs OCR {ocr_code}"
            )
        if visual_specific and ocr_code and visual_specific != ocr_code:
            conflicts.append(
                f"visual {visual_specific} vs OCR {ocr_code}"
            )
        if visual_specific and declared_code and visual_specific != declared_code:
            conflicts.append(
                f"visual {visual_specific} vs declared {declared_code}"
            )
        if (
            visual
            and not visual_plastic
            and (ocr_code or declared_code)
        ):
            conflicts.append(
                f"visual '{visual.label}' vs resin "
                f"{ocr_code or declared_code}"
            )
        if conflicts:
            decision = dict(
                base,
                predicted_category=(
                    visual_polymer or (visual.label if visual else "unknown")
                ),
                evidence_status=EVIDENCE_CONFLICTING,
                is_unknown=True,
                unknown_reason="conflicting_evidence",
                recommendation="human_review",
                needs_human_review=True,
                heuristic_score=heuristic,
                detail="conflict: " + "; ".join(conflicts),
            )
            decision["provenance"] = {
                **base["provenance"],
                "predicted_category": "rule_derived",
            }
            return HybridDecision(**decision)

        # --- 4) Sources available and agreeing ------------------------
        corroboration_code = ocr_code or declared_code
        corroboration = bool(corroboration_code)
        if visual and visual_plastic and corroboration:
            confident = (visual.confidence >= threshold) or (
                ocr_conf is not None and ocr_conf >= threshold
            )
            # A numbered polymer detector speaks the same vocabulary as
            # OCR; prefer it. An "OTHER" visual detection carries no
            # polymer information, so a readable resin code is used.
            # Legacy object-only labels keep their object category.
            if visual_polymer is not None:
                predicted = visual_specific or corroboration_code or visual_polymer
            else:
                predicted = visual.label
            decision = dict(
                base,
                predicted_category=predicted,
                evidence_status=EVIDENCE_CONSISTENT,
                is_unknown=not confident,
                unknown_reason=None if confident else "low_confidence",
                recommendation="accept" if confident else "human_review",
                needs_human_review=not confident,
                heuristic_score=heuristic,
                detail=(
                    "visual object evidence and resin evidence agree "
                    "(resin never inferred from shape)"
                ),
            )
            return HybridDecision(**decision)

        if visual and visual_plastic:
            # Visual only: OCR absent is NOT negative evidence.
            confident = visual.confidence >= threshold
            decision = dict(
                base,
                predicted_category=visual_polymer or visual.label,
                evidence_status=EVIDENCE_INCOMPLETE,
                is_unknown=not confident,
                unknown_reason=None if confident else "low_confidence",
                recommendation="accept" if confident else "human_review",
                needs_human_review=not confident,
                heuristic_score=heuristic,
                detail=(
                    "visual-only evidence; no readable marking found "
                    "(absence of OCR is not evidence against any polymer)"
                ),
            )
            return HybridDecision(**decision)

        # Resin evidence without a usable visual detection: the object
        # category is unknown even when the code is readable.
        if ocr_code:
            readable = f"resin code {ocr_code}"
        elif ocr_text:
            readable = "OCR text"
        else:
            readable = f"declared resin {declared_code}"
        if yolo is None or yolo.status is not ModelStatus.READY:
            reason = (
                "models_unavailable"
                f"(yolo={yolo.status if yolo else 'not_run'})"
            )
        else:
            reason = "missing_visual_evidence"
        decision = dict(
            base,
            predicted_category="unknown",
            evidence_status=EVIDENCE_INCOMPLETE,
            is_unknown=True,
            unknown_reason=reason,
            recommendation="human_review",
            needs_human_review=True,
            heuristic_score=heuristic,
            detail=(
                f"{readable} available but no usable visual detection; "
                "category unknown, review required"
            ),
        )
        return HybridDecision(**decision)


# --- helpers ---------------------------------------------------------
def _is_non_plastic(detection) -> bool:
    return str(detection.label).strip().lower() in NON_PLASTIC_LABELS


def _visual_polymer(detection) -> str | None:
    return normalize_polymer_label(detection.label)


def _best_visual(yolo: DetectionResult | None):
    """Strongest detection, preferring plastic over non-plastic."""
    if yolo is None or not yolo.is_ready or not yolo.detections:
        return None
    plastic = [d for d in yolo.detections if not _is_non_plastic(d)]
    pool = plastic or list(yolo.detections)
    return max(pool, key=lambda d: d.confidence)


def _best_ocr_evidence(ocr: OcrResult | None):
    """(resin_code, raw_text, confidence) of the strongest OCR line."""
    if ocr is None or not ocr.is_ready or not ocr.observations:
        return None, None, None
    matches: list[tuple] = []
    for obs in ocr.observations:
        found = find_resin_matches(obs.raw_text)
        best = best_resin_match(found)
        if best:
            matches.append((obs, best))
    if matches:
        obs, match = max(matches, key=lambda pair: pair[0].confidence)
        return match.resin_code, obs.raw_text, obs.confidence
    # Text without a supported code still counts as an observation.
    strongest = max(ocr.observations, key=lambda obs: obs.confidence)
    return None, strongest.raw_text, strongest.confidence


def _model_version(source) -> str:
    if source is None:
        return "not_run"
    if getattr(source, "model_version", None):
        return str(source.model_version)
    return str(getattr(source, "status", "unknown"))


def _heuristic_score(visual_conf: float | None, ocr_conf: float | None):
    """Weighted blend of raw confidences -- ALWAYS labelled heuristic."""
    if visual_conf is not None and ocr_conf is not None:
        return (
            _HEURISTIC_VISUAL_WEIGHT * visual_conf
            + _HEURISTIC_OCR_WEIGHT * ocr_conf
        )
    if visual_conf is not None:
        return visual_conf
    if ocr_conf is not None:
        return ocr_conf
    return None
