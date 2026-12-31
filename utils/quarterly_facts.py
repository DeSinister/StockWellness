"""Latest reported quarter facts for the evidence catalog (FCF, capex, margins, investment gains)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from .cash_flow_canonical import reconcile_quarterly_fcf

_GAIN_ROW_RE = re.compile(
    r"(gain|loss).*(investment|security|equity|marketable)",
    re.I,
)

_GAIN_LABEL_PRIORITY: Tuple[Tuple[str, ...], ...] = (
    ("gain on sale of security",),
    ("gain loss on investment securities",),
    ("gain on sale of investments",),
)

_DEFAULT_TAX_RATE_EST = 0.21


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


def _sum_columns(row, cols: List, n: int = 4) -> Optional[float]:
    if row is None:
        return None
    total = 0.0
    used = 0
    for col in cols[:n]:
        v = _safe_float(row.get(col) if hasattr(row, "get") else None)
        if v is not None:
            total += v
            used += 1
    return round(total, 2) if used else None


def _estimate_effective_tax_rate(qinc, cols: List) -> Tuple[float, str]:
    """Return (rate 0-1, label) from quarterly pretax vs tax if present."""
    pretax_keys = ("Pretax Income", "Income Before Tax")
    tax_keys = ("Tax Provision", "Income Tax Expense")
    pretax_row = None
    tax_row = None
    for k in pretax_keys:
        if k in qinc.index:
            pretax_row = qinc.loc[k]
            break
    for k in tax_keys:
        if k in qinc.index:
            tax_row = qinc.loc[k]
            break
    if pretax_row is None or tax_row is None:
        return _DEFAULT_TAX_RATE_EST, f"{_DEFAULT_TAX_RATE_EST:.0%} statutory estimate"
    rates: List[float] = []
    for col in cols[:4]:
        p = _safe_float(pretax_row.get(col))
        t = _safe_float(tax_row.get(col))
        if p is not None and t is not None and abs(p) > 1e-6:
            rates.append(abs(t) / abs(p))
    if rates:
        avg = round(sum(rates) / len(rates), 4)
        avg = min(max(avg, 0.0), 0.45)
        return avg, f"{avg:.0%} TTM effective rate (estimate)"
    return _DEFAULT_TAX_RATE_EST, f"{_DEFAULT_TAX_RATE_EST:.0%} statutory estimate"


def _find_investment_gains_row(inc) -> Optional[str]:
    if inc is None or getattr(inc, "empty", True):
        return None
    index_by_lower = {str(idx).lower(): str(idx) for idx in inc.index}
    for patterns in _GAIN_LABEL_PRIORITY:
        for label_lower, label in index_by_lower.items():
            if all(p in label_lower for p in patterns):
                return label
    for idx in inc.index:
        if _GAIN_ROW_RE.search(str(idx)):
            return str(idx)
    return None


def _apply_quarterly_status(out: Dict[str, Any]) -> Dict[str, Any]:
    if out.get("period_end"):
        has_metric = any(
            out.get(k) is not None
            for k in (
                "revenue_yoy_pct",
                "op_margin_pct",
                "fcf",
                "capex",
                "net_income",
            )
        )
        if has_metric and out.get("fcf") is not None and out.get("capex") is not None:
            out["status"] = "ok"
            out["status_reason"] = "yfinance quarterly statements"
        elif has_metric:
            out["status"] = "partial"
            out["status_reason"] = "some quarterly lines missing (check FCF/capex)"
        else:
            out["status"] = "partial"
            out["status_reason"] = "period end only"
    else:
        out["status"] = "unavailable"
        out["status_reason"] = "no quarterly income statement"
    out["status_display"] = f"{out['status']}: {out['status_reason']}"
    if out.get("investment_gains_ttm") is None and out.get("investment_gains") is None:
        out["investment_gains_coverage"] = "missing"
    elif out.get("investment_gains_ttm") is not None:
        out["investment_gains_coverage"] = "ttm"
    else:
        out["investment_gains_coverage"] = "single_quarter_only"
    return out


def fetch_quarterly_facts(ticker: str) -> Dict[str, Any]:
    """Most recent quarterly column from yfinance statements."""
    out: Dict[str, Any] = {
        "period_end": None,
        "revenue": None,
        "revenue_yoy_pct": None,
        "op_margin_pct": None,
        "fcf": None,
        "fcf_ttm": None,
        "fcf_margin_pct": None,
        "capex": None,
        "capex_to_revenue_pct": None,
        "investment_gains": None,
        "net_income": None,
        "investment_gains_ttm": None,
        "net_income_ttm": None,
        "investment_gains_ttm_per_share_est": None,
        "investment_gains_ttm_note": None,
        "investment_gains_coverage": "missing",
        "status": "unavailable",
        "status_reason": None,
        "status_display": None,
    }
    try:
        import yfinance as yf

        t = yf.Ticker(ticker)
        qinc = t.quarterly_income_stmt
        qcf = t.quarterly_cashflow
        raw_info = getattr(t, "fast_info", None) or {}
        shares = _safe_float(raw_info.get("shares") if hasattr(raw_info, "get") else None)
        if shares is None:
            try:
                shares = _safe_float(t.info.get("sharesOutstanding"))
            except Exception:
                shares = None

        if qinc is None or qinc.empty:
            return _apply_quarterly_status(out)

        cols = list(qinc.columns)
        if not cols:
            return _apply_quarterly_status(out)
        latest = cols[0]
        year_ago = cols[4] if len(cols) > 4 else None
        out["period_end"] = str(latest)[:10] if latest is not None else None

        if "Total Revenue" in qinc.index:
            rev = qinc.loc["Total Revenue"]
            r0 = _safe_float(rev.get(latest))
            out["revenue"] = r0
            if year_ago is not None:
                out["revenue_yoy_pct"] = _pct_change(rev.get(latest), rev.get(year_ago))
            if "Operating Income" in qinc.index and r0:
                oi = _safe_float(qinc.loc["Operating Income"].get(latest))
                if oi is not None:
                    out["op_margin_pct"] = round(oi / r0 * 100, 2)

        ni_row = None
        for ni_key in ("Net Income", "Net Income Common Stockholders"):
            if ni_key in qinc.index:
                ni_row = qinc.loc[ni_key]
                out["net_income"] = _safe_float(ni_row.get(latest))
                out["net_income_ttm"] = _sum_columns(ni_row, cols, 4)
                break

        for pretax_key in ("Pretax Income", "Income Before Tax"):
            if pretax_key in qinc.index:
                pretax_row = qinc.loc[pretax_key]
                out["pretax_income"] = _safe_float(pretax_row.get(latest))
                out["pretax_income_ttm"] = _sum_columns(pretax_row, cols, 4)
                break

        other_ttm = None
        for other_key in (
            "Other Income Expense",
            "Total Other Income Expense Net",
            "Non Operating Income Net Other",
            "Other Non Operating Income Expenses",
            "Net Non Operating Interest Income Expense",
        ):
            if other_key in qinc.index:
                other_row = qinc.loc[other_key]
                out["other_income"] = _safe_float(other_row.get(latest))
                other_ttm = _sum_columns(other_row, cols, 4)
                out["other_income_ttm"] = other_ttm
                break

        gain_key = _find_investment_gains_row(qinc)
        if gain_key:
            gains_row = qinc.loc[gain_key]
            out["investment_gains"] = _safe_float(gains_row.get(latest))
            out["investment_gains_ttm"] = _sum_columns(gains_row, cols, 4)
            if other_ttm is None and out.get("investment_gains_ttm") is not None:
                other_ttm = out["investment_gains_ttm"]
                out["other_income_ttm"] = other_ttm

        pretax_ttm = out.get("pretax_income_ttm")
        if pretax_ttm not in (None, 0) and other_ttm is not None:
            out["earnings_distortion_pct"] = round(abs(other_ttm) / abs(pretax_ttm) * 100, 2)

        tax_rate, tax_label = _estimate_effective_tax_rate(qinc, cols)
        ttm_g = out.get("investment_gains_ttm")
        if ttm_g is not None and shares and shares > 0:
            after_tax = ttm_g * (1.0 - tax_rate)
            out["investment_gains_ttm_per_share_est"] = round(after_tax / shares, 4)
            out["investment_gains_ttm_note"] = (
                f"TTM pre-tax investment gains {ttm_g:,.0f}; after-tax est. {after_tax:,.0f} "
                f"({tax_label}); ~{out['investment_gains_ttm_per_share_est']:.2f} per diluted share (estimate)."
            )

        capex_val = None
        fcf_row = None
        if qcf is not None and not qcf.empty:
            for cap_key in ("Capital Expenditure", "Capital Expenditures"):
                if cap_key in qcf.index:
                    raw = _safe_float(qcf.loc[cap_key].get(latest))
                    if raw is not None:
                        capex_val = abs(raw)
                        out["capex"] = capex_val
                    break

            fcf_direct = None
            ocf = None
            if "Free Cash Flow" in qcf.index:
                fcf_row = qcf.loc["Free Cash Flow"]
                fcf_direct = _safe_float(fcf_row.get(latest))
            ocf_row = None
            cap_row = None
            if "Operating Cash Flow" in qcf.index:
                ocf_row = qcf.loc["Operating Cash Flow"]
                ocf = _safe_float(ocf_row.get(latest))
                out["operating_cash_flow"] = ocf
            for cap_key in ("Capital Expenditure", "Capital Expenditures"):
                if cap_key in qcf.index:
                    cap_row = qcf.loc[cap_key]
                    break

            if fcf_direct is not None:
                out["fcf"] = fcf_direct
            elif ocf is not None and capex_val is not None:
                out["fcf"] = round(ocf - capex_val, 2)

            if fcf_row is not None:
                out["fcf_ttm"] = _sum_columns(fcf_row, cols, 4)

            if ocf_row is not None and cap_row is not None:
                ttm_parts: List[float] = []
                for col in cols[:4]:
                    o = _safe_float(ocf_row.get(col))
                    c = _safe_float(cap_row.get(col))
                    if o is not None and c is not None:
                        ttm_parts.append(o - abs(c))
                if ttm_parts:
                    out["fcf_ttm_computed"] = round(sum(ttm_parts), 2)

        rev_latest = out.get("revenue")
        if rev_latest and rev_latest > 0:
            if out.get("fcf") is not None:
                out["fcf_margin_pct"] = round(float(out["fcf"]) / float(rev_latest) * 100, 2)
            if capex_val is not None:
                out["capex_to_revenue_pct"] = round(float(capex_val) / float(rev_latest) * 100, 2)
    except Exception:
        out["status_reason"] = "fetch error"
    out = reconcile_quarterly_fcf(out)
    return _apply_quarterly_status(out)