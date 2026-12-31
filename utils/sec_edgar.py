"""SEC EDGAR helpers: daily ticker→CIK cache (single file, replaced on refresh)."""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import requests

logger = logging.getLogger(__name__)

SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
DEFAULT_UA = "StockWellness/1.0 (set STOCKWELLNESS_SEC_USER_AGENT with your email)"

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
# One file only — refreshed in place (no dated copies).
TICKER_CACHE_PATH = _PROJECT_ROOT / "cache" / "sec_company_tickers.json"


def _load_dotenv_paths() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    paths = [
        os.getenv("STOCKWELLNESS_ENV_FILE"),
        str(_PROJECT_ROOT / ".env"),
    ]
    for path in paths:
        if path and Path(path).is_file():
            try:
                load_dotenv(path)
                return
            except OSError:
                continue


_load_dotenv_paths()


def sec_headers() -> Dict[str, str]:
    ua = (os.getenv("STOCKWELLNESS_SEC_USER_AGENT") or DEFAULT_UA).strip()
    return {
        "User-Agent": ua,
        "Accept-Encoding": "gzip, deflate",
        "Accept": "application/json",
    }


def pad_cik(cik: int | str) -> str:
    return str(int(cik)).zfill(10)


def _utc_date() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _build_lookup(raw: Dict[str, Any]) -> Dict[str, Dict[str, str]]:
    """ticker upper → {cik, title}."""
    out: Dict[str, Dict[str, str]] = {}
    for entry in raw.values():
        if not isinstance(entry, dict):
            continue
        ticker = str(entry.get("ticker") or "").upper().strip()
        cik_raw = entry.get("cik_str")
        if not ticker or cik_raw is None:
            continue
        try:
            cik = pad_cik(cik_raw)
        except (TypeError, ValueError):
            continue
        out[ticker] = {
            "cik": cik,
            "title": str(entry.get("title") or "").strip(),
        }
    return out


def _read_cache() -> Optional[Dict[str, Any]]:
    if not TICKER_CACHE_PATH.is_file():
        return None
    try:
        data = json.loads(TICKER_CACHE_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError) as err:
        logger.warning("SEC ticker cache unreadable: %s", err)
        return None


def _write_cache(payload: Dict[str, Any]) -> None:
    TICKER_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = TICKER_CACHE_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    tmp.replace(TICKER_CACHE_PATH)


def refresh_ticker_cache(*, force: bool = False) -> Dict[str, Any]:
    """
    Download SEC company_tickers.json at most once per UTC day.
    Overwrites cache/sec_company_tickers.json (no historical pile-up).
    """
    cached = _read_cache()
    today = _utc_date()
    if (
        not force
        and cached
        and cached.get("cache_date_utc") == today
        and isinstance(cached.get("by_ticker"), dict)
        and cached["by_ticker"]
    ):
        return cached

    logger.info("Refreshing SEC ticker map from %s", SEC_TICKERS_URL)
    resp = requests.get(SEC_TICKERS_URL, headers=sec_headers(), timeout=60)
    resp.raise_for_status()
    raw = resp.json()
    by_ticker = _build_lookup(raw)
    payload = {
        "source_url": SEC_TICKERS_URL,
        "cache_date_utc": today,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "entry_count": len(by_ticker),
        "by_ticker": by_ticker,
    }
    _write_cache(payload)
    return payload


def resolve_cik(ticker: str, *, force_refresh: bool = False) -> Optional[Tuple[str, str]]:
    """
    Return (padded_cik, company_title) for a US exchange ticker, or None.
    """
    symbol = (ticker or "").upper().strip()
    if not symbol:
        return None
    data = refresh_ticker_cache(force=force_refresh)
    row = (data.get("by_ticker") or {}).get(symbol)
    if not row:
        return None
    return row.get("cik"), row.get("title") or ""