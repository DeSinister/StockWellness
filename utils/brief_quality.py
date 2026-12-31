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


_STOPWORDS = frozenset(
    "a an the and or but if in on at to for of is are was were with from this that it".split()
)


def _visible_analysis_strings(analysis: Dict[str, Any]) -> List[tuple[str, str]]:
    out: List[tuple[str, str]] = []
    for field in (
        "macro_view",
        "change_the_call",
        "valuation_view",
        "price_action_view",
        "literature_note",
    ):
        blob = analysis.get(field) or ""
        if str(blob).strip():
            out.append((field, str(blob)))
    for i, part in enumerate(analysis.get("executive_summary") or []):
        if str(part).strip():
            out.append((f"executive_summary[{i}]", str(part)))
    for i, part in enumerate(analysis.get("key_factors") or []):
        if str(part).strip():
            out.append((f"key_factors[{i}]", str(part)))
    for i, part in enumerate(analysis.get("risks") or []):
        if str(part).strip():
            out.append((f"risks[{i}]", str(part)))
    for i, c in enumerate(analysis.get("claims") or []):
        text = (c.get("text") or "").strip()
        if text:
            out.append((f"claims[{i}]", text))
    return out


def audit_user_facing_analysis(analysis: Dict[str, Any]) -> List[str]:
    warnings: List[str] = []
    for field, blob in _visible_analysis_strings(analysis):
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


def audit_eps_gap_explained_in_claims(
    analysis: Dict[str, Any],
    evidence_pack: Dict[str, Any],
) -> List[str]:
    """Drop EPS gap block when a claim cites the server bridge (and optional gains row)."""
    pending = audit_eps_trailing_forward_gap(evidence_pack)
    if not pending:
        return []
    bridge_ids = {"yahoo.eps_bridge", "yahoo.q.investment_gains_ttm", "yahoo.q.investment_gains"}
    for claim in analysis.get("claims") or []:
        ids = {str(x) for x in (claim.get("evidence_ids") or [])}
        if "yahoo.eps_bridge" in ids and ids & bridge_ids:
            return []
    return pending


def audit_company_news_screened(news_bundle: Dict[str, Any]) -> List[str]:
    status = (news_bundle.get("company_news_status") or "fresh").lower()
    if status in ("failed", "unscreened", "stale"):
        return ["block:company_news_unscreened"]
    return []


def _material_headline_tokens(blob: str) -> set[str]:
    words = re.findall(r"[a-z]{4,}", blob.lower())
    return {w for w in words if w not in _STOPWORDS}


def _risk_claim_covers_material(claim_text: str, headline_blob: str) -> bool:
    headline_tokens = _material_headline_tokens(headline_blob)
    claim_tokens = _material_headline_tokens(claim_text)
    if not headline_tokens:
        return False
    overlap = headline_tokens & claim_tokens
    if len(overlap) >= 1:
        return True
    if _MATERIAL_COMPANY_RE.search(headline_blob) and _MATERIAL_COMPANY_RE.search(claim_text):
        return True
    return False


def audit_material_company_news_in_risks(
    analysis: Dict[str, Any],
    news_bundle: Dict[str, Any],
) -> List[str]:
    claims = analysis.get("claims") or []
    for i, art in enumerate((news_bundle.get("company_news") or [])[:5]):
        blob = f"{art.get('title', '')} {art.get('description', '')}"
        if not _MATERIAL_COMPANY_RE.search(blob):
            continue
        eid = f"news.company.{i}"
        matched_risk = False
        for c in claims:
            if c.get("role") != "risk":
                continue
            if eid not in (c.get("evidence_ids") or []):
                continue
            if _risk_claim_covers_material(c.get("text") or "", blob):
                matched_risk = True
                break
        if not matched_risk:
            return ["block:material_company_news_not_in_risks"]
    return []


def audit_stale_growth_vs_quarterly(
    analysis: Dict[str, Any],
    evidence_pack: Dict[str, Any],
) -> List[str]:
    q_status = ""
    for row in evidence_pack.get("catalog") or []:
        if row.get("id") == "yahoo.q.status":
            q_status = str(row.get("value") or "").lower()
            break
    has_q = q_status.startswith("ok") or q_status.startswith("partial")
    if not has_q:
        has_q = _catalog_float(evidence_pack, "yahoo.q.revenue_yoy_pct") is not None
    if not has_q:
        return []
    annual_ids = {"yahoo.revenue_yoy", "yahoo.eps_yoy"}
    for c in analysis.get("claims") or []:
        ids = {str(x) for x in (c.get("evidence_ids") or [])}
        if ids & annual_ids and not any(i.startswith("yahoo.q.") for i in ids):
            return ["block:stale_growth_annual_without_quarterly_basis"]
    return []


def audit_invalid_macro_citations(
    analysis: Dict[str, Any],
    evidence_pack: Dict[str, Any],
) -> List[str]:
    """Block claims that cite macro ids not in the filtered, citable tape."""
    if evidence_pack.get("macro_headlines_citable"):
        allowed = {str(x) for x in (evidence_pack.get("macro_headline_ids") or [])}
    else:
        allowed = set()
    for claim in analysis.get("claims") or []:
        for eid in claim.get("evidence_ids") or []:
            sid = str(eid)
            if sid.startswith("news.macro.") and sid not in allowed:
                return ["block:macro_citation_not_in_tape"]
    return []


def audit_headline_coverage(
    analysis: Dict[str, Any],
    news_bundle: Dict[str, Any],
    *,
    evidence_pack: Dict[str, Any] | None = None,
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

    macro_news: List[Any] = []
    if evidence_pack and evidence_pack.get("macro_headlines_citable"):
        macro_news = list(evidence_pack.get("macro_display_articles") or [])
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


def audit_verdict_claim_balance(analysis: Dict[str, Any]) -> List[str]:
    """Block ratings that lack both a driver and a risk claim after citation gate."""
    rec = (analysis.get("recommendation") or "").upper()
    if rec not in ("BUY", "HOLD", "SELL"):
        return []
    claims = analysis.get("claims") or []
    if not claims:
        return []
    roles = {str(c.get("role") or "").lower() for c in claims}
    if "driver" not in roles or "risk" not in roles:
        return ["block:verdict_one_sided_claims"]
    return []


def audit_valuation_multiples_unreliable(evidence_pack: Dict[str, Any]) -> List[str]:
    """Degraded: TTM investment gains vs TTM net income — P/E and PEG unreliable."""
    coverage = ""
    for row in evidence_pack.get("catalog") or []:
        if row.get("id") == "yahoo.q.status":
            coverage = str(row.get("value") or "").lower()
            break
    ttm_gains = _catalog_float(evidence_pack, "yahoo.q.investment_gains_ttm")
    ttm_ni = _catalog_float(evidence_pack, "yahoo.q.net_income_ttm")
    if ttm_gains is None:
        q_single = _catalog_float(evidence_pack, "yahoo.q.investment_gains")
        if q_single is None and "unavailable" not in coverage:
            return ["degraded:pe_peg_unreliable_investment_gains_unknown"]
        if ttm_ni in (None, 0):
            return ["degraded:pe_peg_unreliable_investment_gains_unknown"]
        if q_single is not None and abs(q_single) / abs(ttm_ni) >= 0.12:
            return ["degraded:pe_peg_unreliable_investment_gains_ttm"]
        return []
    if ttm_ni in (None, 0):
        return ["degraded:pe_peg_unreliable_investment_gains_unknown"]
    if abs(ttm_gains) / abs(ttm_ni) >= 0.12:
        return ["degraded:pe_peg_unreliable_investment_gains_ttm"]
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
    warnings.extend(audit_eps_gap_explained_in_claims(out, evidence_pack))
    warnings.extend(audit_company_news_screened(news_bundle))
    warnings.extend(audit_material_company_news_in_risks(out, news_bundle))
    warnings.extend(audit_stale_growth_vs_quarterly(out, evidence_pack))
    warnings.extend(
        audit_headline_coverage(out, news_bundle, evidence_pack=evidence_pack)
    )
    warnings.extend(audit_invalid_macro_citations(out, evidence_pack))
    warnings.extend(audit_valuation_multiples_unreliable(evidence_pack))
    warnings.extend(audit_verdict_claim_balance(out))
    if claims_before is not None:
        warnings.extend(audit_dropped_claims(out, claims_before=claims_before))
    if warnings:
        out["brief_quality_warnings"] = warnings
    return out