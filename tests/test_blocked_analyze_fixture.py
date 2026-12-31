#!/usr/bin/env python3
"""Serialized blocked /analyze payload: gate, scrub, and multiples suppress."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.brief_quality import attach_brief_quality  # noqa: E402
from utils.publish_gate import (  # noqa: E402
    apply_publish_gate,
    sanitize_payload_for_gate,
    suppress_multiples_in_payload,
)
from utils.valuation_prose import apply_server_valuation_prose  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "publish_gate"
OUT = FIX / "blocked_analyze_response.json"


def finalize_api_payload(result: dict) -> dict:
    return suppress_multiples_in_payload(sanitize_payload_for_gate(result))


def _build_blocked_payload() -> dict:
    analysis = json.loads((FIX / "googl_bad_analysis.json").read_text())
    evidence_pack = json.loads((FIX / "googl_bad_evidence.json").read_text())
    news_bundle = json.loads((FIX / "googl_bad_news.json").read_text())
    claims_before = len(analysis.get("claims") or [])
    analysis = attach_brief_quality(
        analysis,
        news_bundle=news_bundle,
        evidence_pack=evidence_pack,
        claims_before=claims_before,
    )
    analysis = apply_server_valuation_prose(
        analysis,
        evidence_pack=evidence_pack,
        company_data={"symbol": "GOOGL", "name": "Alphabet Inc.", "pe_ratio": 14.7},
    )
    flagged = [{"news_id": "news.company.0", "title": "Cyber breach headline", "tags": ["cyber"]}]
    analysis, status = apply_publish_gate(
        analysis,
        citation_coverage=0.2,
        claims_before=claims_before,
        flagged_events=flagged,
    )
    assert status == "blocked"
    return {
        "success": True,
        "ticker": "GOOGL",
        "company_data": {
            "symbol": "GOOGL",
            "name": "Alphabet Inc.",
            "pe_ratio": 14.7,
            "forward_pe": 12.0,
            "target_mean_price": 200.0,
        },
        "price_data": [{"date": "2026-01-01", "close": 180.0}],
        "analysis": analysis,
        "chart_data": None,
        "evidence_snapshot": {
            "peg_ratio": 1.1,
            "target_upside_pct": 11.1,
            "valuation_basis": analysis.get("valuation_basis"),
        },
        "generated_at": "2026-01-01T00:00:00",
    }


def test_blocked_analyze_finalize_scrubs_targets_and_multiples():
    payload = finalize_api_payload(_build_blocked_payload())
    a = payload["analysis"]
    assert a.get("verdict_status") == "no_rating"
    assert a.get("recommendation") is None
    assert a.get("flagged_events")
    assert "pe_ratio" not in payload["company_data"]
    assert "target_mean_price" not in payload["company_data"]
    assert "target_upside_pct" not in payload.get("evidence_snapshot", {})
    assert "peg_ratio" not in payload.get("evidence_snapshot", {})
    nr = a.get("no_rating") or {}
    assert nr.get("plain_english_reason")


def test_write_blocked_fixture_snapshot():
    """Refresh tests/fixtures/publish_gate/blocked_analyze_response.json when gate shape changes."""
    payload = finalize_api_payload(_build_blocked_payload())
    OUT.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    assert OUT.is_file()