#!/usr/bin/env python3

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.brief_quality import attach_brief_quality
from utils.claim_sanitize import ensure_fcf_capex_risk_claim, scrub_incompatible_growth_momentum
from utils.data_consistency import scrub_false_missing_data_narrative
from utils.executive_sync import attach_recommendation_tie_back
from utils.trend_analysis import compute_trend_block, rsi_14


def _pack_with_tape_and_fcf():
    return {
        "trend": {"available": True, "last_close": 455.54, "rsi_14": 59.24, "ret_3m_pct": -1.5},
        "quarterly_summary": {"fcf": 12_000_000_000, "capex": 39_400_000_000},
        "catalog": [
            {"id": "yahoo.q.fcf", "value": 12_000_000_000},
            {"id": "yahoo.q.capex", "value": 39_400_000_000},
            {"id": "yahoo.eps_growth_1y", "value": 20.67},
            {"id": "yahoo.eps_growth_0y", "value": 11.87},
            {"id": "yahoo.eps_growth_fy_consensus", "value": 20.0},
        ],
    }


def test_scrub_false_missing_price_and_fcf():
    pack = _pack_with_tape_and_fcf()
    raw = (
        "We rate BUY because no price history was supplied and cash flow figures were not supplied. "
        "Forward P/E looks reasonable."
    )
    out = scrub_false_missing_data_narrative(raw, pack)
    assert "no price history" not in out.lower()
    assert "cash flow figures were not" not in out.lower()
    assert "Forward P/E" in out


def test_tie_back_replaces_rationale_that_denies_supplied_data():
    pack = _pack_with_tape_and_fcf()
    analysis = {
        "recommendation": "BUY",
        "recommendation_rationale": (
            "We rate BUY but no price history or cash flow were supplied in the memo."
        ),
        "macro_view": "Macro is stable.",
        "price_action_view": "Last session close about $455.54.",
        "valuation_view": "Forward P/E near 28.",
        "claims": [
            {"role": "driver", "text": "Upside case.", "evidence_ids": ["yahoo.forward_pe"]},
            {"role": "risk", "text": "Macro risk.", "evidence_ids": ["news.macro.0"]},
        ],
    }
    out = attach_recommendation_tie_back(analysis, symbol="MSFT", evidence_pack=pack)
    rat = out["recommendation_rationale"].lower()
    assert "not supplied" not in rat
    assert "buy" in rat


def test_growth_acceleration_scrubbed_to_consensus_only():
    pack = _pack_with_tape_and_fcf()
    analysis = {
        "claims": [
            {
                "role": "driver",
                "text": "EPS growth is accelerating from 11.9% GAAP to 20.7% next year.",
                "evidence_ids": ["yahoo.eps_yoy", "yahoo.eps_growth_1y"],
            }
        ]
    }
    out = scrub_incompatible_growth_momentum(analysis, pack)
    text = out["claims"][0]["text"]
    assert "accelerat" not in text.lower()
    assert "20.7" in text
    assert out["claims"][0]["evidence_ids"] == [
        "yahoo.eps_growth_1y",
        "yahoo.eps_current_year",
        "yahoo.forward_eps",
    ]


def test_ensure_fcf_capex_risk_claim_injects_bear_line():
    pack = _pack_with_tape_and_fcf()
    analysis = {
        "claims": [
            {"role": "driver", "text": "Cheap forward P/E.", "evidence_ids": ["yahoo.forward_pe"]},
            {"role": "risk", "text": "Macro headlines.", "evidence_ids": ["news.macro.0"]},
        ]
    }
    out = ensure_fcf_capex_risk_claim(analysis, pack)
    risks = [c for c in out["claims"] if c["role"] == "risk"]
    assert any("39.4B" in c["text"] for c in risks)
    assert any("yahoo.q.capex" in c["evidence_ids"] for c in risks)


def test_visible_field_missing_claim_scrubbed_when_tape_present():
    pack = _pack_with_tape_and_fcf()
    analysis = {
        "recommendation": "BUY",
        "valuation_view": "Fine.",
        "price_action_view": "No price history in the supplied data.",
        "claims": [
            {"role": "driver", "text": "A.", "evidence_ids": ["yahoo.forward_pe"]},
            {"role": "risk", "text": "B.", "evidence_ids": ["yahoo.q.capex"]},
        ],
    }
    out = attach_brief_quality(
        analysis,
        news_bundle={"company_news": [], "company_news_status": "fresh"},
        evidence_pack=pack,
    )
    assert "no price history" not in (out.get("price_action_view") or "").lower()
    warnings = out.get("brief_quality_warnings") or []
    assert not any("false_missing_data_contradiction" in w for w in warnings)


def test_rsi_matches_fixed_closes():
    # Monotone rise over 30 sessions -> high RSI on last bar
    closes = [100.0 + i * 0.5 for i in range(30)]
    assert rsi_14(closes) is not None
    assert rsi_14(closes) > 70

    rows = [{"close": c, "volume": 1_000_000} for c in closes]
    block = compute_trend_block(rows)
    assert block.get("available") is True
    assert block["rsi_14"] == rsi_14(closes)
    assert block["return_3m_pct"] == block["ret_3m_pct"]