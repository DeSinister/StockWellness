"""User-facing prose checks and coverage audits (post-citation, pre-UI)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

# Internal catalog / prompt leakage into investor-visible copy
_USER_FACING_FORBIDDEN = re.compile(
    r"(?i)"
    r"\bCite\s+news\.|"
    r"\bnews\.(?:macro|company)\.\d+|"
    r"\byahoo\.[a-z_]+\b|"
    r"\bcatalog basis\b|"
    r"\bevidence_id|"
    r"\bmetric_id\b"
)

_MATERIAL_COMPANY_RE = re.compile(
    r"\b(breach|cyber|ransomware|lawsuit|antitrust|ftc|sec\s+(probe|investigation)|"
    r"stock offering|capital raise|subpoena)\b",
    re.I,
)

_EPS_GAP_RATIO = 1.12  # trailing EPS > 12% above forward / current-year → block


def user_facing_violations(text: str) -> List[str]:
    if not text or not str(text).strip():
        return []
    found = _USER_FACING_FORBIDDEN.findall(str(text))
    return [f for f in found if f]


def audit_user_facing_analysis(analysis: Dict[str, Any]) -> List[str]:
    warnings: List[str] = []
    for field in ("macro_view", "change_the_call", "valuation_view", "price_action_view"):
        blob = analysis.get(field) or ""
        bad = user_facing_violations(blob)
        if bad:
            warnings.append(
                f"block:leaked_internal_text:{field}:"
                f"{','.join(sorted(set(bad))[:3])}"
            )
    return warnings


def _catalog_float(evidence_pack: Dict[str, Any], eid: str) -> Optional[float]:
    for row in evidence_pack.get("catalog") or []:
        if row.get("id") == eid:
            try:
                return float(row.get("value"))
            except (TypeError, ValueError):
                return None
    return None


def audit_eps_trailing_forward_gap(evidence_pack: Dict[str, Any]) -> List[str]:
    trailing = _catalog_float(evidence_pack, "yahoo.trailing_eps")
    forward = _catalog_float(evidence_pack, "yahoo.forward_eps")
    current = _catalog_float(evidence_pack, "yahoo.eps_current_year")
    if trailing is None:
        return []
    refs = [x for x in (forward, current) if x and x > 0]
    if not refs:
        return []
    if any(trailing > ref * _EPS_GAP_RATIO for ref in refs):
        return ["block:eps_trailing_forward_gap_unexplained"]
    return []


def audit_material_company_news_in_risks(
    analysis: Dict[str, Any],
    news_bundle: Dict[str, Any],
) -> List[str]:
    claims = analysis.get("claims") or []
    risk_company_ids = [
        eid
        for c in claims
        if c.get("role") == "risk"
        for eid in (c.get("evidence_ids") or [])
        if str(eid).startswith("news.company.")
    ]
    for art in news_bundle.get("company_news") or []:
        blob = f"{art.get('title', '')} {art.get('description', '')}"
        if _MATERIAL_COMPANY_RE.search(blob):
            if not risk_company_ids:
                return ["block:material_company_news_not_in_risks"]
            return []
    return []


def audit_stale_growth_vs_quarterly(
    analysis: Dict[str, Any],
    evidence_pack: Dict[str, Any],
) -> List[str]:
    has_q = _catalog_float(evidence_pack, "yahoo.q.revenue_yoy_pct") is not None
    if not has_q:
        return []
    annual_ids = {"yahoo.revenue_yoy", "yahoo.eps_yoy"}
    for c in analysis.get("claims") or []:
        ids = {str(x) for x in (c.get("evidence_ids") or [])}
        if ids & annual_ids and not any(i.startswith("yahoo.q.") for i in ids):
            return ["block:stale_growth_annual_without_quarterly_basis"]
    return []


def audit_headline_coverage(
    analysis: Dict[str, Any],
    news_bundle: Dict[str, Any],
) -> List[str]:
    """Degraded (not block): macro/company tape present but not cited in any claim."""
    warnings: List[str] = []
    claims = analysis.get("claims") or []

    def _has_prefix(prefix: str) -> bool:
        for c in claims:
            for eid in c.get("evidence_ids") or []:
                if str(eid).startswith(prefix):
                    return True
        return False

    macro_news = [
        a
        for a in (news_bundle.get("global_news") or [])
        if "unavailable" not in (a.get("title") or "").lower()
    ]
    if macro_news and not _has_prefix("news.macro."):
        warnings.append("degraded:macro_headlines_not_cited")

    company_news = [
        a
        for a in (news_bundle.get("company_news") or [])
        if "placeholder" not in (a.get("title") or "").lower()
    ]
    if len(company_news) >= 2 and not _has_prefix("news.company."):
        warnings.append("degraded:company_headlines_not_cited")

    return warnings


def audit_dropped_claims(
    analysis: Dict[str, Any],
    *,
    claims_before: int,
) -> List[str]:
    claims_after = len(analysis.get("claims") or [])
    if claims_before > 0 and claims_after < claims_before:
        return [f"degraded:citation_gate_dropped_{claims_before - claims_after}_claims"]
    return []


def audit_valuation_multiples_unreliable(evidence_pack: Dict[str, Any]) -> List[str]:
    """Degraded: material investment gains vs net income — P/E and PEG unreliable."""
    gains = _catalog_float(evidence_pack, "yahoo.q.investment_gains")
    ni = _catalog_float(evidence_pack, "yahoo.q.net_income")
    if gains is None or ni in (None, 0):
        return []
    if abs(gains) / abs(ni) >= 0.12:
        return ["degraded:pe_peg_unreliable_investment_gains_in_quarter"]
    return []


def attach_brief_quality(
    analysis: Dict[str, Any],
    *,
    news_bundle: Dict[str, Any],
    evidence_pack: Dict[str, Any],
    claims_before: int | None = None,
) -> Dict[str, Any]:
    out = dict(analysis)
    warnings: List[str] = []
    warnings.extend(audit_user_facing_analysis(out))
    warnings.extend(audit_eps_trailing_forward_gap(evidence_pack))
    warnings.extend(audit_material_company_news_in_risks(out, news_bundle))
    warnings.extend(audit_stale_growth_vs_quarterly(out, evidence_pack))
    warnings.extend(audit_headline_coverage(out, news_bundle))
    warnings.extend(audit_valuation_multiples_unreliable(evidence_pack))
    if claims_before is not None:
        warnings.extend(audit_dropped_claims(out, claims_before=claims_before))
    if warnings:
        out["brief_quality_warnings"] = warnings
    return out