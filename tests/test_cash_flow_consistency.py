#!/usr/bin/env python3

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.cash_flow_canonical import (
    reconcile_quarterly_fcf,
    trigger_predicate_met,
)
from utils.claim_sanitize import format_raw_large_numbers
from utils.grounded_fields import validate_review_triggers


def test_reconcile_prefers_ocf_minus_capex_on_sign_conflict():
    q = reconcile_quarterly_fcf(
        {
            "fcf": 40.6e9,
            "operating_cash_flow": 5e9,
            "capex": 39.8e9,
            "fcf_ttm": -38.1e9,
            "fcf_ttm_computed": -42.4e9,
        }
    )
    assert q["fcf"] < 0
    assert q["fcf_ttm"] == -42.4e9


def test_trigger_already_met_dropped():
    pack = {
        "catalog": [
            {"id": "yahoo.q.fcf", "value": -34.8e9},
            {"id": "yahoo.current_price", "value": 269},
        ]
    }
    triggers, prose = validate_review_triggers(
        [
            {
                "stance": "HOLD",
                "metric_id": "yahoo.q.fcf",
                "operator": "lt",
                "value": 0,
            },
            {
                "stance": "SELL",
                "metric_id": "yahoo.current_price",
                "operator": "gt",
                "value": 400,
            },
        ],
        pack,
    )
    assert len(triggers) == 1
    assert triggers[0]["metric_id"] == "yahoo.current_price"
    assert prose


def test_format_raw_large_numbers():
    assert "-$34.8B" in format_raw_large_numbers("flow was -34837000000.0 today")


def test_trigger_predicate():
    assert trigger_predicate_met("lt", 0, -1)
    assert not trigger_predicate_met("gt", 0, -1)