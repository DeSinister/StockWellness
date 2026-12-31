"""Human-readable summary of citation gate rejections (for UI + no_rating envelope)."""

from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List

_REASON_LABELS: Dict[str, str] = {
    "no_evidence_ids": "claim had no evidence ids",
    "invalid_evidence_ids": "evidence ids not in this run's catalog",
    "multiples_suppressed_pe_ids": "P/E or PEG sources while multiples were hidden",
    "multiples_suppressed_pe_prose": "P/E or PEG mentioned while multiples were hidden",
    "macro_id_not_in_tape": "macro headline id not in this run's tape",
    "pe_lane_citation_mismatch": "P/E wording without matching valuation evidence",
    "numeric_mismatch_vs_catalog": "numbers in text did not match cited catalog values",
}


def summarize_citation_drops(drop_log: List[Dict[str, Any]]) -> str:
    if not drop_log:
        return ""
    counts = Counter(str(d.get("reason") or "unknown") for d in drop_log)
    parts: List[str] = []
    for reason, n in counts.most_common():
        label = _REASON_LABELS.get(reason, reason.replace("_", " "))
        parts.append(f"{n}× {label}")
    return "Claims removed before publish: " + "; ".join(parts) + "."