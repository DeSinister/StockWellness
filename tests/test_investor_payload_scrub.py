#!/usr/bin/env python3
"""Blocked payloads must not leak targets or research memo."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.publish_gate import sanitize_payload_for_gate


def test_withheld_scrubs_nested_targets():
    payload = {
        "analysis": {
            "verdict_withheld": True,
            "valuation_basis": {
                "trailing_pe": 20,
                "street_target_mean": 180.5,
                "target_upside_pct": 12.3,
            },
            "research_memo": {"observations": ["Cheap vs peers"]},
            "rag_context": {"macro_brief": "Fed cuts"},
        },
        "company_data": {"target_mean_price": 180},
        "evidence_snapshot": {
            "target_upside_pct": 12,
            "valuation_basis": {"street_target_mean": 180, "target_upside_pct": 12},
        },
    }
    out = sanitize_payload_for_gate(payload)
    analysis_blob = json.dumps(out["analysis"]).lower()
    assert "street_target_mean" not in analysis_blob
    assert "research_memo" not in out["analysis"]
    assert "macro_brief" not in (out["analysis"].get("rag_context") or {})
    assert out["company_data"].get("target_mean_price") == 180
    assert out["evidence_snapshot"].get("target_upside_pct") == 12


if __name__ == "__main__":
    test_withheld_scrubs_nested_targets()
    print("OK investor payload scrub")