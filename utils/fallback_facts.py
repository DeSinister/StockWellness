"""Deterministic fact lines when citation gate removes all claims (No rating stays)."""

from __future__ import annotations

from typing import Any, Dict, List


def _cat(evidence_pack: Dict[str, Any], eid: str) -> Any:
    for row in evidence_pack.get("catalog") or []:
        if row.get("id") == eid:
            return row.get("value")
    return None


def build_fallback_facts(evidence_pack: Dict[str, Any]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    q_rev = _cat(evidence_pack, "yahoo.q.revenue_yoy_pct")
    if q_rev is not None:
        out.append(
            {
                "text": f"Latest quarter revenue grew about {q_rev}% year over year (Yahoo quarterly filing).",
                "role": "driver",
                "evidence_ids": ["yahoo.q.revenue_yoy_pct"],
            }
        )
    margin = _cat(evidence_pack, "yahoo.q.op_margin_pct")
    if margin is not None:
        out.append(
            {
                "text": f"Latest quarter operating margin was about {margin}% (Yahoo).",
                "role": "driver",
                "evidence_ids": ["yahoo.q.op_margin_pct"],
            }
        )
    eps_g = _cat(evidence_pack, "yahoo.eps_growth_fy_consensus")
    if eps_g is not None:
        out.append(
            {
                "text": f"Consensus fiscal-year EPS growth vs last filed GAAP year is about {eps_g}% (not like-for-like GAAP vs consensus).",
                "role": "driver",
                "evidence_ids": ["yahoo.eps_growth_fy_consensus"],
            }
        )
    fcf = _cat(evidence_pack, "yahoo.q.fcf")
    if fcf is not None:
        out.append(
            {
                "text": "Free cash flow in the latest quarter is in the evidence grid; compare to revenue and capex before leaning on earnings alone.",
                "role": "risk",
                "evidence_ids": ["yahoo.q.fcf"],
            }
        )
    return out[:6]


def attach_fallback_facts(
    analysis: Dict[str, Any], evidence_pack: Dict[str, Any]
) -> Dict[str, Any]:
    if analysis.get("claims"):
        return analysis
    out = dict(analysis)
    facts = build_fallback_facts(evidence_pack)
    if facts:
        out["fallback_facts"] = facts
    return out