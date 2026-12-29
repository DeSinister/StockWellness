"""Persistent counter for fulfilled /analyze responses (portfolio telemetry)."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path

_LOCK = threading.Lock()
_STATS_PATH = Path(
    os.getenv(
        "REQUEST_STATS_PATH",
        Path(__file__).resolve().parent.parent / "data" / "request_stats.json",
    )
)


def _ensure_parent() -> None:
    _STATS_PATH.parent.mkdir(parents=True, exist_ok=True)


def _read() -> dict:
    _ensure_parent()
    if not _STATS_PATH.exists():
        return {"analyze_requests_fulfilled": 0}
    try:
        with open(_STATS_PATH, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {"analyze_requests_fulfilled": 0}
        data.setdefault("analyze_requests_fulfilled", 0)
        return data
    except (OSError, json.JSONDecodeError):
        return {"analyze_requests_fulfilled": 0}


def _write(data: dict) -> None:
    _ensure_parent()
    tmp = _STATS_PATH.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    tmp.replace(_STATS_PATH)


def get_request_stats() -> dict:
    with _LOCK:
        return dict(_read())


def increment_analyze_fulfilled() -> int:
    with _LOCK:
        data = _read()
        count = int(data.get("analyze_requests_fulfilled", 0)) + 1
        data["analyze_requests_fulfilled"] = count
        _write(data)
        return count
