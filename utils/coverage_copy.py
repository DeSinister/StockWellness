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
    base = (
        "This brief only cites data our connected APIs return. Yahoo Finance, Finnhub, and "
        "SEC companyfacts (entity-wide GAAP) do not supply verified segment revenue splits or "
        "non-GAAP earnings reconciliations in the fields we read, so we do not state them here."
    )
    extra = ""
    if symbol == "AMZN":
        extra = (
            " AWS segment revenue growth (for example retail vs cloud) is not in Yahoo or "
            "SEC companyfacts entity-wide data we use, so we do not state AWS growth % here."
        )
    elif "technology" in sector or "communication" in sector:
        extra = (
            " Hyperscaler cloud growth by segment and equity-method investee marks are likewise "
            "not available as audited line items from those feeds."
        )
    return f"{base}{extra}"