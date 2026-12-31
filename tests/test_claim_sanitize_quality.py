#!/usr/bin/env python3

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.brief_quality import attach_brief_quality, user_facing_violations
from utils.claim_sanitize import polish_visible_investor_copy


def test_polish_strips_ids_before_leak_audit():
    analysis = {
        "claims": [
            {
                "role": "driver",
                "text": "EPS grew 10%.yahoo.eps_growth_fy_consensus",
                "evidence_ids": ["yahoo.eps_growth_fy_consensus"],
            },
            {
                "role": "risk",
                "text": "Macro risk from headlines.",
                "evidence_ids": ["news.macro.0"],
            },
        ],
        "macro_view": "Rates matter.",
    }
    out = attach_brief_quality(
        analysis,
        news_bundle={"company_news_status": "fresh", "global_news": [{"title": "Fed"}]},
        evidence_pack={
            "catalog": [
                {"id": "yahoo.eps_growth_fy_consensus", "value": 10},
                {"id": "news.macro.0", "value": "Fed"},
            ],
            "macro_headlines_citable": True,
        },
        claims_before=2,
    )
    assert not user_facing_violations(out["claims"][0]["text"])
    assert not any(w.startswith("block:leaked_internal") for w in out.get("brief_quality_warnings") or [])