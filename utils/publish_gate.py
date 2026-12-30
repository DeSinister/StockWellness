"""Certify briefs before UI. Block = no rating; do not substitute HOLD (also advice)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

# Named rules (documented in README / council synthesis)
BLOCK_PREFIX = "block:"
DEGRADED_PREFIX = "degraded:"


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


def strip_unpublished_verdict(analysis: Dict[str, Any]) -> Dict[str, Any]:
    """Remove rating, thesis, and target-derived narrative from a blocked brief."""
    out = dict(analysis)
    out["recommendation"] = None
    out["rating_display"] = "No rating"
    out["verdict_withheld"] = True
    out["claims"] = []
    out["executive_summary"] = [
        "No rating: this brief did not pass publish checks. "
        "Fundamentals and news sections may still be useful for research."
    ]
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


def sanitize_payload_for_gate(result: Dict[str, Any]) -> Dict[str, Any]:
    """Strip target-upside fields from API payload when verdict withheld."""
    if not (result.get("analysis") or {}).get("verdict_withheld"):
        return result
    out = dict(result)
    snap = dict(out.get("evidence_snapshot") or {})
    snap["target_upside_pct"] = None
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
        out = strip_unpublished_verdict(out)
        out["publish_gate_banner"] = (
            "Publish check failed "
            f"({', '.join(r.replace('block:', '') for r in block_rules[:3])}). "
            "No rating or price-target thesis is shown."
        )
    elif status == "degraded":
        out["publish_gate_banner"] = (
            "Brief completeness warning: some tape or valuation multiples may be incomplete. "
            "Read sections II and IV alongside the rating."
        )
        if out.get("suppress_valuation_multiples"):
            pass
        elif any("pe_peg_unreliable" in r for r in degrade_rules):
            out["suppress_valuation_multiples"] = True

    return out, status