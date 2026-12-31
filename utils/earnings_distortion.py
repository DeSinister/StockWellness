"""Trailing other income vs pre-tax income — when P/E may be misleading."""

from __future__ import annotations

from typing import Any, Dict, Optional

DISTORTION_SUPPRESS_THRESHOLD_PCT = 5.0


def _catalog_float(evidence_pack: Dict[str, Any], eid: str) -> Optional[float]:
    for row in evidence_pack.get("catalog") or []:
        if row.get("id") == eid:
            try:
                return float(row.get("value"))
            except (TypeError, ValueError):
                return None
    return None


def other_income_distortion_pct(evidence_pack: Dict[str, Any]) -> Optional[float]:
    """|other income TTM| / |pre-tax income TTM| × 100, or None if not computable."""
    for row in evidence_pack.get("catalog") or []:
        if row.get("id") == "yahoo.q.earnings_distortion_pct":
            try:
                return float(row.get("value"))
            except (TypeError, ValueError):
                pass
            break
    pretax = _catalog_float(evidence_pack, "yahoo.q.pretax_income_ttm")
    other = _catalog_float(evidence_pack, "yahoo.q.other_income_ttm")
    if other is None:
        other = _catalog_float(evidence_pack, "yahoo.q.investment_gains_ttm")
    if pretax in (None, 0) or other is None:
        return None
    return round(abs(other) / abs(pretax) * 100, 2)


def should_suppress_valuation_multiples(evidence_pack: Dict[str, Any]) -> bool:
    pct = other_income_distortion_pct(evidence_pack)
    if pct is None:
        return False
    return pct >= DISTORTION_SUPPRESS_THRESHOLD_PCT


def distortion_check_messages(evidence_pack: Dict[str, Any]) -> list[str]:
    pct = other_income_distortion_pct(evidence_pack)
    if pct is None:
        return ["degraded:pe_distortion_check_incomplete"]
    if pct >= DISTORTION_SUPPRESS_THRESHOLD_PCT:
        return [f"degraded:pe_peg_unreliable_other_income_{pct}pct"]
    return []