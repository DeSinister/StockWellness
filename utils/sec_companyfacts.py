"""SEC EDGAR companyfacts: consolidated US-GAAP lines for the evidence catalog."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

from .sec_edgar import pad_cik, resolve_cik, sec_headers

logger = logging.getLogger(__name__)

COMPANYFACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
FACTS_CACHE_DIR = _PROJECT_ROOT / "cache" / "sec_companyfacts"

_REVENUE_TAGS = (
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "Revenues",
    "SalesRevenueNet",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
)
_OP_INCOME_TAGS = ("OperatingIncomeLoss",)
_NET_INCOME_TAGS = ("NetIncomeLoss", "ProfitLoss",)
_EPS_DILUTED_TAGS = ("EarningsPerShareDiluted",)
_CAPEX_TAGS = (
    "PaymentsToAcquirePropertyPlantAndEquipment",
    "PaymentsForCapitalImprovements",
    "CapitalExpenditures",
)
_OCF_TAGS = (
    "NetCashProvidedByUsedInOperatingActivities",
    "CashProvidedByUsedInOperatingActivities",
)

_FRAME_Q_RE = re.compile(r"^CY(?P<year>\d{4})Q(?P<q>[1-4])$", re.I)
_QUARTER_FPS = frozenset({"Q1", "Q2", "Q3", "Q4", "Q4I"})


def _utc_date() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _facts_cache_path(cik: str) -> Path:
    return FACTS_CACHE_DIR / f"CIK{pad_cik(cik)}.json"


def _read_facts_cache(cik: str) -> Optional[Dict[str, Any]]:
    path = _facts_cache_path(cik)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _write_facts_cache(cik: str, payload: Dict[str, Any]) -> None:
    FACTS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = _facts_cache_path(cik)
    wrapper = {
        "cache_date_utc": _utc_date(),
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "cik": pad_cik(cik),
        "payload": payload,
    }
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(wrapper), encoding="utf-8")
    tmp.replace(path)


def fetch_companyfacts_raw(
    cik: str, *, timeout: int = 45
) -> Tuple[Optional[Dict[str, Any]], str]:
    url = COMPANYFACTS_URL.format(cik=pad_cik(cik))
    try:
        resp = requests.get(url, headers=sec_headers(), timeout=timeout)
        if resp.status_code != 200:
            logger.warning(
                "SEC companyfacts GET CIK%s HTTP %s", pad_cik(cik), resp.status_code
            )
            return None, f"companyfacts HTTP {resp.status_code}"
        logger.info("SEC companyfacts GET CIK%s HTTP 200", pad_cik(cik))
        return resp.json(), "ok"
    except requests.RequestException as err:
        logger.warning("SEC companyfacts fetch failed: %s", err)
        return None, f"fetch error: {err}"


def load_companyfacts(
    ticker: str, *, force_refresh: bool = False, timeout: int = 45
) -> Tuple[Optional[Dict[str, Any]], str]:
    """Daily per-CIK cache under cache/sec_companyfacts/."""
    hit = resolve_cik(ticker)
    if not hit:
        return None, "CIK not resolved"
    cik, _title = hit
    today = _utc_date()
    cached = _read_facts_cache(cik)
    if (
        not force_refresh
        and cached
        and cached.get("cache_date_utc") == today
        and isinstance(cached.get("payload"), dict)
    ):
        logger.info(
            "SEC companyfacts %s CIK=%s source=cache_hit date=%s",
            ticker.upper(),
            pad_cik(cik),
            today,
        )
        return cached["payload"], "cache_hit"
    logger.info(
        "SEC companyfacts %s CIK=%s source=network fetch",
        ticker.upper(),
        pad_cik(cik),
    )
    payload, status = fetch_companyfacts_raw(cik, timeout=timeout)
    if payload:
        _write_facts_cache(cik, payload)
        return payload, status
    return None, status


def fetch_companyfacts(
    ticker: str, *, timeout: int = 45
) -> Tuple[Optional[Dict[str, Any]], str]:
    """Backward-compatible: load with cache."""
    return load_companyfacts(ticker, timeout=timeout)


def _tag_entries(
    companyfacts: Dict[str, Any],
    tag_names: Tuple[str, ...],
    *,
    unit_keys: Tuple[str, ...] = ("USD",),
) -> Tuple[Optional[str], List[Dict[str, Any]]]:
    usgaap = (companyfacts.get("facts") or {}).get("us-gaap") or {}
    for name in tag_names:
        meta = usgaap.get(name)
        if not meta:
            continue
        units = (meta.get("units") or {})
        for uk in unit_keys:
            rows = units.get(uk)
            if rows:
                return name, list(rows)
    return None, []


def _parse_end(entry: Dict[str, Any]) -> str:
    return str(entry.get("end") or "")


def _sort_entries(entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(entries, key=lambda e: _parse_end(e))


def _latest_fy(entries: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    fy_rows = [e for e in entries if str(e.get("fp") or "").upper() == "FY"]
    if not fy_rows:
        return None
    return _sort_entries(fy_rows)[-1]


def _duration_days(entry: Dict[str, Any]) -> Optional[int]:
    start = str(entry.get("start") or "")[:10]
    end = str(entry.get("end") or "")[:10]
    if not start or not end:
        return None
    try:
        d0 = datetime.strptime(start, "%Y-%m-%d")
        d1 = datetime.strptime(end, "%Y-%m-%d")
    except ValueError:
        return None
    return (d1 - d0).days


def _interim_quarter_rows(entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        e
        for e in entries
        if str(e.get("fp") or "").upper() in _QUARTER_FPS
    ]


def _collapse_duplicate_quarters(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    companyfacts often ships both quarterly revenue and fiscal-YTD for the same fp/end.
    Prefer XBRL frame CY####Q# (single quarter), else the shortest duration per (fy, fp, end).
    """
    framed = [
        e for e in rows if _FRAME_Q_RE.match(str(e.get("frame") or ""))
    ]
    if framed:
        return framed
    best: Dict[Tuple[Any, Any, Any], Tuple[int, Dict[str, Any]]] = {}
    for e in rows:
        key = (e.get("fy"), str(e.get("fp") or "").upper(), e.get("end"))
        dur = _duration_days(e)
        days = dur if dur is not None else 10_000
        if key not in best or days < best[key][0]:
            best[key] = (days, e)
    return [pair[1] for pair in best.values()]


def _latest_quarter(entries: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    q_rows = _collapse_duplicate_quarters(_interim_quarter_rows(entries))
    if not q_rows:
        return None
    return _sort_entries(q_rows)[-1]


def _prior_year_same_fp(
    entries: List[Dict[str, Any]], current: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    q_pool = _collapse_duplicate_quarters(_interim_quarter_rows(entries))
    frame = str(current.get("frame") or "")
    m = _FRAME_Q_RE.match(frame)
    if m:
        target = f"CY{int(m.group('year')) - 1}Q{m.group('q')}"
        for e in q_pool:
            if str(e.get("frame") or "") == target:
                return e
    try:
        fy = int(current.get("fy"))
        fp = str(current.get("fp") or "").upper()
    except (TypeError, ValueError):
        return None
    cur_dur = _duration_days(current)
    candidates: List[Dict[str, Any]] = []
    for e in q_pool:
        try:
            if int(e.get("fy")) == fy - 1 and str(e.get("fp") or "").upper() == fp:
                candidates.append(e)
        except (TypeError, ValueError):
            continue
    if not candidates:
        return None
    if cur_dur is not None:
        scored = []
        for e in candidates:
            d = _duration_days(e)
            if d is None:
                continue
            scored.append((abs(d - cur_dur), e))
        if scored:
            scored.sort(key=lambda x: x[0])
            return scored[0][1]
    return _sort_entries(candidates)[-1]


def _pct_change(cur: Optional[float], prior: Optional[float]) -> Optional[float]:
    if cur is None or prior in (None, 0):
        return None
    return round((cur - prior) / abs(prior) * 100, 2)


def _val(entry: Optional[Dict[str, Any]]) -> Optional[float]:
    if not entry:
        return None
    try:
        return float(entry.get("val"))
    except (TypeError, ValueError):
        return None


def _row_label(entry: Optional[Dict[str, Any]]) -> str:
    if not entry:
        return ""
    fp = entry.get("fp") or "?"
    fy = entry.get("fy") or "?"
    end = _parse_end(entry)[:10]
    form = entry.get("form") or "?"
    return f"FY{fy} {fp} end {end} ({form})"


def extract_consolidated_snapshot(companyfacts: Dict[str, Any]) -> Dict[str, Any]:
    """
    Latest consolidated FY + latest interim quarter (US-GAAP companyfacts).
    Segment / Azure lines are not in standard us-gaap tags.
    """
    out: Dict[str, Any] = {
        "status": "unavailable",
        "revenue_tag": None,
        "latest_fy_revenue": None,
        "latest_fy_revenue_label": None,
        "latest_fy_op_income": None,
        "latest_fy_net_income": None,
        "latest_fy_eps_diluted": None,
        "latest_fy_eps_tag": None,
        "latest_q_revenue": None,
        "latest_q_revenue_label": None,
        "latest_q_revenue_yoy_pct": None,
        "latest_q_op_income": None,
        "latest_q_capex": None,
        "latest_q_ocf": None,
        "capex_tag": None,
        "ocf_tag": None,
    }
    rev_tag, rev_entries = _tag_entries(companyfacts, _REVENUE_TAGS)
    if not rev_entries:
        out["status_reason"] = "no revenue tag in us-gaap"
        return out

    out["revenue_tag"] = rev_tag
    fy_rev = _latest_fy(rev_entries)
    out["latest_fy_revenue"] = _val(fy_rev)
    out["latest_fy_revenue_label"] = _row_label(fy_rev)

    _, op_entries = _tag_entries(companyfacts, _OP_INCOME_TAGS)
    if op_entries:
        out["latest_fy_op_income"] = _val(_latest_fy(op_entries))

    _, ni_entries = _tag_entries(companyfacts, _NET_INCOME_TAGS)
    if ni_entries:
        out["latest_fy_net_income"] = _val(_latest_fy(ni_entries))

    eps_tag, eps_entries = _tag_entries(
        companyfacts, _EPS_DILUTED_TAGS, unit_keys=("USD/shares", "USD", "pure")
    )
    if eps_entries:
        out["latest_fy_eps_tag"] = eps_tag
        out["latest_fy_eps_diluted"] = _val(_latest_fy(eps_entries))

    q_rev = _latest_quarter(rev_entries)
    out["latest_q_revenue"] = _val(q_rev)
    out["latest_q_revenue_label"] = _row_label(q_rev)
    if q_rev:
        prior_q = _prior_year_same_fp(rev_entries, q_rev)
        out["latest_q_revenue_yoy_pct"] = _pct_change(_val(q_rev), _val(prior_q))

    if op_entries:
        out["latest_q_op_income"] = _val(_latest_quarter(op_entries))

    capex_tag, capex_entries = _tag_entries(companyfacts, _CAPEX_TAGS)
    if capex_entries:
        out["capex_tag"] = capex_tag
        out["latest_q_capex"] = _val(_latest_quarter(capex_entries))

    ocf_tag, ocf_entries = _tag_entries(companyfacts, _OCF_TAGS)
    if ocf_entries:
        out["ocf_tag"] = ocf_tag
        out["latest_q_ocf"] = _val(_latest_quarter(ocf_entries))

    if out["latest_fy_revenue"] is not None or out["latest_q_revenue"] is not None:
        out["status"] = "ok"
    return out


def consolidated_snapshot_for_ticker(ticker: str) -> Tuple[Dict[str, Any], str]:
    """Fetch (cached) companyfacts and extract consolidated lines."""
    payload, fetch_status = load_companyfacts(ticker)
    if not payload:
        logger.warning(
            "SEC companyfacts %s fetch=%s (no payload)",
            ticker.upper(),
            fetch_status,
        )
        return (
            {"status": "unavailable", "fetch_status": fetch_status},
            fetch_status,
        )
    snap = extract_consolidated_snapshot(payload)
    snap["fetch_status"] = fetch_status
    cik_hit = resolve_cik(ticker)
    if cik_hit:
        snap["cik"] = cik_hit[0]
    logger.info(
        "SEC companyfacts %s fetch=%s extract=%s cik=%s "
        "fy_rev=%s q_rev=%s q_yoy_pct=%s fy_eps=%s tag=%s",
        ticker.upper(),
        fetch_status,
        snap.get("status"),
        snap.get("cik"),
        snap.get("latest_fy_revenue"),
        snap.get("latest_q_revenue"),
        snap.get("latest_q_revenue_yoy_pct"),
        snap.get("latest_fy_eps_diluted"),
        snap.get("revenue_tag"),
    )
    if snap.get("status") != "ok":
        logger.info(
            "SEC companyfacts %s extract_reason=%s",
            ticker.upper(),
            snap.get("status_reason") or fetch_status,
        )
    return snap, fetch_status