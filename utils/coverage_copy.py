"""Disclaimers for missing fields in third-party feeds (not brief logic gaps)."""

from __future__ import annotations

from typing import Any, Dict


def coverage_limitations_for(
    company_data: Dict[str, Any],
    evidence_pack: Dict[str, Any] | None = None,
) -> str:
    del evidence_pack  # reserved for segment rows later
    sector = (company_data.get("sector") or "").lower()
    base = (
        "This brief only cites data our connected APIs return. Yahoo Finance, Finnhub, and "
        "SEC companyfacts (entity-wide GAAP) do not supply verified segment revenue splits or "
        "non-GAAP earnings reconciliations in the fields we read, so we do not state them here."
    )
    if "technology" in sector or "communication" in sector:
        return (
            f"{base} "
            "Hyperscaler cloud growth by segment and equity-method investee marks are likewise "
            "not available as audited line items from those feeds."
        )
    return base