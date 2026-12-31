#!/usr/bin/env python3
"""Fail if server-owned brief fields leak catalog tokens into user-visible copy."""

from __future__ import annotations

import sys

sys.path.insert(0, ".")

from utils.brief_quality import attach_brief_quality, user_facing_violations
from utils.grounded_fields import macro_view_from_bundle
from utils.valuation_prose import apply_server_valuation_prose


def test_macro_display_clean():
    bundle = {
        "global_source": "tavily",
        "global_news": [{"title": "Fed keeps hiking rates", "description": ""}],
    }
    text = macro_view_from_bundle(bundle)
    bad = user_facing_violations(text)
    assert not bad, (text, bad)


def test_detects_leak():
    bad = user_facing_violations("Cite news.macro.0 in risks")
    assert bad


def test_valuation_template_clean():
    evidence = {
        "catalog": [
            {"id": "yahoo.eps_current_year", "value": 10},
            {"id": "yahoo.pe_current_year", "value": 20},
            {"id": "yahoo.q.status", "value": "ok"},
        ],
        "spot_price": 100,
        "trend": {"return_3m_pct": 1.0},
    }
    company = {"symbol": "X", "pe_ratio": 20}
    analysis = apply_server_valuation_prose(
        {"valuation_basis": {}},
        evidence_pack=evidence,
        company_data=company,
    )
    bad = user_facing_violations(analysis.get("valuation_view") or "")
    assert not bad, (analysis.get("valuation_view"), bad)
    w = attach_brief_quality(
        analysis,
        news_bundle={"company_news_status": "fresh", "company_news": []},
        evidence_pack=evidence,
    ).get("brief_quality_warnings") or []
    assert not any(x.startswith("block:leaked_internal_text:valuation_view") for x in w)


def test_audit_flags_block_prefix():
    from utils.brief_quality import audit_user_facing_analysis

    warnings = audit_user_facing_analysis({"macro_view": "Cite news.macro.0"})
    assert any(w.startswith("block:leaked_internal_text") for w in warnings)


if __name__ == "__main__":
    test_macro_display_clean()
    test_valuation_template_clean()
    test_detects_leak()
    print("OK user-facing prose checks")