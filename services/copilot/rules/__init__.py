"""Deterministic rules (no LLM): fit scoring (FRD FR-MATCH-005 to 007), ported from the proof slice."""
from __future__ import annotations

MATCH, PARTIAL = 0.75, 0.55        # similarity thresholds (FR-MATCH-003, proposed)
STRONG, PARTIAL_BAND = 75, 50      # band thresholds (VAL-08, proposed)
GRAY_LOW = 0.45                    # below this a requirement is a gap without asking the model


def credit(result: str) -> float:
    return {"matched": 1.0, "partial": 0.5}.get(result, 0.0)


def result_from_similarity(sim: float) -> str:
    return "matched" if sim >= MATCH else "partial" if sim >= PARTIAL else "gap"


_ORDER = ["gap", "partial", "matched"]


def apply_verdict(base: str, verdict: str) -> str:
    """Combine the similarity result with the model's re-rank verdict. The model may raise a requirement by one
    level (it can see that a different tool of the same kind counts) but never lower it: on the 3B model a
    "gap" verdict dropped a Power BI line for a "BI tool" requirement. Raise the cap with a stronger model."""
    b, v = _ORDER.index(base), _ORDER.index(verdict)
    return _ORDER[max(b, min(v, b + 1))]


def score_fit(requirements: list[dict], years: float, min_years: float | None,
              strong: int = STRONG, partial: int = PARTIAL_BAND) -> tuple[int, bool, str]:
    """Each requirement dict needs `level` (must|nice) and `result` (matched|partial|gap).
    Weights must=3, nice=1; credit 1.0 / 0.5 / 0.0. Eligibility failure forces the poor band."""
    num = den = 0.0
    for r in requirements:
        weight = 3 if r["level"] == "must" else 1
        num += weight * credit(r["result"])
        den += weight
    score = round(100 * num / den) if den else 0
    eligible = min_years is None or years >= min_years
    band = "poor" if not eligible else "strong" if score >= strong else "partial" if score >= partial else "poor"
    return score, eligible, band
