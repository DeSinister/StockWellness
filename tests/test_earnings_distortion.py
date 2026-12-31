#!/usr/bin/env python3

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.earnings_distortion import (
    should_suppress_valuation_multiples,
    other_income_distortion_pct,
)


def _pack(pretax, other, pct=None):
    cat = [
        {"id": "yahoo.q.pretax_income_ttm", "value": pretax},
        {"id": "yahoo.q.other_income_ttm", "value": other},
    ]
    if pct is not None:
        cat.append({"id": "yahoo.q.earnings_distortion_pct", "value": pct})
    return {"catalog": cat}


def test_aapl_like_low_distortion():
    pack = _pack(159_237_000_000, 1_174_000_000, 0.74)
    assert other_income_distortion_pct(pack) == 0.74
    assert not should_suppress_valuation_multiples(pack)


def test_msft_like_high_distortion_suppresses():
    pack = _pack(10_000, 800, 8.0)
    assert should_suppress_valuation_multiples(pack)


def test_missing_data_does_not_suppress():
    assert not should_suppress_valuation_multiples({"catalog": []})