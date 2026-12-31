"""Disclaimers for missing fields in third-party feeds (not brief logic gaps)."""

from __future__ import annotations

from typing import Any, Dict


def coverage_limitations_for(
    company_data: Dict[str, Any],
    evidence_pack: Dict[str, Any] | None = None,
) -> str:
    del evidence_pack  # reserved for segment rows later
    symbol = (company_data.get("symbol") or "").upper()
    sector = (company_data.get("sector") or "").lower()
    if symbol == "AMZN":
        return "AWS segment growth and adjusted earnings are not covered."
    if "technology" in sector or "communication" in sector:
        return (
            "Segment cloud growth and adjusted (non-GAAP) earnings are not covered "
            "in our Yahoo and SEC entity-wide feeds."
        )
    return (
        "Segment revenue splits and adjusted (non-GAAP) earnings are not covered "
        "in our Yahoo and SEC entity-wide feeds."
    )