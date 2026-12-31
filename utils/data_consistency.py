"""Investor copy must match fields shown on the brief (price, cash flow, growth basis)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from .valuation_prose import _format_usd_billions

_FALSE_MISSING_PRICE = re.compile(
    r"no price history|price history (?:was )?(?:not|unavailable)|"
    r"without price history|no technical(?:s| indicators)?|"
    r"(?:price action|tape) (?:was )?not supplied|nothing in the supplied(?: data)?.*price",
    re.I,
)
_FALSE_MISSING_CASH = re.compile(
    r"no (?:free )?cash flow|(?:free )?cash flow (?:figures?|data) (?:were )?not|"
    r"fcf (?:was )?not supplied|without (?:free )?cash flow|cash flow (?:was )?omitted",
    re.I,
)
_GROWTH_MOMENTUM = re.compile(r"\baccelerat(?:e|ed|ing)|\bdecelerat(?:e|ed|ing)|\bslow(?:ing|ed)\b", re.I)
_REGULATORY_CLAIM = re.compile(
    r"\b(regulat(?:ory|ion)|antitrust|ftc|sec\s+(?:probe|investigation)|"
    r"subpoena|consent decree|compliance enforcement)\b",
    re.I,
)
_REGULATORY_HEADLINE = re.compile(
    r"\b(regulat(?:ory|ion)|antitrust|ftc|sec\s+(?:probe|investigation)|"
    r"lawsuit|subpoena|fine|consent decree|compliance)\b",
    re.I,
)


def _catalog_float(evidence_pack: Dict[str, Any], eid: str) -> Optional[float]:
    for row in evidence_pack.get("catalog") or []:
        if row.get("id") == eid:
            try:
                return float(row.get("value"))
            except (TypeError, ValueError):
                return None
    return None


def price_data_supplied(evidence_pack: Dict[str, Any]) -> bool:
    trend = evidence_pack.get("trend") or {}
    if trend.get("available"):
        return True
    if _catalog_float(evidence_pack, "yahoo.current_price") is not None:
        return True
    for row in evidence_pack.get("catalog") or []:
        if row.get("id") == "trend.summary" and str(row.get("value") or "").strip():
            return True
    return False


def cash_flow_supplied(evidence_pack: Dict[str, Any]) -> bool:
    if _catalog_float(evidence_pack, "yahoo.q.fcf") is not None:
        return True
    if _catalog_float(evidence_pack, "yahoo.q.fcf_ttm") is not None:
        return True
    qs = evidence_pack.get("quarterly_summary") or {}
    return qs.get("fcf") is not None or qs.get("fcf_ttm") is not None


def _split_sentences(text: str) -> List[str]:
    return [p for p in re.split(r"(?<=[.!?])\s+", str(text or "").strip()) if p.strip()]


def scrub_false_missing_data_narrative(
    text: str, evidence_pack: Dict[str, Any]
) -> str:
    """Drop sentences that deny price/cash data when the pack includes them."""
    blob = str(text or "").strip()
    if not blob:
        return blob
    kept: List[str] = []
    for sentence in _split_sentences(blob):
        drop = False
        if price_data_supplied(evidence_pack) and _FALSE_MISSING_PRICE.search(sentence):
            drop = True
        if cash_flow_supplied(evidence_pack) and _FALSE_MISSING_CASH.search(sentence):
            drop = True
        if not drop:
            kept.append(sentence)
    return " ".join(kept).strip()


def false_missing_in_text(text: str, evidence_pack: Dict[str, Any]) -> bool:
    blob = str(text or "")
    if price_data_supplied(evidence_pack) and _FALSE_MISSING_PRICE.search(blob):
        return True
    if cash_flow_supplied(evidence_pack) and _FALSE_MISSING_CASH.search(blob):
        return True
    return False


def compact_verdict_anchors(evidence_pack: Dict[str, Any]) -> str:
    """Always-included facts so the verdict pass cannot claim the tape or FCF are missing."""
    from .trend_analysis import format_trend_for_prompt

    lines = [
        "ANCHOR FACTS (these appear on the published brief; never say they were not supplied):"
    ]
    trend = evidence_pack.get("trend") or {}
    if trend.get("available"):
        summary = format_trend_for_prompt(trend)
        lc = trend.get("last_close")
        lc_bit = f" last close {lc};" if lc is not None else ""
        lines.append(f"- Price tape:{lc_bit} {summary[:360]}")
    spot = evidence_pack.get("spot_price")
    if spot is not None and not trend.get("available"):
        lines.append(f"- Spot price (yahoo.current_price): {spot}")
    qs = evidence_pack.get("quarterly_summary") or {}
    fcf_q = qs.get("fcf")
    if fcf_q is None:
        fcf_q = _catalog_float(evidence_pack, "yahoo.q.fcf")
    capex_q = qs.get("capex")
    if capex_q is None:
        capex_q = _catalog_float(evidence_pack, "yahoo.q.capex")
    if fcf_q is not None:
        lines.append(
            f"- Cash flow: latest quarter FCF about {_format_usd_billions(float(fcf_q))}"
            + (
                f"; capex about {_format_usd_billions(float(capex_q))}"
                if capex_q is not None
                else ""
            )
        )
    elif _catalog_float(evidence_pack, "yahoo.q.fcf_ttm") is not None:
        fcf_ttm = _catalog_float(evidence_pack, "yahoo.q.fcf_ttm")
        lines.append(f"- Cash flow: trailing four-quarter FCF about {_format_usd_billions(fcf_ttm)}")
    return "\n".join(lines)