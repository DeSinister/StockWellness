"""Finnhub earnings surprises and peer list (same API key as company news)."""

from __future__ import annotations

import logging
import os
from typing import Any, Dict, List

import requests

logger = logging.getLogger(__name__)


def _clean_env(value: str) -> str:
    val = (value or "").strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
        val = val[1:-1].strip()
    return val


def fetch_finnhub_extras(ticker: str) -> Dict[str, Any]:
    key = _clean_env(os.getenv("FINNHUB_API_KEY", ""))
    ticker = (ticker or "").upper().strip()
    out: Dict[str, Any] = {
        "earnings_surprises": [],
        "peers": [],
        "available": False,
    }
    if not key or not ticker:
        return out

    base = "https://finnhub.io/api/v1"
    try:
        er = requests.get(
            f"{base}/stock/earnings",
            params={"symbol": ticker, "token": key},
            timeout=10,
        )
        if er.status_code == 200 and isinstance(er.json(), list):
            rows = []
            for item in er.json()[:4]:
                actual = item.get("actual")
                estimate = item.get("estimate")
                surprise_api = item.get("surprisePercent")
                computed = None
                beat_miss = None
                try:
                    if actual is not None and estimate is not None and float(estimate) != 0:
                        est_f = float(estimate)
                        act_f = float(actual)
                        computed = round((act_f - est_f) / abs(est_f) * 100, 2)
                        if abs(computed) < 1.25:
                            beat_miss = "inline"
                        elif act_f > est_f:
                            beat_miss = "beat"
                        elif act_f < est_f:
                            beat_miss = "miss"
                        else:
                            beat_miss = "inline"
                except (TypeError, ValueError):
                    pass
                surprise_pct = computed if computed is not None else surprise_api
                rows.append(
                    {
                        "period": item.get("period"),
                        "actual": actual,
                        "estimate": estimate,
                        "surprise_percent": surprise_pct,
                        "surprise_percent_api": surprise_api,
                        "beat_miss": beat_miss,
                    }
                )
            out["earnings_surprises"] = rows
    except Exception as exc:
        logger.warning("Finnhub earnings failed for %s: %s", ticker, exc)

    try:
        pr = requests.get(
            f"{base}/stock/peers",
            params={"symbol": ticker, "token": key},
            timeout=10,
        )
        if pr.status_code == 200 and isinstance(pr.json(), list):
            out["peers"] = [p for p in pr.json() if p and p != ticker][:6]
    except Exception as exc:
        logger.warning("Finnhub peers failed for %s: %s", ticker, exc)

    out["available"] = bool(out["earnings_surprises"] or out["peers"])
    return out