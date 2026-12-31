"""Deterministic fact lines when citation gate removes all claims (No rating stays)."""

from __future__ import annotations

from typing import Any, Dict, List

from .valuation_prose import _format_usd_billions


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
    rev_ann = _cat(evidence_pack, "yahoo.revenue_yoy")
    if rev_ann is not None:
        out.append(
            {
                "text": f"Annual revenue grew about {rev_ann}% year over year on filed statements (Yahoo).",
                "role": "driver",
                "evidence_ids": ["yahoo.revenue_yoy"],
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
    fcf_ttm = _cat(evidence_pack, "yahoo.q.fcf_ttm")
    if fcf_ttm is not None:
        try:
            fcf_f = float(fcf_ttm)
        except (TypeError, ValueError):
            fcf_f = None
        if fcf_f is not None:
            flow = "outflow" if fcf_f < 0 else "inflow"
            out.append(
                {
                    "text": (
                        f"Trailing four-quarter free cash flow about {_format_usd_billions(fcf_f)} "
                        f"(net cash {flow}; Yahoo cash flow statement, not adjusted FCF)."
                    ),
                    "role": "risk",
                    "evidence_ids": ["yahoo.q.fcf_ttm"],
                }
            )
    else:
        fcf = _cat(evidence_pack, "yahoo.q.fcf")
        if fcf is not None:
            try:
                fcf_f = float(fcf)
            except (TypeError, ValueError):
                fcf_f = None
            if fcf_f is not None:
                flow = "outflow" if fcf_f < 0 else "inflow"
                out.append(
                    {
                        "text": (
                            f"Latest quarter free cash flow about {_format_usd_billions(fcf_f)} "
                            f"(net cash {flow}; compare to capex in the grid)."
                        ),
                        "role": "risk",
                        "evidence_ids": ["yahoo.q.fcf"],
                    }
                )
    capex = _cat(evidence_pack, "yahoo.q.capex")
    if capex is not None:
        try:
            cap_f = float(capex)
        except (TypeError, ValueError):
            cap_f = None
        if cap_f is not None:
            out.append(
                {
                    "text": f"Latest quarter capital spending about {_format_usd_billions(cap_f)} (Yahoo).",
                    "role": "risk",
                    "evidence_ids": ["yahoo.q.capex"],
                }
            )
    return out[:8]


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