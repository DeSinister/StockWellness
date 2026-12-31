#!/usr/bin/env python3

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.grounded_fields import valuation_basis_from_pack
from utils.valuation_prose import apply_server_valuation_prose


def test_suppressed_multiples_template():
    evidence = {
        "catalog": [
            {"id": "yahoo.q.status", "value": "ok: yfinance"},
            {"id": "yahoo.q.pretax_income_ttm", "value": 10000},
            {"id": "yahoo.q.other_income_ttm", "value": 800},
            {"id": "yahoo.q.earnings_distortion_pct", "value": 8.0},
            {"id": "yahoo.current_price", "value": 100},
        ],
        "spot_price": 100,
        "trend": {"return_3m_pct": 5.0},
    }
    company = {"symbol": "TEST", "pe_ratio": 20, "forward_pe": 15}
    analysis = {
        "valuation_view": "Cheap at 14x P/E.",
        "price_action_view": "PEG looks attractive.",
        "valuation_basis": valuation_basis_from_pack(evidence, company),
    }
    out = apply_server_valuation_prose(
        analysis, evidence_pack=evidence, company_data=company
    )
    assert out.get("suppress_valuation_multiples")
    assert "omitted" in out["valuation_view"] or "not used" in out["valuation_view"]
    assert "14x" not in out["valuation_view"]