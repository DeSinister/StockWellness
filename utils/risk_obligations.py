"""Server-computed publish obligations (deterministic, no extra APIs)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from .brief_quality import _MATERIAL_COMPANY_RE, audit_eps_trailing_forward_gap

_MATERIAL_TAGS = (
    ("cyber", re.compile(r"\b(cyber|breach|ransomware)\b", re.I)),
    ("legal", re.compile(r"\b(lawsuit|antitrust|ftc|sec\s+probe)\b", re.I)),
    ("capital", re.compile(r"\b(stock offering|capital raise|secondary offering)\b", re.I)),
)


def _material_events(news_bundle: Dict[str, Any]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for i, art in enumerate((news_bundle.get("company_news") or [])[:5]):
        blob = f"{art.get('title', '')} {art.get('description', '')}"
        if not _MATERIAL_COMPANY_RE.search(blob):
            continue
        tags = [name for name, rx in _MATERIAL_TAGS if rx.search(blob)]
        out.append(
            {
                "news_id": f"news.company.{i}",
                "title": (art.get("title") or "")[:160],
                "tags": tags or ["material"],
            }
        )
    return out


def build_risk_obligations(
    *,
    news_bundle: Dict[str, Any],
    evidence_pack: Dict[str, Any],
) -> Dict[str, Any]:
    """Obligations the verdict must satisfy; re-checked at publish_gate."""
    status = (news_bundle.get("company_news_status") or "fresh").lower()
    eps_blocks = audit_eps_trailing_forward_gap(evidence_pack)
    q_status = ""
    for row in evidence_pack.get("catalog") or []:
        if row.get("id") == "yahoo.q.status":
            q_status = str(row.get("value") or "").lower()
            break
    macro_live = bool(evidence_pack.get("macro_headlines_citable"))
    macro_ids = list(evidence_pack.get("macro_headline_ids") or [])

    gains_ttm = _catalog_float(evidence_pack, "yahoo.q.investment_gains_ttm")
    ni_ttm = _catalog_float(evidence_pack, "yahoo.q.net_income_ttm")
    gains_material = bool(
        gains_ttm is not None
        and ni_ttm not in (None, 0)
        and abs(gains_ttm) / abs(ni_ttm) >= 0.08
    )
    fcf_q = _catalog_float(evidence_pack, "yahoo.q.fcf")

    return {
        "company_news_status": status,
        "material_events": _material_events(news_bundle),
        "require_risk_per_material": [e["news_id"] for e in _material_events(news_bundle)],
        "eps_trailing_forward_review": bool(eps_blocks),
        "quarterly_basis_available": q_status.startswith("ok") or q_status.startswith("partial"),
        "macro_headlines_citable": macro_live,
        "macro_headline_ids": macro_ids,
        "pe_peg_check_status": _pe_peg_status(evidence_pack),
        "require_investment_gains_risk": gains_material,
        "require_fcf_risk": fcf_q is not None,
    }


def _catalog_float(evidence_pack: Dict[str, Any], eid: str) -> Optional[float]:
    for row in evidence_pack.get("catalog") or []:
        if row.get("id") == eid:
            try:
                return float(row.get("value"))
            except (TypeError, ValueError):
                return None
    return None


def _pe_peg_status(evidence_pack: Dict[str, Any]) -> str:
    for row in evidence_pack.get("catalog") or []:
        if row.get("id") == "yahoo.q.investment_gains_ttm":
            if row.get("value") is None:
                return "gains_unknown"
            break
    return "ok"


def flagged_events_for_ui(news_bundle: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Headlines the publish gate expected in risks (shown when rating withheld)."""
    return _material_events(news_bundle)


def obligations_prompt_lines(obligations: Dict[str, Any]) -> str:
    lines = ["PUBLISH OBLIGATIONS (server — claims must comply):"]
    if obligations.get("company_news_status") in ("failed", "stale", "unscreened"):
        lines.append("- Company news was not screened; brief should not receive a rating.")
    for mid in obligations.get("require_risk_per_material") or []:
        lines.append(
            f"- Material company headline {mid}: include one risk claim citing {mid} "
            "that mentions the same event (not an unrelated topic)."
        )
    if obligations.get("eps_trailing_forward_review"):
        lines.append(
            "- Trailing vs forward/current-year EPS gap >12%: explain using yahoo.eps_bridge "
            "and/or yahoo.q.investment_gains_ttm in a claim, or expect No rating."
        )
    if obligations.get("quarterly_basis_available"):
        lines.append(
            "- When citing yahoo.revenue_yoy or yahoo.eps_yoy, also cite a yahoo.q.* growth fact."
        )
    if obligations.get("macro_headlines_citable") and obligations.get("macro_headline_ids"):
        lines.append(
            f"- Include one macro risk citing {obligations['macro_headline_ids'][0]}."
        )
    if obligations.get("pe_peg_check_status") == "gains_unknown":
        lines.append("- Do not lean on trailing P/E or PEG as decisive; gains data incomplete.")
    if obligations.get("require_investment_gains_risk"):
        lines.append(
            "- Include one risk claim citing yahoo.q.investment_gains_ttm that explains "
            "how investment gains can distort GAAP EPS / P/E."
        )
    if obligations.get("require_fcf_risk"):
        lines.append(
            "- Include one risk claim citing yahoo.q.fcf (and/or capex) on cash generation "
            "or conversion if you mention FCF in the executive summary."
        )
    lines.append(
        "- Do not invent segment revenue growth or non-GAAP adjustments; "
        "see coverage_limitations on the brief."
    )
    return "\n".join(lines)