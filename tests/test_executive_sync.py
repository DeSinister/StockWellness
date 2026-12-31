#!/usr/bin/env python3

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.executive_sync import (
    attach_recommendation_tie_back,
    harmonize_executive_summary,
)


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


def test_tie_back_uses_report_sections_not_claim_paste():
    driver = "EPS $9.60 implies 33.89% growth and 13.85% next year."
    analysis = {
        "recommendation": "HOLD",
        "executive_summary": [driver, "Trend indicators are mixed."],
        "macro_view": "Rates stay elevated; sector multiples compressed.",
        "price_action_view": "Shares lag the index over three months.",
        "valuation_view": "Street mean target implies modest upside.",
        "claims": [
            {"role": "driver", "text": driver, "evidence_ids": ["yahoo.forward_pe"]},
            {"role": "risk", "text": "Capex is elevated.", "evidence_ids": ["news.company.0"]},
        ],
    }
    out = attach_recommendation_tie_back(analysis, symbol="AMZN")
    rat = out["recommendation_rationale"]
    assert "HOLD" in rat.upper()
    assert "33.89" not in rat
    assert "Rates stay elevated" in rat or "lag the index" in rat
    assert driver not in " ".join(out["executive_summary"])


def test_tie_back_keeps_model_rationale_when_qualitative():
    prose = (
        "We rate HOLD because tape is soft, macro is cautious, and drivers do not "
        "clearly dominate risks over the next year."
    )
    analysis = {
        "recommendation": "HOLD",
        "recommendation_rationale": prose,
        "executive_summary": ["Extra context only."],
        "claims": [{"role": "driver", "text": "EPS up 40%", "evidence_ids": ["yahoo.eps_yoy"]}],
    }
    out = attach_recommendation_tie_back(analysis, symbol="X")
    assert out["recommendation_rationale"] == prose