#!/usr/bin/env python3
"""Gate regression: GOOGL-style bad run must block; clean fixture must pass."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FIX = ROOT / "tests" / "fixtures" / "publish_gate"

from utils.brief_quality import attach_brief_quality
from utils.publish_gate import apply_publish_gate


def _load(name: str):
    return json.loads((FIX / name).read_text())


def run_case(label: str, analysis_name: str, ev_name: str, news_name: str, expect: str):
    analysis = _load(analysis_name)
    evidence_pack = _load(ev_name)
    news_bundle = _load(news_name)
    claims_before = len(analysis.get("claims") or [])
    analysis = attach_brief_quality(
        analysis,
        news_bundle=news_bundle,
        evidence_pack=evidence_pack,
        claims_before=claims_before,
    )
    analysis, status = apply_publish_gate(
        analysis, citation_coverage=0.9, claims_before=claims_before
    )
    assert status == expect, (label, status, analysis.get("publish_gate_reasons"))
    if expect == "blocked":
        assert analysis.get("verdict_status") == "no_rating"
        assert (analysis.get("no_rating") or {}).get("plain_english_reason")
        assert "leaked_internal_text" not in (
            analysis.get("publish_gate_banner") or ""
        )
    if expect == "blocked":
        assert analysis.get("verdict_withheld") is True
        assert analysis.get("recommendation") is None
    if expect == "ok":
        assert not analysis.get("verdict_withheld")
    print(f"OK {label} -> {status}")


if __name__ == "__main__":
    run_case("googl_bad", "googl_bad_analysis.json", "googl_bad_evidence.json", "googl_bad_news.json", "blocked")
    run_case("googl_ok", "googl_ok_analysis.json", "googl_ok_evidence.json", "googl_ok_news.json", "ok")
    run_case("aapl_ok", "aapl_ok_analysis.json", "aapl_ok_evidence.json", "aapl_ok_news.json", "ok")
    print("All publish_gate fixtures passed")