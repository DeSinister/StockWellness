"""Persistent counter for fulfilled stock analysis requests (for portfolio metrics)."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

_lock = threading.Lock()

_STATS_PATH = Path(
    os.environ.get(
        "STOCKWELLNESS_STATS_PATH",
        Path(__file__).resolve().parent.parent / "data" / "request_stats.json",
    )
)


def _ensure_parent() -> Path:
    _STATS_PATH.parent.mkdir(parents=True, exist_ok=True)
    return _STATS_PATH


def _read_unlocked() -> dict[str, Any]:
    path = _ensure_parent()
    if not path.is_file():
        return {"analyze_requests_fulfilled": 0}
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return {"analyze_requests_fulfilled": 0}
    data.setdefault("analyze_requests_fulfilled", 0)
    return data


def get_request_stats() -> dict[str, Any]:
    with _lock:
        return _read_unlocked().copy()


def increment_analyze_fulfilled() -> int:
    """Increment after a successful /analyze response (live, cache, or demo)."""
    with _lock:
        data = _read_unlocked()
        count = int(data.get("analyze_requests_fulfilled", 0)) + 1
        data["analyze_requests_fulfilled"] = count
        path = _ensure_parent()
        tmp = path.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
            fh.write("\n")
        tmp.replace(path)
        return count