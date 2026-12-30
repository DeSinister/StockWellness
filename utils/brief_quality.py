"""User-facing prose checks and coverage audits (post-citation, pre-UI)."""

from __future__ import annotations

import re
from typing import Any, Dict, List

from .evidence_labels import evidence_chip_label

# Internal catalog / prompt leakage into investor-visible copy
_USER_FACING_FORBIDDEN = re.compile(
    r"(?i)"
    r"(\bCite\s+news\.|"
    r"\bnews\.(macro|company)\.\d+|"
    r"\byahoo\.[a-z_]+\b|"
    r"\bcatalog basis\b|"
    r"\bevidence_id|"
    r"\bmetric_id\b)"
)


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
            warnings.append(f"{field} contains internal tokens: {sorted(set(bad))[:5]}")
    return warnings


def audit_headline_coverage(
    analysis: Dict[str, Any],
    news_bundle: Dict[str, Any],
) -> List[str]:
    """Flag when headlines exist but claims do not use them (macro / company)."""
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
        warnings.append("macro_headlines_present:no_macro_cited_risk")

    company_news = [
        a
        for a in (news_bundle.get("company_news") or [])
        if "placeholder" not in (a.get("title") or "").lower()
    ]
    if len(company_news) >= 2 and not _has_prefix("news.company."):
        warnings.append("company_headlines_present:no_company_cited_risk")

    return warnings


def audit_dropped_claims(
    analysis: Dict[str, Any],
    *,
    claims_before: int,
) -> List[str]:
    claims_after = len(analysis.get("claims") or [])
    if claims_before > 0 and claims_after < claims_before:
        return [f"citation_gate_dropped:{claims_before - claims_after}_claims"]
    return []


def attach_brief_quality(
    analysis: Dict[str, Any],
    *,
    news_bundle: Dict[str, Any],
    claims_before: int | None = None,
) -> Dict[str, Any]:
    out = dict(analysis)
    warnings: List[str] = []
    warnings.extend(audit_user_facing_analysis(out))
    warnings.extend(audit_headline_coverage(out, news_bundle))
    if claims_before is not None:
        warnings.extend(audit_dropped_claims(out, claims_before=claims_before))
    if warnings:
        out["brief_quality_warnings"] = warnings
    return out