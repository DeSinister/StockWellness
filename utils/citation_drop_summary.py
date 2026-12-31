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


def investor_facing_drop_summary(drop_log: List[Dict[str, Any]]) -> str:
    """Plain-language thesis cleanup; technical reasons stay in citation_drop_log."""
    if not drop_log:
        return ""
    counts = Counter(str(d.get("reason") or "unknown") for d in drop_log)
    parts: List[str] = []
    pe_n = counts.get("multiples_suppressed_pe_ids", 0) + counts.get(
        "multiples_suppressed_pe_prose", 0
    )
    if pe_n:
        unit = "line" if pe_n == 1 else "lines"
        parts.append(
            f"We removed {pe_n} thesis {unit} that used trailing P/E or PEG while those "
            "multiples were hidden (other income may distort GAAP earnings on this name)."
        )
    n_num = counts.get("numeric_mismatch_vs_catalog", 0)
    if n_num:
        unit = "line" if n_num == 1 else "lines"
        parts.append(
            f"We removed {n_num} thesis {unit} whose numbers did not match our Yahoo/SEC "
            "snapshot for the cited sources."
        )
    for reason, n in counts.most_common():
        if reason in (
            "multiples_suppressed_pe_ids",
            "multiples_suppressed_pe_prose",
            "numeric_mismatch_vs_catalog",
        ):
            continue
        unit = "line" if n == 1 else "lines"
        if reason == "invalid_evidence_ids":
            parts.append(
                f"We removed {n} thesis {unit} that pointed at sources missing from this run."
            )
        elif reason == "macro_id_not_in_tape":
            parts.append(
                f"We removed {n} thesis {unit} that cited macro headlines not in section IV."
            )
        elif reason == "pe_lane_citation_mismatch":
            parts.append(
                f"We removed {n} thesis {unit} with valuation wording that did not match the cited data."
            )
    return " ".join(parts)