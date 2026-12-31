"""User-facing prose checks and coverage audits (post-citation, pre-UI)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from .investor_prose import jargon_violations

# Internal catalog / prompt leakage into investor-visible copy
_USER_FACING_FORBIDDEN = re.compile(
    r"(?i)"
    r"\bCite\s+news\.|"
    r"\bnews\.(?:macro|company)\.\d+|"
    r"\byahoo\.[a-z0-9_.]+\b|"
    r"\bcatalog basis\b|"
    r"\bevidence_id|"
    r"\bmetric_id\b|"
    r"source chips|"
    r"\b0y\s+lane\b|"
    r"catalog at generation|"
    r"evidence grid|"
    r"thesis claims must|"
    r"bear case with|"
    r"\bsec\.[a-z_]+\b"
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
    blob = str(text)
    found = list(_USER_FACING_FORBIDDEN.findall(blob))
    found.extend(jargon_violations(blob))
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
        "publish_gate_banner",
        "valuation_multiples_note",
        "citation_drop_summary",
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
    nr = analysis.get("no_rating")
    if isinstance(nr, dict):
        for sub in ("headline", "plain_english_reason", "learn_next", "citation_drop_summary"):
            if nr.get(sub):
                out.append((f"no_rating.{sub}", str(nr[sub])))
    return out


_NUM_IN_TEXT = re.compile(r"(?<!\w)(\d{1,3}(?:,\d{3})*(?:\.\d+)?|\d+\.\d+)(%?)(?!\w)")
_CAPEX_TOPICAL = re.compile(r"\b(capex|capital expend)", re.I)
_SEGMENT_GROWTH = re.compile(r"\b(azure|aws|cloud segment|segment revenue)\b.*\d", re.I)


def audit_vague_capex_risk_claims(analysis: Dict[str, Any]) -> List[str]:
    """Risk claims that mention capex must cite yahoo.q.capex or include a dollar figure."""
    for c in analysis.get("claims") or []:
        if str(c.get("role") or "").lower() != "risk":
            continue
        text = str(c.get("text") or "")
        if not _CAPEX_TOPICAL.search(text):
            continue
        ids = {str(x) for x in (c.get("evidence_ids") or [])}
        if "yahoo.q.capex" in ids:
            continue
        if _NUM_IN_TEXT.search(text):
            continue
        return ["block:leaked_internal_text:capex_risk_without_figure"]
    return []


def audit_eps_growth_narrative(
    analysis: Dict[str, Any],
    evidence_pack: Dict[str, Any],
) -> List[str]:
    """
    Block bullish/bearish EPS growth % claims that lean on eps_growth_0y alone when
    GAAP trailing vs consensus is distorted (bridge or gains row required).
    """
    gap_blocks = audit_eps_trailing_forward_gap(evidence_pack)
    if not gap_blocks and not _eps_growth_basis_mismatch_active(evidence_pack):
        return []
    growth_claim = re.compile(r"\b(eps|earnings).{0,40}\d+(?:\.\d+)?\s*%", re.I)
    for c in analysis.get("claims") or []:
        text = str(c.get("text") or "")
        if not growth_claim.search(text):
            continue
        ids = {str(x) for x in (c.get("evidence_ids") or [])}
        if "yahoo.eps_growth_0y" in ids and not (
            ids
            & {
                "yahoo.eps_bridge",
                "yahoo.q.investment_gains_ttm",
                "yahoo.eps_growth_0y_caution",
                "yahoo.eps_growth_fy_consensus",
                "yahoo.eps_prior_fy_gaap",
            }
        ):
            return ["block:eps_growth_period_or_basis_mismatch"]
    for field in ("valuation_view", "price_action_view"):
        blob = str(analysis.get(field) or "")
        if "eps_growth_0y" in blob.lower() or re.search(r"\d+(?:\.\d+)?\s*%\s*(?:eps|growth)", blob, re.I):
            if user_facing_violations(blob):
                return [
                    f"block:leaked_internal_text:{field}:"
                    f"{','.join(user_facing_violations(blob)[:2])}"
                ]
    return []


def audit_distorted_gaap_growth_framing(
    analysis: Dict[str, Any],
    evidence_pack: Dict[str, Any],
) -> List[str]:
    from .earnings_distortion import should_suppress_valuation_multiples

    if not should_suppress_valuation_multiples(evidence_pack):
        return []
    for c in analysis.get("claims") or []:
        ids = {str(x) for x in (c.get("evidence_ids") or [])}
        if "yahoo.eps_prior_fy_gaap" not in ids:
            continue
        text = str(c.get("text") or "")
        if not re.search(r"\d+(?:\.\d+)?\s*%", text):
            continue
        if not re.search(r"consensus|forward|current.?year", text, re.I):
            return ["block:gaap_eps_growth_without_consensus_framing"]
    return []


_DEV_PROSE = re.compile(
    r"multiples-based cheap/rich|not just the latest tick|catalog notation",
    re.I,
)


def audit_false_missing_data_claims(
    analysis: Dict[str, Any],
    evidence_pack: Dict[str, Any],
) -> List[str]:
    from .data_consistency import false_missing_in_text

    for field, blob in _visible_analysis_strings(analysis):
        if false_missing_in_text(blob, evidence_pack):
            return ["block:false_missing_data_contradiction"]
    return []


def audit_growth_acceleration_language(
    analysis: Dict[str, Any],
    evidence_pack: Dict[str, Any],
) -> List[str]:
    from .data_consistency import _GROWTH_MOMENTUM

    mismatch = _eps_growth_basis_mismatch_active(evidence_pack)
    gaap_momentum_claim = False
    for c in analysis.get("claims") or []:
        ids = {str(x) for x in (c.get("evidence_ids") or [])}
        if ids & {"yahoo.eps_yoy", "yahoo.eps_growth_0y"} and _GROWTH_MOMENTUM.search(
            str(c.get("text") or "")
        ):
            gaap_momentum_claim = True
            break
    if not mismatch and not gaap_momentum_claim:
        return []
    for field, blob in _visible_analysis_strings(analysis):
        if _GROWTH_MOMENTUM.search(blob or ""):
            return ["block:growth_acceleration_on_incompatible_bases"]
    return []


def audit_regulatory_risk_overreach(
    analysis: Dict[str, Any],
    news_bundle: Dict[str, Any],
) -> List[str]:
    from .data_consistency import _REGULATORY_CLAIM, _REGULATORY_HEADLINE

    articles = list(news_bundle.get("company_news") or [])[:5]
    for c in analysis.get("claims") or []:
        if str(c.get("role") or "").lower() != "risk":
            continue
        text = str(c.get("text") or "")
        if not _REGULATORY_CLAIM.search(text):
            continue
        for eid in c.get("evidence_ids") or []:
            sid = str(eid)
            if not sid.startswith("news.company."):
                continue
            try:
                idx = int(sid.rsplit(".", 1)[-1])
            except ValueError:
                continue
            if idx >= len(articles):
                continue
            art = articles[idx]
            blob = f"{art.get('title', '')} {art.get('description', '')}"
            if not _REGULATORY_HEADLINE.search(blob):
                return ["block:regulatory_risk_not_in_headline"]
    return []


def audit_developer_wording(analysis: Dict[str, Any]) -> List[str]:
    for field, blob in _visible_analysis_strings(analysis):
        if _DEV_PROSE.search(blob or ""):
            return ["block:developer_wording_in_investor_copy"]
    return []


def audit_raw_large_numbers(analysis: Dict[str, Any]) -> List[str]:
    pat = re.compile(r"(?<![\d.])(-?\d{7,}(?:\.\d+)?)(?![\d.])")
    for field, blob in _visible_analysis_strings(analysis):
        if pat.search(blob or ""):
            return ["block:unformatted_large_number_in_copy"]
    return []


def audit_fcf_consistency(
    analysis: Dict[str, Any],
    evidence_pack: Dict[str, Any],
) -> List[str]:
    from .cash_flow_canonical import catalog_fcf_values, fcf_matches

    fcf_q, fcf_ttm = catalog_fcf_values(evidence_pack)
    qs = evidence_pack.get("quarterly_summary") or {}
    snap_q = qs.get("fcf")
    snap_ttm = qs.get("fcf_ttm")
    if not fcf_matches(fcf_q, snap_q):
        return ["block:fcf_quarter_mismatch"]
    if not fcf_matches(fcf_ttm, snap_ttm):
        return ["block:fcf_ttm_mismatch"]
    cash = analysis.get("cash_basis") or {}
    if cash and not fcf_matches(fcf_q, cash.get("latest_quarter_fcf")):
        return ["block:fcf_quarter_mismatch"]
    if cash and fcf_ttm is not None and not fcf_matches(fcf_ttm, cash.get("fcf_ttm")):
        return ["block:fcf_ttm_mismatch"]
    return []


def audit_executive_peer_performance(analysis: Dict[str, Any]) -> List[str]:
    peerish = re.compile(r"\b(outperform|peers|hyperscaler|sector peers)\b", re.I)
    for i, part in enumerate(analysis.get("executive_summary") or []):
        if not peerish.search(str(part) or ""):
            continue
        blob = " ".join(
            str(c.get("text") or "") for c in (analysis.get("claims") or [])
        )
        if peerish.search(blob):
            return []
        return [f"degraded:exec_summary[{i}]_peer_claim_without_cited_claim"]
    return []


def audit_review_trigger_sell_path(analysis: Dict[str, Any]) -> List[str]:
    rec = (analysis.get("recommendation") or "").upper()
    if rec not in ("BUY", "HOLD"):
        return []
    triggers = analysis.get("review_triggers") or []
    stances = {str(t.get("stance") or "").upper() for t in triggers}
    if rec == "BUY" and "SELL" not in stances:
        return ["degraded:buy_without_sell_trigger"]
    if len(triggers) < 2:
        return ["degraded:sparse_review_triggers"]
    return []


def audit_ungrounded_segment_metrics(analysis: Dict[str, Any]) -> List[str]:
    """No Azure/segment % in claims without sec.segment_* or company headline citation."""
    for c in analysis.get("claims") or []:
        text = str(c.get("text") or "")
        if not _SEGMENT_GROWTH.search(text, re.I):
            continue
        ids = {str(x) for x in (c.get("evidence_ids") or [])}
        if any(i.startswith("news.company.") for i in ids):
            continue
        return ["block:ungrounded_segment_growth_claim"]
    return []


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


def _eps_growth_basis_mismatch_active(evidence_pack: Dict[str, Any]) -> bool:
    """True when trailing-vs-consensus growth is not comparable to FY-aligned growth."""
    g_trail = _catalog_float(evidence_pack, "yahoo.eps_growth_0y")
    g_fy = _catalog_float(evidence_pack, "yahoo.eps_growth_fy_consensus")
    if g_trail is not None and g_fy is not None and abs(g_trail - g_fy) >= 6:
        return True
    return False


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
    bridge_ids = {
        "yahoo.eps_bridge",
        "yahoo.q.investment_gains_ttm",
        "yahoo.q.investment_gains",
        "yahoo.eps_growth_fy_consensus",
        "yahoo.eps_prior_fy_gaap",
        "yahoo.eps_growth_0y_caution",
    }
    for claim in analysis.get("claims") or []:
        ids = {str(x) for x in (claim.get("evidence_ids") or [])}
        if ("yahoo.eps_bridge" in ids or "yahoo.eps_growth_fy_consensus" in ids) and ids & bridge_ids:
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
    """Degraded notes for other-income / pre-tax distortion; suppress only above 5%."""
    from .earnings_distortion import distortion_check_messages

    return distortion_check_messages(evidence_pack)


def attach_brief_quality(
    analysis: Dict[str, Any],
    *,
    news_bundle: Dict[str, Any],
    evidence_pack: Dict[str, Any],
    claims_before: int | None = None,
) -> Dict[str, Any]:
    from .claim_sanitize import (
        apply_eps_distortion_framing,
        ensure_fcf_capex_risk_claim,
        polish_visible_investor_copy,
        scrub_incompatible_growth_momentum,
        strengthen_fcf_risk_claims,
    )

    out = polish_visible_investor_copy(dict(analysis), evidence_pack=evidence_pack)
    out = scrub_incompatible_growth_momentum(out, evidence_pack)
    out = apply_eps_distortion_framing(out, evidence_pack)
    out = ensure_fcf_capex_risk_claim(out, evidence_pack)
    out = strengthen_fcf_risk_claims(out, evidence_pack)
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
    warnings.extend(audit_eps_growth_narrative(out, evidence_pack))
    warnings.extend(audit_vague_capex_risk_claims(out))
    warnings.extend(audit_ungrounded_segment_metrics(out))
    warnings.extend(audit_distorted_gaap_growth_framing(out, evidence_pack))
    warnings.extend(audit_fcf_consistency(out, evidence_pack))
    warnings.extend(audit_developer_wording(out))
    warnings.extend(audit_false_missing_data_claims(out, evidence_pack))
    warnings.extend(audit_growth_acceleration_language(out, evidence_pack))
    warnings.extend(audit_regulatory_risk_overreach(out, news_bundle))
    warnings.extend(audit_raw_large_numbers(out))
    warnings.extend(audit_executive_peer_performance(out))
    warnings.extend(audit_review_trigger_sell_path(out))
    warnings.extend(audit_verdict_claim_balance(out))
    if claims_before is not None:
        warnings.extend(audit_dropped_claims(out, claims_before=claims_before))
    if warnings:
        out["brief_quality_warnings"] = warnings
    return out