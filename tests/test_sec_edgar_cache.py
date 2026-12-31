#!/usr/bin/env python3
"""SEC ticker cache: single file, daily replace."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils import sec_edgar as se


def test_build_lookup_from_sec_shape():
    raw = {
        "0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
        "1": {"cik_str": 1652044, "ticker": "GOOGL", "title": "Alphabet Inc."},
    }
    lookup = se._build_lookup(raw)
    assert lookup["AAPL"]["cik"] == "0000320193"
    assert lookup["GOOGL"]["cik"] == "0001652044"


def test_cache_overwrites_single_file(monkeypatch, tmp_path):
    cache_file = tmp_path / "sec_company_tickers.json"
    monkeypatch.setattr(se, "TICKER_CACHE_PATH", cache_file)

    payload_v1 = {
        "cache_date_utc": "2099-01-01",
        "by_ticker": {"ZZ": {"cik": "0000000001", "title": "Old"}},
        "entry_count": 1,
    }
    se._write_cache(payload_v1)
    assert cache_file.is_file()
    assert not list(tmp_path.glob("sec_company_tickers*.json~"))

    payload_v2 = {
        "cache_date_utc": "2099-01-02",
        "by_ticker": {"AA": {"cik": "0000000002", "title": "New"}},
        "entry_count": 1,
    }
    se._write_cache(payload_v2)
    data = json.loads(cache_file.read_text())
    assert data["by_ticker"]["AA"]["title"] == "New"
    assert "ZZ" not in data["by_ticker"]
    assert len(list(tmp_path.glob("*.json"))) == 1