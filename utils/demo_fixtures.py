"""Static demo payloads for UI development (MSFT / AAPL)."""
from __future__ import annotations

import copy
import json
from pathlib import Path

_FIXTURE_PATH = Path(__file__).resolve().parent.parent / "static" / "fixtures" / "demo-reports.json"
_CACHE: dict | None = None

DEMO_TICKERS = frozenset({"MSFT", "AAPL", "DEMO"})


def _load() -> dict:
    global _CACHE
    if _CACHE is None:
        _CACHE = json.loads(_FIXTURE_PATH.read_text(encoding="utf-8"))
    return _CACHE


def demo_enabled() -> bool:
    import os

    flag = os.getenv("USE_DEMO_ANALYSIS", "").strip().lower()
    if flag in ("0", "false", "no", "off"):
        return False
    if flag in ("1", "true", "yes", "on"):
        return True
    if os.getenv("FLASK_ENV", "").strip().lower() == "production":
        return False
    return os.getenv("FLASK_DEBUG", "").strip().lower() in ("1", "true", "yes")


def demo_banner_visible() -> bool:
    """Desk banner only when demo fixtures are explicitly opted in."""
    import os

    flag = os.getenv("USE_DEMO_ANALYSIS", "").strip().lower()
    return flag in ("1", "true", "yes", "on")


def get_demo_report(ticker: str) -> dict | None:
    raw = (ticker or "").upper().strip()
    key = "MSFT" if raw == "DEMO" else raw
    data = _load().get(key)
    if not data:
        return None
    report = copy.deepcopy(data)
    report["ticker"] = key
    if report.get("company_data"):
        report["company_data"]["symbol"] = key
    return report