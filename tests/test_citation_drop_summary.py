#!/usr/bin/env python3

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.citation_drop_summary import summarize_citation_drops
from utils.publish_gate import apply_publish_gate


def test_summarize_groups_reasons():
    log = [
        {"reason": "numeric_mismatch_vs_catalog", "text": "a"},
        {"reason": "numeric_mismatch_vs_catalog", "text": "b"},
        {"reason": "invalid_evidence_ids", "text": "c"},
    ]
    s = summarize_citation_drops(log)
    assert "2× numbers in text did not match" in s
    assert "1× evidence ids not in" in s


def test_gate_attaches_summary_on_block():
    analysis = {
        "recommendation": "BUY",
        "claims": [],
        "citation_drop_log": [
            {"reason": "numeric_mismatch_vs_catalog", "role": "driver", "text": "x"},
        ],
        "brief_quality_warnings": [],
    }
    out, status = apply_publish_gate(
        analysis, citation_coverage=0.0, claims_before=2
    )
    assert status == "blocked"
    assert "did not match our Yahoo/SEC" in (out.get("citation_drop_summary") or "")
    assert (out.get("no_rating") or {}).get("user_summary")
    assert "not telling you to sell or hold" in (out.get("no_rating") or {}).get(
        "user_summary", ""
    )