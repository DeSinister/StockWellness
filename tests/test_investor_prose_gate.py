#!/usr/bin/env python3
"""Server-owned fields must pass user-facing prose audit after valuation templates."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.brief_quality import attach_brief_quality, user_facing_violations  # noqa: E402
from utils.grounded_fields import apply_grounded_fields, macro_view_from_bundle  # noqa: E402
from utils.valuation_prose import apply_server_valuation_prose  # noqa: E402


def test_macro_and_valuation_templates_clean():
    news_bundle = {
        "global_source": "tavily",
        "global_news": [{"title": "Fed holds rates steady", "description": ""}],
        "company_news": [],
        "company_news_status": "fresh",
    }
    macro = macro_view_from_bundle(news_bundle)
    assert not user_facing_violations(macro), macro

    evidence_pack = {
        "catalog": [
            {"id": "yahoo.eps_current_year", "value": 20.08},
            {"id": "yahoo.eps_prior_fy_gaap", "value": 17.28},
            {"id": "yahoo.eps_growth_fy_consensus", "value": 16.2},
            {"id": "yahoo.pe_current_year", "value": 24.5},
            {"id": "yahoo.q.status", "value": "ok"},
            {"id": "yahoo.q.fcf", "value": 18.6e9},
            {"id": "yahoo.q.capex", "value": 15e9},
            {"id": "yahoo.current_price", "value": 492.0},
        ],
        "spot_price": 492.0,
        "target_upside_pct": 8.0,
        "trend": {"return_3m_pct": 5.0, "rsi_14": 58, "rsi_label": "neutral"},
    }
    company = {
        "symbol": "MSFT",
        "pe_ratio": 24.12,
        "forward_pe": 22.0,
        "target_mean_price": 530.0,
    }
    analysis = apply_grounded_fields(
        {"claims": [], "recommendation": "HOLD"},
        news_bundle=news_bundle,
        evidence_pack=evidence_pack,
        company_data=company,
    )
    analysis = apply_server_valuation_prose(
        analysis, evidence_pack=evidence_pack, company_data=company
    )
    analysis = attach_brief_quality(
        analysis,
        news_bundle=news_bundle,
        evidence_pack=evidence_pack,
        claims_before=0,
    )
    leaks = [
        w
        for w in analysis.get("brief_quality_warnings") or []
        if w.startswith("block:leaked_internal_text")
    ]
    assert not leaks, (analysis.get("valuation_view"), analysis.get("macro_view"), leaks)