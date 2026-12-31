#!/usr/bin/env python3
"""AAPL-style fixture: show P/E, cited bull+risk, no Microsoft-only disclosure."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FIX = ROOT / "tests" / "fixtures" / "publish_gate"

from utils.brief_quality import attach_brief_quality  # noqa: E402
from utils.citation_check import enforce_citations  # noqa: E402
from utils.earnings_distortion import should_suppress_valuation_multiples  # noqa: E402
from utils.grounded_fields import apply_grounded_fields  # noqa: E402
from utils.publish_gate import apply_publish_gate  # noqa: E402
from utils.valuation_prose import apply_server_valuation_prose  # noqa: E402


def _load(name: str):
    return json.loads((FIX / name).read_text())


def test_aapl_ok_publish_pipeline():
    analysis = _load("aapl_ok_analysis.json")
    evidence_pack = _load("aapl_ok_evidence.json")
    news_bundle = _load("aapl_ok_news.json")
    company = {
        "symbol": "AAPL",
        "name": "Apple Inc.",
        "sector": "Technology",
        "pe_ratio": 37.9,
        "forward_pe": 35.0,
    }
    assert not should_suppress_valuation_multiples(evidence_pack)

    claims_before = len(analysis.get("claims") or [])
    analysis, cov = enforce_citations(analysis, evidence_pack)
    assert len(analysis.get("claims") or []) == 2, analysis.get("citation_drop_log")
    analysis = apply_grounded_fields(
        analysis,
        news_bundle=news_bundle,
        evidence_pack=evidence_pack,
        company_data=company,
    )
    lim = analysis.get("coverage_limitations") or ""
    assert "OpenAI" not in lim
    analysis = apply_server_valuation_prose(
        analysis, evidence_pack=evidence_pack, company_data=company
    )
    assert not analysis.get("suppress_valuation_multiples")
    assert "OpenAI" not in (analysis.get("valuation_view") or "")

    analysis = attach_brief_quality(
        analysis,
        news_bundle=news_bundle,
        evidence_pack=evidence_pack,
        claims_before=claims_before,
    )
    analysis, status = apply_publish_gate(
        analysis, citation_coverage=cov, claims_before=claims_before
    )
    assert status == "ok", analysis.get("publish_block_rules")
    roles = {c.get("role") for c in analysis.get("claims") or []}
    assert roles == {"driver", "risk"}