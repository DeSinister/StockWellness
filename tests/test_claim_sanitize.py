#!/usr/bin/env python3

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.claim_sanitize import strip_embedded_evidence_ids
from utils.valuation_prose import _format_usd_billions


def test_strip_embedded_ids():
    raw = "Growth 33%.yahoo.eps_growth_fy_consensus · yahoo.eps_prior_fy_gaap"
    out = strip_embedded_evidence_ids(raw)
    assert "yahoo." not in out
    assert "33%" in out


def test_negative_fcf_format():
    assert _format_usd_billions(-34.8e9) == "-$34.8B"
    assert _format_usd_billions(34.8e9) == "$34.8B"