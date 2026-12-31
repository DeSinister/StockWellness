#!/usr/bin/env python3
"""Pre-ship gate regressions: material-news semantics, multiples suppress, prose."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.brief_quality import (
    attach_brief_quality,
    audit_material_company_news_in_risks,
    audit_user_facing_analysis,
)
from utils.publish_gate import apply_publish_gate, suppress_multiples_in_payload

FIX = ROOT / "tests" / "fixtures" / "publish_gate"


def test_material_risk_must_address_headline():
    news = {
        "company_news": [
            {
                "title": "Google faces cyber breach affecting cloud credentials",
                "description": "Security researchers disclosed a breach.",
            }
        ]
    }
    bad = {
        "claims": [
            {
                "text": "Revenue growth remains strong this quarter.",
                "role": "risk",
                "evidence_ids": ["news.company.0"],
            }
        ]
    }
    assert audit_material_company_news_in_risks(bad, news) == [
        "block:material_company_news_not_in_risks"
    ]
    ok = {
        "claims": [
            {
                "text": "Cyber breach headlines require monitoring of cloud credentials.",
                "role": "risk",
                "evidence_ids": ["news.company.0"],
            }
        ]
    }
    assert audit_material_company_news_in_risks(ok, news) == []


def test_prose_audit_in_claims():
    warnings = audit_user_facing_analysis(
        {"claims": [{"text": "See yahoo.trailing_pe for valuation.", "role": "driver"}]}
    )
    assert any(w.startswith("block:leaked_internal_text:claims") for w in warnings)


def test_suppress_multiples_payload():
    payload = {
        "analysis": {"suppress_valuation_multiples": True, "recommendation": "HOLD"},
        "company_data": {"pe_ratio": 14.7, "forward_pe": 12, "market_cap": 1},
        "evidence_snapshot": {"peg_ratio": 1.2, "peg_implied_growth_pct": 10},
    }
    out = suppress_multiples_in_payload(payload)
    assert "pe_ratio" not in out["company_data"]
    assert "peg_ratio" not in out["evidence_snapshot"]


def test_ttm_unknown_degrades():
    analysis = copy.deepcopy(json.loads((FIX / "googl_ok_analysis.json").read_text()))
    evidence = {
        "catalog": [
            {"id": "yahoo.q.status", "value": "ok: yfinance"},
            {"id": "yahoo.q.investment_gains_ttm", "value": None},
            {"id": "yahoo.q.investment_gains", "value": None},
            {"id": "yahoo.q.net_income_ttm", "value": 1000},
        ]
    }
    analysis = attach_brief_quality(
        analysis, news_bundle={"company_news": []}, evidence_pack=evidence
    )
    assert any("pe_peg_unreliable_investment_gains_unknown" in w for w in analysis.get("brief_quality_warnings", []))


if __name__ == "__main__":
    test_material_risk_must_address_headline()
    test_prose_audit_in_claims()
    test_suppress_multiples_payload()
    test_ttm_unknown_degrades()
    print("OK ship gate tests")