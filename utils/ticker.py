"""Ticker symbol validation (Yahoo-style symbols with optional . and -)."""

from __future__ import annotations

import re

_TICKER_RE = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")


def normalize_ticker(raw: str) -> str:
    return (raw or "").upper().strip()


def is_valid_ticker_symbol(ticker: str) -> bool:
    t = normalize_ticker(ticker)
    return bool(t) and bool(_TICKER_RE.match(t))