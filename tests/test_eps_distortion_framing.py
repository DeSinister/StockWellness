#!/usr/bin/env python3

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.brief_quality import attach_brief_quality
from utils.claim_sanitize import apply_eps_distortion_framing


def test_auto_framing_avoids_distortion_block():
    evidence = {
        "catalog": [
            {"id": "yahoo.q.pretax_income_ttm", "value": 100},
            {"id": "yahoo.q.other_income_ttm", "value": 10},
            {"id": "yahoo.q.earnings_distortion_pct", "value": 10},
            {"id": "yahoo.eps_prior_fy_gaap", "value": 7.17},
            {"id": "yahoo.eps_growth_fy_consensus", "value": 33},
        ]
    }
    analysis = {
        "claims": [
            {
                "role": "driver",
                "text": "Consensus EPS growth is 33.89% vs prior GAAP 7.17.",
                "evidence_ids": [
                    "yahoo.eps_prior_fy_gaap",
                    "yahoo.eps_growth_fy_consensus",
                ],
            },
            {
                "role": "risk",
                "text": "Capex is elevated.",
                "evidence_ids": ["yahoo.q.capex"],
            },
        ],
        "macro_view": "Rates",
    }
    framed = apply_eps_distortion_framing(analysis, evidence)
    assert "investment income" in framed["claims"][0]["text"].lower()
    out = attach_brief_quality(
        framed,
        news_bundle={"company_news_status": "fresh", "global_news": []},
        evidence_pack={
            **evidence,
            "catalog": evidence["catalog"]
            + [{"id": "yahoo.q.capex", "value": 1}, {"id": "news.macro.0", "value": "x"}],
        },
    )
    assert not any(
        "gaap_eps_growth_without_distortion" in w for w in out.get("brief_quality_warnings") or []
    )