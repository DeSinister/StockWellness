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


def merge_cost_aggregate(trace: dict) -> None:
    with _LOCK:
        data = _read()
        agg = data.setdefault(
            "cost_aggregates",
            {
                "uncached_runs": 0,
                "total_input_tokens": 0,
                "total_output_tokens": 0,
                "issuer_search_triggers": 0,
                "lambda_calls": 0,
                "median_citation_coverage": None,
                "_coverage_sum": 0.0,
                "book_rag_attempts": 0,
                "book_rag_with_match": 0,
            },
        )
        if trace.get("cache_hit"):
            _write(data)
            return
        agg["uncached_runs"] = int(agg.get("uncached_runs", 0)) + 1
        agg["total_input_tokens"] = int(agg.get("total_input_tokens", 0)) + int(
            trace.get("input_tokens") or 0
        )
        agg["total_output_tokens"] = int(agg.get("total_output_tokens", 0)) + int(
            trace.get("output_tokens") or 0
        )
        if trace.get("issuer_search_triggered"):
            agg["issuer_search_triggers"] = int(agg.get("issuer_search_triggers", 0)) + 1
        agg["lambda_calls"] = int(agg.get("lambda_calls", 0)) + int(
            trace.get("lambda_calls") or 0
        )
        cov = trace.get("citation_coverage")
        if cov is not None:
            agg["_coverage_sum"] = float(agg.get("_coverage_sum", 0.0)) + float(cov)
            runs = agg["uncached_runs"] or 1
            agg["median_citation_coverage"] = round(
                float(agg["_coverage_sum"]) / runs, 3
            )
        if trace.get("book_rag_attempted"):
            agg["book_rag_attempts"] = int(agg.get("book_rag_attempts", 0)) + 1
            if trace.get("book_rag_matched"):
                agg["book_rag_with_match"] = int(agg.get("book_rag_with_match", 0)) + 1
        _write(data)


def increment_analyze_fulfilled() -> int:
    with _LOCK:
        data = _read()
        count = int(data.get("analyze_requests_fulfilled", 0)) + 1
        data["analyze_requests_fulfilled"] = count
        _write(data)
        return count
