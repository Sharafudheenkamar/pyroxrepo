"""Resin-code normalization from OCR text (Phase 5, plan section 4).

Rules:

* The raw OCR text is **never modified** -- matches reference it
  unchanged and record every normalization/alias note that was applied.
* Only supported codes are matched: PET(1), HDPE(2), PVC(3),
  LDPE(4), PP(5), PS(6), OTHER(7).
* Letter codes must be whole tokens (``APP`` never matches ``PP``);
  full words (``POLYPROPYLENE`` ...) count as legible markings.
* A bare digit 1-7 on its own is far too weak to count as evidence --
  numbers only attach to a letter/word code or to ``7 OTHER``.
* OCR absence or "no match" simply means no resin evidence; it is
  never evidence against a polymer.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

#: letter code -> standard resin number (ASTM/ISO chasing-arrows map).
RESIN_NUMBERS: dict[str, int] = {
    "PET": 1,
    "HDPE": 2,
    "PVC": 3,
    "LDPE": 4,
    "PP": 5,
    "PS": 6,
    "OTHER": 7,
}

#: exact-token aliases -> canonical code (notes record the alias).
TOKEN_ALIASES: dict[str, str] = {
    "PET": "PET",
    "PETE": "PET",
    "HDPE": "HDPE",
    "PVC": "PVC",
    "LDPE": "LDPE",
    "PP": "PP",
    "PS": "PS",
}

#: unambiguous full names (checked against the separator-stripped text).
WORD_ALIASES: dict[str, str] = {
    "POLYETHYLENETEREPHTHALATE": "PET",
    "POLYPROPYLENE": "PP",
    "POLYSTYRENE": "PS",
    "POLYVINYLCHLORIDE": "PVC",
}

#: "P.P" / "P-P" / "P P" style letter pairs that OCRs from "PP".
_PP_SEPARATED = re.compile(r"\bP[ .\-]?P\b")

_TOKEN_RE = re.compile(r"[A-Z0-9]+")
_DIGIT_RE = re.compile(r"(?<!\d)([1-7])(?!\d)")


@dataclass(frozen=True)
class ResinMatch:
    """One resin code found in one raw OCR string."""

    raw_text: str  # verbatim OCR output, never modified
    resin_code: str  # PET/HDPE/PVC/LDPE/PP/PS/OTHER
    resin_number: int | None  # standard number of the code (1-7); any
    # disagreeing printed digit is recorded in notes, letters win
    match_kind: str  # "letter" | "word" | "digit"
    notes: tuple[str, ...]  # alias/normalization applied (provenance)


def _note_for(code: str, source: str) -> str | None:
    if source == code:
        return None
    return f"normalized {source} -> {code}"


def find_resin_matches(raw_text: str) -> list[ResinMatch]:
    """All supported resin codes in one OCR string (usually 0 or 1)."""
    text = raw_text or ""
    upper = text.upper()
    # Separators become spaces; compact form catches spaced-out words.
    norm = re.sub(r"[^A-Z0-9]+", " ", upper).strip()
    compact = norm.replace(" ", "")
    tokens = _TOKEN_RE.findall(norm)
    if not tokens:
        return []

    found: dict[str, ResinMatch] = {}

    def add(code: str, kind: str, source: str, note: str | None = None) -> None:
        if code in found:
            return
        notes = [n for n in (_note_for(code, source), note) if n]
        found[code] = ResinMatch(
            raw_text=text,
            resin_code=code,
            resin_number=RESIN_NUMBERS.get(code),  # refined below
            match_kind=kind,
            notes=tuple(notes),
        )

    # 1) Full words (strongest -- legible markings often spell them out).
    for word, code in WORD_ALIASES.items():
        if word in compact:
            add(code, "word", word)

    # 2) Whole-token letter codes (PET, PETE, HDPE, ...).
    for token in tokens:
        code = TOKEN_ALIASES.get(token)
        if code:
            add(code, "letter", token)

    # 3) Separated "P.P"/"P-P" pairs -> PP only (never from "APP").
    if "PP" not in found and _PP_SEPARATED.search(norm):
        add("PP", "letter", "P.P")

    if not found:
        # 4) "7 OTHER" -- the digit plus the literal word, and nothing
        #    weaker than that (bare digits are NOT evidence).
        if "7" in tokens and "OTHER" in tokens:
            add("OTHER", "digit", "7 OTHER")
        if not found:
            return []

    # 5) Attach a corroborating digit to the letter/word matches.
    digits = [int(value) for value in _DIGIT_RE.findall(norm)]
    if digits:
        primary = next(iter(found))
        letter_number = RESIN_NUMBERS[primary]
        if letter_number in digits:
            pass  # consistent: keep standard number (already set)
        elif digits:
            # A digit disagrees with the letter code -- letters win, but
            # the discrepancy is recorded instead of silently dropped.
            existing = found[primary]
            found[primary] = ResinMatch(
                raw_text=existing.raw_text,
                resin_code=existing.resin_code,
                resin_number=existing.resin_number,
                match_kind=existing.match_kind,
                notes=existing.notes
                + (f"digit {digits[0]} disagrees with {primary} standard "
                   f"{letter_number}; letters preferred",),
            )
    return list(found.values())


def best_resin_match(matches: list[ResinMatch]) -> ResinMatch | None:
    """Prefer letter codes over words over digits when several match."""
    priority = {"letter": 0, "word": 1, "digit": 2}
    if not matches:
        return None
    return min(matches, key=lambda m: priority.get(m.match_kind, 9))


def normalize_declared_resin(value: str | None) -> str | None:
    """Normalize a user-declared material to a supported code.

    Returns None when the declaration is empty or unsupported -- an
    unsupported declaration is absent evidence, not an error.
    """
    if not value:
        return None
    matches = find_resin_matches(str(value))
    best = best_resin_match(matches)
    return best.resin_code if best else None
