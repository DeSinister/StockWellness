"""Certify briefs before UI. Block = no rating; do not substitute HOLD (also advice)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from .citation_drop_summary import investor_facing_drop_summary

# Named rules (documented in README / council synthesis)
BLOCK_PREFIX = "block:"
DEGRADED_PREFIX = "degraded:"

_BLOCK_PLAIN_ENGLISH = {
    "leaked_internal_text": (
        "Some investor-facing text still looked like internal catalog notation, "
        "so the buy/hold/sell call and price targets were removed."
    ),
    "eps_trailing_forward_gap_unexplained": (
        "Trailing earnings and forward consensus diverged by more than the pipeline allows "
        "without a clear reconciliation, so no rating is shown."
    ),
    "material_company_news_not_in_risks": (
        "A material company headline (for example cyber, legal, or capital markets) "
        "was not reflected in the risk section, so the call was withheld."
    ),
    "stale_growth_annual_without_quarterly_basis": (
        "Growth figures relied on annual data while fresher quarterly evidence exists but "
        "was not cited, so the rating was withheld."
    ),
    "no_cited_claims": "No thesis claims survived the evidence citation check.",
    "no_cited_claims_after_gate": "All thesis claims were removed because numbers or sources did not match the catalog.",
    "company_news_unscreened": (
        "Company news could not be screened this run (offline or failed feed), so no rating is shown."
    ),
    "verdict_one_sided_claims": (
        "The brief needs at least one cited bull case and one cited risk; this run did not, so no rating is shown."
    ),
    "macro_citation_not_in_tape": (
        "A macro claim cited a headline id that was not in this run's filtered tape, so no rating is shown."
    ),
}


def _block_rule_slug(rule: str) -> str:
    if not rule.startswith(BLOCK_PREFIX):
        return rule
    body = rule[len(BLOCK_PREFIX) :]
    return body.split(":", 1)[0]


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
            "BUY / HOLD / SELL call",
            "thesis claims",
            "price targets",
        ],
        "what_you_can_still_read": [
            "numbered evidence in the report grid",
            "company and macro news sections",
            "prices and trend context tied to evidence IDs",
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
    """Strip target-upside fields from API payload when verdict withheld."""
    analysis = result.get("analysis") or {}
    if not analysis.get("verdict_withheld"):
        return result
    out = dict(result)
    out["analysis"] = scrub_withheld_analysis(dict(analysis))
    snap = dict(out.get("evidence_snapshot") or {})
    snap.pop("target_upside_pct", None)
    if snap.get("valuation_basis"):
        snap["valuation_basis"] = scrub_valuation_basis(snap["valuation_basis"])
    out["evidence_snapshot"] = snap
    cd = dict(out.get("company_data") or {})
    for key in (
        "target_mean_price",
        "target_high_price",
        "target_low_price",
        "target_mean_price_display",
    ):
        cd.pop(key, None)
    out["company_data"] = cd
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
        out["verdict_status"] = "no_rating"
        out["no_rating"] = envelope
        banner = envelope["plain_english_reason"]
        out["publish_gate_banner"] = banner
    elif status == "degraded":
        out.pop("no_rating", None)
        out["verdict_status"] = "rated"
        out["publish_gate_banner"] = (
            "Brief completeness warning: some tape or valuation multiples may be incomplete. "
            "Read sections II and IV alongside the rating."
        )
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
        if out.get("publish_gate_banner"):
            out["publish_gate_banner"] = (
                f"{out['publish_gate_banner']} {drop_summary}"
            )

    return out, status