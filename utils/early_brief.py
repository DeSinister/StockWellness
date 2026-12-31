"""No-LLM brief when prerequisites fail (saves tokens, fail closed)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional

from .publish_gate import apply_publish_gate


def should_skip_llm(news_bundle: Dict[str, Any]) -> bool:
    return (news_bundle.get("company_news_status") or "fresh").lower() == "failed"


def build_preflight_blocked_analysis(
    *,
    ticker: str,
    company_data: Dict[str, Any],
    news_bundle: Dict[str, Any],
    block_rule: str = "block:company_news_unscreened",
) -> Dict[str, Any]:
    analysis: Dict[str, Any] = {
        "recommendation": None,
        "ticker": ticker,
        "brief_quality_warnings": [block_rule],
        "claims": [],
        "executive_summary": [],
        "macro_view": (
            "Company news could not be screened this run, so no rating was generated."
        ),
        "preflight_blocked": True,
    }
    analysis, _status = apply_publish_gate(analysis, claims_before=0)
    return analysis


def build_early_result(
    *,
    ticker: str,
    company_data: Dict[str, Any],
    price_data: list,
    news_bundle: Dict[str, Any],
    evidence_pack: Dict[str, Any],
    chart_data: Optional[Any],
) -> Dict[str, Any]:
    analysis = build_preflight_blocked_analysis(
        ticker=ticker,
        company_data=company_data,
        news_bundle=news_bundle,
    )
    return {
        "success": True,
        "ticker": ticker,
        "company_data": company_data,
        "price_data": price_data,
        "analysis": analysis,
        "chart_data": chart_data,
        "evidence_snapshot": {
            "trend": evidence_pack.get("trend"),
            "statement_trends": evidence_pack.get("statement_trends"),
            "peer_snapshot": evidence_pack.get("peer_snapshot"),
            "spot_price": evidence_pack.get("spot_price"),
        },
        "generated_at": datetime.now().isoformat(),
        "llm_skipped": True,
    }