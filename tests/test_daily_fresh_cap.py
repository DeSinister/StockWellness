#!/usr/bin/env python3
"""Daily fresh-run cap (STOCKWELLNESS_DAILY_FRESH_CAP)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils import request_stats as rs  # noqa: E402


def test_daily_cap_blocks_when_exceeded(monkeypatch, tmp_path):
    monkeypatch.setenv("REQUEST_STATS_PATH", str(tmp_path / "stats.json"))
    monkeypatch.setenv("STOCKWELLNESS_DAILY_FRESH_CAP", "2")
    a, u, c = rs.try_consume_daily_fresh_slot()
    assert a and c == 2
    b, _, _ = rs.try_consume_daily_fresh_slot()
    assert b
    d, used, cap = rs.try_consume_daily_fresh_slot()
    assert not d and used == 2 and cap == 2