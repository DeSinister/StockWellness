#!/usr/bin/env python3

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.coverage_copy import coverage_limitations_for


def test_limits_name_external_apis():
    text = coverage_limitations_for({"sector": "Technology"})
    assert "Yahoo" in text
    assert "not covered in this brief" not in text
    assert "API" in text or "feeds" in text


def test_amzn_aws_gap():
    text = coverage_limitations_for({"symbol": "AMZN", "sector": "Consumer Cyclical"})
    assert text == "AWS segment growth and adjusted earnings are not covered."