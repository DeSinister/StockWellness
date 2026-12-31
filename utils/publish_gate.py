"""Certify briefs before UI. Block = no rating; do not substitute HOLD (also advice)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from .citation_drop_summary import investor_facing_drop_summary

# Named rules (documented in README / council synthesis)
BLOCK_PREFIX = "block:"
DEGRADED_PREFIX = "degraded:"

_BLOCK_LEAD = {
    "leaked_internal_text": (
        "We could not publish our BUY/HOLD/SELL because some thesis sentences still "
        "contained internal source labels instead of clean investor wording."
    ),
    "eps_trailing_forward_gap_unexplained": (
        "We could not publish our rating because trailing GAAP earnings and forward "
        "consensus diverged without a clear explanation in the thesis."
    ),
    "material_company_news_not_in_risks": (
        "We could not publish our rating because an important company headline "
        "(for example legal, cyber, or financing) was missing from the risk section."
    ),
    "stale_growth_annual_without_quarterly_basis": (
        "We could not publish our rating because growth relied on older annual figures "
        "while fresher quarterly data was available but not cited."
    ),
    "no_cited_claims": (
        "We could not publish our rating because no thesis lines passed source checks."
    ),
    "no_cited_claims_after_gate": (
        "We could not publish our rating because every thesis line failed our "
        "source or number checks after cleanup."
    ),
    "company_news_unscreened": (
        "We could not publish our rating because company news could not be verified this run."
    ),
    "verdict_one_sided_claims": (
        "We could not publish our rating because the brief lacked both a cited upside "
        "case and a cited risk."
    ),
    "macro_citation_not_in_tape": (
        "We could not publish our rating because a macro thesis line cited headlines "
        "not present in section IV."
    ),
    "gaap_eps_growth_without_consensus_framing": (
        "We could not publish our rating because EPS growth wording mixed consensus "
        "figures with filed GAAP without explaining the difference."
    ),
    "gaap_eps_growth_without_distortion_caveat": (
        "We could not publish our rating because EPS growth used filed GAAP as a base "
        "without noting investment-income distortion on this name."
    ),
    "false_missing_data_contradiction": (
        "We could not publish our rating because the narrative said key data were missing "
        "even though price or cash-flow figures appear in this brief."
    ),
    "growth_acceleration_on_incompatible_bases": (
        "We could not publish our rating because earnings growth was described as "
        "accelerating or slowing across incompatible GAAP and consensus bases."
    ),
    "regulatory_risk_not_in_headline": (
        "We could not publish our rating because a risk line cited a headline as regulatory "
        "when the article did not support that framing."
    ),
}


_BLOCK_PLAIN_ENGLISH = _BLOCK_LEAD


def _block_rule_slug(rule: str) -> str:
    if not rule.startswith(BLOCK_PREFIX):
        return rule
    body = rule[len(BLOCK_PREFIX) :]
    return body.split(":", 1)[0]


def compose_user_block_message(
    block_rules: List[str],
    drop_log: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Single paragraph a retail reader can understand."""
    primary = block_rules[0] if block_rules else "block:unknown"
    slug = _block_rule_slug(primary)
    lead = _BLOCK_LEAD.get(
        slug,
        "We could not publish our BUY/HOLD/SELL because this brief failed a quality check.",
    )
    drop_log = drop_log or []
    drop_text = investor_facing_drop_summary(drop_log)
    tail = (
        "This is not telling you to sell or hold the stock; it only means we withhold "
        "our own call. Yahoo Street consensus below is separate third-party data."
    )
    if drop_text and drop_text not in lead:
        return f"{lead} {drop_text} {tail}"
    return f"{lead} {tail}"


def build_no_rating_envelope(block_rules: List[str]) -> Dict[str, Any]:
    primary = block_rules[0] if block_rules else "block:unknown"
    slug = _block_rule_slug(primary)
    plain = _BLOCK_PLAIN_ENGLISH.get(
        slug,
        "This brief did not pass a publish check, so the call and price targets were removed.",
    )
    return {
        "headline": "No rating for this brief",
        "plain_english_reason": plain,
        "block_rule": primary,
        "what_was_removed": [
            "StockWellness BUY / HOLD / SELL call",
            "cited thesis claims tied to our rating",
        ],
        "what_you_can_still_read": [
            "Yahoo third-party Street consensus and targets (labeled, not our rating)",
            "fundamentals and trend grid",
            "company and macro news sections",
        ],
        "learn_next": (
            "A withheld rating is not a HOLD. No rating means the brief failed its own "
            "evidence checks. Educational only, not financial advice."
        ),
    }


def _partition_warnings(warnings: List[str]) -> Tuple[List[str], List[str]]:
    blocks: List[str] = []
    degraded: List[str] = []
    for w in warnings:
        if w.startswith(BLOCK_PREFIX):
            blocks.append(w)
        elif w.startswith("degraded:") or w.startswith("macro_headlines") or w.startswith("company_headlines"):
            degraded.append(w)
        elif "internal tokens" in w:
            blocks.append(f"block:leaked_internal_text:{w}")
        else:
            degraded.append(w)
    return blocks, degraded


def scrub_valuation_basis(basis: Any) -> Any:
    """Remove street target / upside from a valuation_basis object."""
    if not isinstance(basis, dict):
        return basis
    cleaned = dict(basis)
    for key in (
        "street_target_mean",
        "target_upside_pct",
        "pe_on_current_year_eps",
        "pe_on_forward_year_eps",
    ):
        cleaned.pop(key, None)
    return cleaned


def scrub_withheld_analysis(analysis: Dict[str, Any]) -> Dict[str, Any]:
    """Post-gate fields attached later (memo, rag) must respect withhold."""
    out = dict(analysis)
    if not out.get("verdict_withheld"):
        return out
    if out.get("valuation_basis"):
        out["valuation_basis"] = scrub_valuation_basis(out["valuation_basis"])
    out.pop("research_memo", None)
    out.pop("rationale", None)
    rag = out.get("rag_context")
    if isinstance(rag, dict):
        rag = dict(rag)
        rag.pop("macro_brief", None)
        rag.pop("issuer_web_hits", None)
        out["rag_context"] = rag
    return out


def strip_unpublished_verdict(analysis: Dict[str, Any]) -> Dict[str, Any]:
    """Remove rating, thesis, and target-derived narrative from a blocked brief."""
    out = dict(analysis)
    out["recommendation"] = None
    out["rating_display"] = "No rating"
    out["verdict_withheld"] = True
    out["claims"] = []
    out.pop("valuation_basis", None)
    out["executive_summary"] = [
        "No rating: this brief did not pass publish checks. "
        "Fundamentals and news sections may still be useful for research."
    ]
    out.pop("recommendation_rationale", None)
    out["key_factors"] = []
    out["risks"] = []
    for field in (
        "valuation_view",
        "price_action_view",
        "change_the_call",
        "macro_view",
        "review_triggers",
        "publish_gate_banner",
    ):
        out[field] = ""
    out["suppress_valuation_multiples"] = True
    return out


_MULTIPLE_SUPPRESS_NOTE = (
    "Trailing P/E and PEG are hidden because other / non-operating income is a material "
    "share of pre-tax income (quarterly filing check, threshold 5%)."
)
_INCOMPLETE_DISTORTION_NOTE = (
    "P/E and PEG are shown; the earnings distortion check could not be completed from "
    "quarterly filing lines."
)


def suppress_multiples_in_payload(result: Dict[str, Any]) -> Dict[str, Any]:
    """Remove P/E and PEG from API payload when publish gate flagged unreliable multiples."""
    analysis = result.get("analysis") or {}
    if not analysis.get("suppress_valuation_multiples"):
        return result
    out = dict(result)
    a = dict(analysis)
    a["valuation_multiples_note"] = _MULTIPLE_SUPPRESS_NOTE
    out["analysis"] = a

    cd = dict(out.get("company_data") or {})
    for key in (
        "pe_ratio",
        "pe_ratio_display",
        "forward_pe",
        "forward_pe_display",
    ):
        cd.pop(key, None)
    out["company_data"] = cd

    snap = dict(out.get("evidence_snapshot") or {})
    for key in ("peg_ratio", "peg_implied_growth_pct", "peg_context"):
        snap.pop(key, None)
    vb = snap.get("valuation_basis")
    if isinstance(vb, dict):
        vb = dict(vb)
        vb.pop("trailing_pe", None)
        snap["valuation_basis"] = vb
    out["evidence_snapshot"] = snap
    return out


def sanitize_payload_for_gate(result: Dict[str, Any]) -> Dict[str, Any]:
    """Strip our-analysis fields when verdict withheld; keep Yahoo consensus on company_data."""
    analysis = result.get("analysis") or {}
    if not analysis.get("verdict_withheld"):
        return result
    out = dict(result)
    out["analysis"] = scrub_withheld_analysis(dict(analysis))
    snap = dict(out.get("evidence_snapshot") or {})
    if snap.get("valuation_basis"):
        snap["valuation_basis"] = scrub_valuation_basis(snap["valuation_basis"])
    out["evidence_snapshot"] = snap
    return out


def apply_publish_gate(
    analysis: Dict[str, Any],
    *,
    citation_coverage: Optional[float] = None,
    claims_before: int = 0,
    flagged_events: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[Dict[str, Any], str]:
    """
    Set brief_status: ok | degraded | blocked.

    Block reasons are prefixed with block: in brief_quality_warnings.
    """
    out = dict(analysis)
    warnings = list(out.get("brief_quality_warnings") or [])
    claims = out.get("claims") or []

    block_rules, degrade_rules = _partition_warnings(warnings)

    if claims_before > 0 and not claims:
        block_rules.append("block:no_cited_claims_after_gate")
    elif not claims:
        block_rules.append("block:no_cited_claims")

    if citation_coverage is not None and citation_coverage < 0.35:
        degrade_rules.append(f"degraded:low_citation_coverage:{citation_coverage}")

    status = "ok"
    if block_rules:
        status = "blocked"
    elif degrade_rules:
        status = "degraded"

    reasons = (block_rules + degrade_rules)[:16]
    out["brief_quality_warnings"] = warnings
    out["brief_status"] = status
    out["publish_block_rules"] = block_rules
    out["publish_degrade_rules"] = degrade_rules
    out["publish_gate_reasons"] = reasons

    if status == "blocked":
        if flagged_events:
            out["flagged_events"] = flagged_events[:12]
        out = strip_unpublished_verdict(out)
        if flagged_events:
            out["flagged_events"] = flagged_events[:12]
        envelope = build_no_rating_envelope(block_rules)
        drop_log = out.get("citation_drop_log") or []
        user_summary = compose_user_block_message(block_rules, drop_log)
        envelope["user_summary"] = user_summary
        out["verdict_status"] = "no_rating"
        out["no_rating"] = envelope
        out["publish_gate_banner"] = user_summary
    elif status == "degraded":
        out.pop("no_rating", None)
        out["verdict_status"] = "rated"
        parts = ["Brief completeness warning:"]
        if any("pe_peg_unreliable" in r or "pe_distortion" in r for r in degrade_rules):
            parts.append(
                "trailing P/E and PEG may be hidden or unreliable because investment income "
                "can distort GAAP earnings;"
            )
        if any("sparse_review_triggers" in r for r in degrade_rules):
            parts.append("fewer review triggers than we aim for;")
        if any("peer_claim" in r for r in degrade_rules):
            parts.append("an executive bullet lacked a matching cited claim;")
        if any("buy_without_sell" in r for r in degrade_rules):
            parts.append("no SELL-path review trigger on a BUY call;")
        if len(parts) == 1:
            parts.append(
                "some tape or valuation context may be incomplete."
            )
        else:
            parts.append(" read sections II and IV alongside the rating.")
        out["publish_gate_banner"] = " ".join(parts)
        if any("pe_distortion_check_incomplete" in r for r in degrade_rules):
            out["valuation_multiples_note"] = _INCOMPLETE_DISTORTION_NOTE
        if any("pe_peg_unreliable_other_income" in r for r in degrade_rules):
            out["suppress_valuation_multiples"] = True
    else:
        out.pop("no_rating", None)
        out["verdict_status"] = "rated"

    drop_summary = investor_facing_drop_summary(out.get("citation_drop_log") or [])
    if drop_summary:
        out["citation_drop_summary"] = drop_summary
        nr = out.get("no_rating")
        if isinstance(nr, dict):
            nr = dict(nr)
            nr["citation_drop_summary"] = drop_summary
            out["no_rating"] = nr

    return out, status