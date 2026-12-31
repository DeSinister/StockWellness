"""Per-ticker coverage disclaimers (not Microsoft boilerplate on every name)."""

from __future__ import annotations

from typing import Any, Dict


def coverage_limitations_for(
    company_data: Dict[str, Any],
    evidence_pack: Dict[str, Any] | None = None,
) -> str:
    del evidence_pack  # reserved for segment rows later
    sector = (company_data.get("sector") or "").lower()
    base = (
        "Segment revenue growth and non-GAAP earnings adjustments are not covered in this brief."
    )
    if "technology" in sector or "communication" in sector:
        return (
            f"{base} "
            "Hyperscaler cloud growth rates and equity-method investee effects are not verified here."
        )
    return base