#!/usr/bin/env python3

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.sec_companyfacts import extract_consolidated_snapshot

FIX = ROOT / "tests" / "fixtures" / "sec_companyfacts_min.json"


def test_extract_fy_and_quarter_yoy():
    raw = json.loads(FIX.read_text())
    snap = extract_consolidated_snapshot(raw)
    assert snap["status"] == "ok"
    assert snap["latest_fy_revenue"] == 120
    assert snap["latest_fy_eps_diluted"] == 2.5
    assert snap["latest_q_revenue"] == 32
    assert snap["latest_q_revenue_yoy_pct"] == round((32 - 28) / 28 * 100, 2)
    assert snap["latest_q_op_income"] == 10
    assert snap["latest_q_ocf"] == 50
    assert snap["latest_q_capex"] == -8