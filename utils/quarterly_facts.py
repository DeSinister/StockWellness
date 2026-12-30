"""Latest reported quarter facts for the evidence catalog (FCF, capex, margins, investment gains)."""

from __future__ import annotations

import re
from typing import Any, Dict, Optional

_GAIN_ROW_RE = re.compile(
    r"(gain|loss).*(investment|security|equity|marketable)",
    re.I,
)


def _safe_float(val, *, places: int = 2) -> Optional[float]:
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if num != num:  # NaN
        return None
    return round(num, places)


def _pct_change(current, prior) -> Optional[float]:
    c = _safe_float(current)
    p = _safe_float(prior)
    if c is None or p in (None, 0):
        return None
    return round((c - p) / abs(p) * 100, 2)


def _find_row(inc, patterns: tuple[str, ...]):
    if inc is None or getattr(inc, "empty", True):
        return None
    for idx in inc.index:
        label = str(idx)
        blob = label.lower()
        if any(p.lower() in blob for p in patterns):
            return label
    for idx in inc.index:
        if _GAIN_ROW_RE.search(str(idx)):
            return str(idx)
    return None


def fetch_quarterly_facts(ticker: str) -> Dict[str, Any]:
    """Most recent quarterly column from yfinance statements."""
    out: Dict[str, Any] = {
        "period_end": None,
        "revenue_yoy_pct": None,
        "op_margin_pct": None,
        "fcf": None,
        "capex": None,
        "investment_gains": None,
        "net_income": None,
    }
    try:
        import yfinance as yf

        t = yf.Ticker(ticker)
        qinc = t.quarterly_income_stmt
        qcf = t.quarterly_cashflow
        if qinc is None or qinc.empty:
            return out

        cols = list(qinc.columns)
        if not cols:
            return out
        latest = cols[0]
        prior = cols[1] if len(cols) > 1 else None
        out["period_end"] = str(latest)[:10] if latest is not None else None

        if "Total Revenue" in qinc.index:
            rev = qinc.loc["Total Revenue"]
            r0 = _safe_float(rev.get(latest))
            if prior is not None:
                out["revenue_yoy_pct"] = _pct_change(rev.get(latest), rev.get(prior))
            if "Operating Income" in qinc.index and r0:
                oi = _safe_float(qinc.loc["Operating Income"].get(latest))
                if oi is not None:
                    out["op_margin_pct"] = round(oi / r0 * 100, 2)

        for ni_key in ("Net Income", "Net Income Common Stockholders"):
            if ni_key in qinc.index:
                out["net_income"] = _safe_float(qinc.loc[ni_key].get(latest))
                break

        gain_key = _find_row(
            qinc,
            (
                "Gain On Sale Of Security",
                "Other Income Expense",
                "Gain Loss On Investment Securities",
            ),
        )
        if gain_key:
            out["investment_gains"] = _safe_float(qinc.loc[gain_key].get(latest))

        if qcf is not None and not qcf.empty:
            for fcf_key in ("Free Cash Flow", "Operating Cash Flow"):
                if fcf_key in qcf.index:
                    out["fcf"] = _safe_float(qcf.loc[fcf_key].get(latest))
                    break
            for cap_key in ("Capital Expenditure", "Capital Expenditures"):
                if cap_key in qcf.index:
                    raw = _safe_float(qcf.loc[cap_key].get(latest))
                    if raw is not None:
                        out["capex"] = abs(raw)
                    break
    except Exception:
        pass
    return out