#!/usr/bin/env python3

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.executive_sync import harmonize_executive_summary


def test_drops_gains_bullet_without_risk():
    analysis = {
        "executive_summary": [
            "Strong cloud demand.",
            "OpenAI equity gains inflated GAAP earnings.",
        ],
        "claims": [
            {
                "role": "driver",
                "text": "Revenue grew",
                "evidence_ids": ["yahoo.q.revenue_yoy_pct"],
            },
        ],
    }
    out = harmonize_executive_summary(analysis)
    assert len(out["executive_summary"]) == 1


def test_keeps_gains_bullet_with_matching_risk():
    analysis = {
        "executive_summary": ["Investment gains distort GAAP EPS."],
        "claims": [
            {
                "role": "risk",
                "text": "Non-operating investment gains can distort trailing P/E.",
                "evidence_ids": ["yahoo.q.investment_gains_ttm"],
            },
        ],
    }
    out = harmonize_executive_summary(analysis)
    assert len(out["executive_summary"]) == 1