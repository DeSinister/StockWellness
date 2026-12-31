"""Compact grounded facts + stable evidence IDs for the LLM pipeline."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from .evidence_labels import humanize_trend_field
from .finnhub_extras import fetch_finnhub_extras
from .stock_api import StockAPI
from .macro_filters import filter_macro_articles, prepare_macro_display
from .quarterly_facts import fetch_quarterly_facts
from .trend_analysis import compute_trend_block, format_trend_for_prompt

_QUARTERLY_UNAVAILABLE_HINTS = (
    ("yahoo.q.revenue_yoy_pct", "Revenue YoY % (latest quarter)"),
    ("yahoo.q.op_margin_pct", "Operating margin % (latest quarter)"),
    ("yahoo.q.fcf", "Free cash flow (latest quarter)"),
    ("yahoo.q.investment_gains_ttm", "Investment gains TTM"),
)

_FIN_GUIDANCE = ("guidance", "outlook", "forecast", "earnings", "quarter", "eps")
_FIN_BUYBACK = ("buyback", "repurchase", "share repurchase")


def _safe_float(val, *, places: int = 2) -> Optional[float]:
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return round(num, places)


def _pct_change(current, prior) -> Optional[float]:
    c = _safe_float(current)
    p = _safe_float(prior)
    if c is None or p in (None, 0):
        return None
    return round((c - p) / p * 100, 2)


def _latest_reported_fy_gaap_eps(ticker: str) -> Optional[float]:
    """Most recent reported fiscal year diluted EPS (yfinance annual column 0)."""
    try:
        import yfinance as yf

        inc = yf.Ticker(ticker).financials
        if inc is None or inc.empty:
            return None
        for eps_key in ("Diluted EPS", "Basic EPS"):
            if eps_key not in inc.index:
                continue
            row = inc.loc[eps_key]
            cols = list(row.index)
            if not cols:
                return None
            return _safe_float(row[cols[0]])
    except Exception:
        return None
    return None


def _fiscal_year_timing_note(raw_info: Dict[str, Any]) -> Optional[str]:
    """Last completed fiscal year end from Yahoo (UTC date); for LLM catalog only."""
    ts = raw_info.get("lastFiscalYearEnd")
    try:
        ts_int = int(ts)
        if ts_int > 10_000_000_000:
            ts_int //= 1000
        from datetime import datetime, timezone

        when = datetime.fromtimestamp(ts_int, tz=timezone.utc)
        return f"Last reported fiscal year ended {when.strftime('%B %d, %Y')} (Yahoo)."
    except (TypeError, ValueError, OSError):
        return None


def _statement_trends(ticker: str) -> Dict[str, Any]:
    import yfinance as yf

    out: Dict[str, Any] = {
        "revenue_yoy_pct": None,
        "revenue_cagr_3y_pct": None,
        "eps_yoy_pct": None,
        "margin_direction": "unavailable",
    }
    try:
        t = yf.Ticker(ticker)
        inc = t.financials
        if inc is not None and not inc.empty and "Total Revenue" in inc.index:
            rev_row = inc.loc["Total Revenue"]
            cols = list(rev_row.index)[:4]
            vals = [_safe_float(rev_row[c]) for c in cols]
            vals = [v for v in vals if v is not None]
            if len(vals) >= 2:
                out["revenue_yoy_pct"] = _pct_change(vals[0], vals[1])
            if len(vals) >= 3:
                base = vals[-1]
                latest = vals[0]
                years = len(vals) - 1
                if base and base > 0 and years > 0:
                    out["revenue_cagr_3y_pct"] = round(
                        ((latest / base) ** (1 / years) - 1) * 100, 2
                    )
        if inc is not None and not inc.empty:
            for eps_key in ("Diluted EPS", "Basic EPS"):
                if eps_key in inc.index:
                    row = inc.loc[eps_key]
                    cols = list(row.index)[:2]
                    if len(cols) >= 2:
                        out["eps_yoy_pct"] = _pct_change(row[cols[0]], row[cols[1]])
                    break
            if "Operating Income" in inc.index and "Total Revenue" in inc.index:
                oi = inc.loc["Operating Income"]
                rev = inc.loc["Total Revenue"]
                margins = []
                for col in list(oi.index)[:3]:
                    r = _safe_float(rev.get(col))
                    o = _safe_float(oi.get(col))
                    if r and r != 0 and o is not None:
                        margins.append(o / r * 100)
                if len(margins) >= 2:
                    if margins[0] > margins[-1] + 0.5:
                        out["margin_direction"] = "improving"
                    elif margins[0] < margins[-1] - 0.5:
                        out["margin_direction"] = "deteriorating"
                    else:
                        out["margin_direction"] = "stable"
    except Exception:
        pass
    return out


def _headline_hits(company_news: List[Dict], keywords: tuple) -> bool:
    for art in company_news or []:
        blob = f"{art.get('title', '')} {art.get('description', '')}".lower()
        if any(k in blob for k in keywords):
            return True
    return False


def _catalog_entry(eid: str, label: str, value: Any, available: bool = True) -> Dict:
    return {"id": eid, "label": label, "value": value, "available": available}


def _resolve_price(
    company_data: Dict[str, Any], price_data_6m: List[Dict[str, Any]]
) -> Optional[float]:
    raw = company_data.get("current_price")
    price = _safe_float(raw)
    if price is not None:
        return price
    if price_data_6m:
        try:
            return _safe_float(price_data_6m[-1].get("close"))
        except (TypeError, ValueError, IndexError):
            pass
    return None


def _peg_context(
    peg: Any, trailing_pe: Any, eps_yoy: Optional[float]
) -> Optional[str]:
    peg_f = _safe_float(peg)
    pe_f = _safe_float(trailing_pe)
    if peg_f in (None, 0) or pe_f is None:
        return None
    implied = round(pe_f / peg_f, 2)
    stmt = (
        f"PEG {peg_f} with trailing P/E {pe_f} implies ~{implied}% long-term EPS growth "
        f"(Yahoo PEG definition). Statement EPS YoY {eps_yoy}% uses the latest two "
        f"reported fiscal years and can differ from the forward growth embedded in PEG."
    )
    return stmt


def _yahoo_consensus_eps(ticker: str, raw_info: Dict[str, Any]) -> Dict[str, Optional[float]]:
    out: Dict[str, Optional[float]] = {
        "current_year": _safe_float(raw_info.get("epsCurrentYear")),
        "forward_year": _safe_float(raw_info.get("forwardEps")),
        "pe_current_year": _safe_float(raw_info.get("priceEpsCurrentYear")),
    }
    try:
        import yfinance as yf

        est = yf.Ticker(ticker).earnings_estimate
        if est is not None and not getattr(est, "empty", True):
            if out["current_year"] is None and "0y" in est.index:
                out["current_year"] = _safe_float(est.loc["0y", "avg"])
            if out["forward_year"] is None and "+1y" in est.index:
                out["forward_year"] = _safe_float(est.loc["+1y", "avg"])
    except Exception:
        pass
    return out


def _consensus_eps_growth_pct(
    newer: Optional[float], older: Optional[float]
) -> Optional[float]:
    n = _safe_float(newer)
    o = _safe_float(older)
    if n is None or o in (None, 0):
        return None
    return round((n - o) / abs(o) * 100, 2)


def _eps_trailing_consensus_bridge_note(
    trailing_eps: Optional[float],
    eps_current_year: Optional[float],
    forward_eps: Optional[float],
) -> Optional[str]:
    t = _safe_float(trailing_eps)
    if t is None or t <= 0:
        return None
    parts: List[str] = []
    cy = _safe_float(eps_current_year)
    if cy is not None and cy > 0 and t > 1.12 * cy:
        parts.append(
            f"Trailing GAAP EPS {t} is >12% above 0y consensus {cy} — cite this bridge if explaining the gap (investment gains / non-GAAP)."
        )
    fw = _safe_float(forward_eps)
    if fw is not None and fw > 0 and t > 1.12 * fw:
        parts.append(
            f"Trailing GAAP EPS {t} is >12% above +1y consensus {fw}."
        )
    if cy is not None and cy > 0 and fw is not None and fw > 0 and t > 1.12 * min(cy, fw):
        pass  # covered above
    return " ".join(parts) if parts else None


def _forward_pe_context(
    forward_pe: Any,
    forward_eps: Optional[float],
    trailing_eps: Optional[float],
    *,
    eps_current_year: Optional[float] = None,
    pe_current_year: Optional[float] = None,
) -> Optional[str]:
    pe_f = _safe_float(forward_pe)
    if pe_f is None:
        return None
    parts = [
        f"Yahoo forward P/E {pe_f} uses Yahoo +1y consensus EPS",
    ]
    if forward_eps is not None:
        parts.append(f"~{forward_eps}")
    if eps_current_year is not None:
        parts.append(f"Current fiscal-year consensus EPS ~{eps_current_year}")
    if pe_current_year is not None:
        parts.append(f"(price ÷ current-year EPS ≈ {pe_current_year}×).")
    parts.append(
        "Forward EPS is not the same as current-year EPS; state which basis triggers use."
    )
    if trailing_eps is not None:
        parts.append(f"Trailing EPS ~{trailing_eps} (GAAP TTM).")
    return " ".join(parts)


def _earnings_catalog_line(row: Dict[str, Any]) -> str:
    period = row.get("period") or "?"
    actual = row.get("actual")
    estimate = row.get("estimate")
    beat = row.get("beat_miss")
    pct = row.get("surprise_percent")
    label = beat or "vs consensus"
    if label == "inline":
        label = "in-line vs consensus"
    pct_s = f", {pct}% vs est" if pct is not None else ""
    return (
        f"{period}: {label} — actual {actual} vs est {estimate}{pct_s} "
        f"(Finnhub consensus; other aggregators may differ)"
    ).strip()


def build_evidence_pack(
    *,
    company_data: Dict[str, Any],
    price_data_6m: List[Dict[str, Any]],
    price_data_long: Optional[List[Dict[str, Any]]],
    news_bundle: Dict[str, Any],
    stock_api: Optional[StockAPI] = None,
) -> Dict[str, Any]:
    stock_api = stock_api or StockAPI()
    ticker = company_data.get("symbol") or ""
    sector = company_data.get("sector") or "N/A"
    company_name = company_data.get("name") or ticker

    company_news = news_bundle.get("company_news") or []
    global_news = news_bundle.get("global_news") or []
    macro_brief_raw = news_bundle.get("macro_brief") or ""

    long_data = price_data_long or price_data_6m
    bench_3m = bench_1y = None
    try:
        spy_long = stock_api.get_historical_data("SPY", months=60)
        if spy_long:
            from .trend_analysis import _closes, period_return_pct

            spy_closes = _closes(spy_long)
            bench_3m = period_return_pct(spy_closes, 63)
            bench_1y = period_return_pct(spy_closes, 252)
    except Exception:
        pass

    raw_info = {}
    try:
        import yfinance as yf

        raw_info = yf.Ticker(ticker).info or {}
    except Exception:
        raw_info = {}

    trend = compute_trend_block(
        long_data,
        info=raw_info,
        benchmark_3m=bench_3m,
        benchmark_1y=bench_1y,
        sector_label=sector,
    )
    stmt = _statement_trends(ticker)
    eps_prior_fy_gaap = _latest_reported_fy_gaap_eps(ticker)
    fiscal_year_timing_note = _fiscal_year_timing_note(raw_info)
    quarterly = fetch_quarterly_facts(ticker)
    finnhub = fetch_finnhub_extras(ticker)

    peers = finnhub.get("peers") or []
    peer_snapshot = stock_api.get_peer_snapshot(peers[:3])

    guidance_available = bool(
        company_data.get("forward_pe")
        and company_data.get("forward_pe") != "N/A"
    ) or bool(finnhub.get("earnings_surprises"))
    buyback_available = bool(
        raw_info.get("sharesOutstanding")
        and raw_info.get("floatShares")
    ) or _safe_float(raw_info.get("trailingAnnualDividendYield")) is not None

    spot = _resolve_price(company_data, price_data_6m or [])
    target_mean = _safe_float(company_data.get("target_mean_price"))
    upside_pct = None
    if spot and target_mean:
        upside_pct = round((target_mean - spot) / spot * 100, 2)

    peg_raw = raw_info.get("pegRatio")
    peg_ratio = _safe_float(peg_raw)
    trailing_pe_f = _safe_float(company_data.get("pe_ratio"))
    peg_implied_growth_pct = None
    if peg_ratio not in (None, 0) and trailing_pe_f is not None:
        peg_implied_growth_pct = round(trailing_pe_f / peg_ratio, 2)
    peg_ctx = _peg_context(
        peg_raw, company_data.get("pe_ratio"), stmt.get("eps_yoy_pct")
    )
    eps_lane = _yahoo_consensus_eps(ticker, raw_info)
    forward_eps = eps_lane.get("forward_year")
    eps_current_year = eps_lane.get("current_year")
    pe_current_year = eps_lane.get("pe_current_year")
    trailing_eps = _safe_float(raw_info.get("trailingEps"))
    eps_growth_0y = _consensus_eps_growth_pct(eps_current_year, trailing_eps)
    eps_growth_fy_consensus = _consensus_eps_growth_pct(
        eps_current_year, eps_prior_fy_gaap
    )
    eps_growth_1y = _consensus_eps_growth_pct(forward_eps, eps_current_year)
    eps_growth_0y_caution = None
    if (
        eps_growth_0y is not None
        and eps_growth_fy_consensus is not None
        and abs(eps_growth_0y - eps_growth_fy_consensus) >= 6
    ):
        eps_growth_0y_caution = (
            f"Prompt only: trailing-vs-0y growth ({eps_growth_0y}%) differs from "
            f"FY-aligned growth ({eps_growth_fy_consensus}%). Cite yahoo.eps_growth_fy_consensus "
            f"and yahoo.eps_prior_fy_gaap, not yahoo.eps_growth_0y alone."
        )
    eps_bridge = _eps_trailing_consensus_bridge_note(
        trailing_eps, eps_current_year, forward_eps
    )
    forward_pe_ctx = _forward_pe_context(
        company_data.get("forward_pe"),
        forward_eps,
        trailing_eps,
        eps_current_year=eps_current_year,
        pe_current_year=pe_current_year,
    )
    macro_source = news_bundle.get("global_source") or news_bundle.get("global_news_source") or "none"
    filtered_macro = filter_macro_articles(global_news, limit=5) if global_news else []
    display_macro = prepare_macro_display(filtered_macro, sector=sector, limit=3)
    display_macro = [
        a
        for a in display_macro
        if (a.get("source") or "").lower() != "offline_stub"
        and "placeholder (offline)" not in (a.get("title") or "").lower()
    ]
    macro_citable = macro_source not in ("offline_stub", "stub", "none") and bool(display_macro)
    macro_headline_ids = (
        [f"news.macro.{i}" for i in range(len(display_macro[:3]))] if macro_citable else []
    )

    catalog: List[Dict[str, Any]] = [
        _catalog_entry("yahoo.current_price", "Share price (Yahoo / last close)", spot),
        _catalog_entry(
            "yahoo.target_upside_pct",
            "Upside to Street mean target %",
            upside_pct,
        ),
        _catalog_entry("yahoo.revenue_yoy", "Revenue YoY %", stmt.get("revenue_yoy_pct")),
        _catalog_entry(
            "yahoo.revenue_cagr_3y", "Revenue 3y CAGR %", stmt.get("revenue_cagr_3y_pct")
        ),
        _catalog_entry(
            "yahoo.eps_yoy",
            "GAAP diluted EPS YoY % (annual filings)",
            stmt.get("eps_yoy_pct"),
        ),
        _catalog_entry(
            "yahoo.eps_growth_0y",
            "Implied EPS growth % (0y consensus vs trailing GAAP TTM; often misaligned)",
            eps_growth_0y,
        ),
        _catalog_entry(
            "yahoo.eps_growth_fy_consensus",
            "Consensus EPS growth % (current fiscal year vs prior FY GAAP filing)",
            eps_growth_fy_consensus,
        ),
        _catalog_entry(
            "yahoo.eps_prior_fy_gaap",
            "Latest reported fiscal year diluted EPS (GAAP, annual filing)",
            eps_prior_fy_gaap,
        ),
        _catalog_entry(
            "yahoo.fiscal_year_timing",
            "Last completed fiscal year end (Yahoo)",
            fiscal_year_timing_note,
        ),
        _catalog_entry(
            "yahoo.eps_growth_0y_caution",
            "When not to use trailing-vs-consensus EPS growth %",
            eps_growth_0y_caution,
        ),
        _catalog_entry(
            "yahoo.eps_growth_1y",
            "Implied EPS growth % (+1y vs 0y consensus)",
            eps_growth_1y,
        ),
        _catalog_entry(
            "yahoo.eps_bridge",
            "Trailing vs consensus EPS gap note (server)",
            eps_bridge,
        ),
        _catalog_entry(
            "yahoo.eps_current_year",
            "Current fiscal-year consensus EPS (Yahoo 0y)",
            eps_current_year,
        ),
        _catalog_entry(
            "yahoo.pe_current_year",
            "P/E on current-year consensus EPS (Yahoo)",
            pe_current_year,
        ),
        _catalog_entry(
            "yahoo.margin_direction",
            "Operating margin trend (annual FY filings, not latest quarter)",
            stmt.get("margin_direction"),
        ),
        _catalog_entry(
            "yahoo.q.status",
            "Quarterly facts status (ok | partial | unavailable)",
            quarterly.get("status_display"),
        ),
        _catalog_entry(
            "yahoo.q.period_end",
            "Latest reported quarter (yfinance)",
            quarterly.get("period_end"),
        ),
        _catalog_entry(
            "yahoo.q.revenue_yoy_pct",
            "Revenue YoY % (latest quarter vs same quarter prior year)",
            quarterly.get("revenue_yoy_pct"),
        ),
        _catalog_entry(
            "yahoo.q.op_margin_pct",
            "Operating margin % (latest quarter)",
            quarterly.get("op_margin_pct"),
        ),
        _catalog_entry("yahoo.q.fcf", "Free cash flow (latest quarter)", quarterly.get("fcf")),
        _catalog_entry(
            "yahoo.q.fcf_ttm",
            "Free cash flow TTM sum (4 quarters, Yahoo cash flow stmt)",
            quarterly.get("fcf_ttm"),
        ),
        _catalog_entry(
            "yahoo.q.fcf_margin_pct",
            "FCF margin % (latest quarter FCF / revenue)",
            quarterly.get("fcf_margin_pct"),
        ),
        _catalog_entry("yahoo.q.capex", "Capex (latest quarter)", quarterly.get("capex")),
        _catalog_entry(
            "yahoo.q.capex_to_revenue_pct",
            "Capex intensity % (latest quarter capex / revenue)",
            quarterly.get("capex_to_revenue_pct"),
        ),
        _catalog_entry(
            "yahoo.q.investment_gains",
            "Investment gains/losses (latest quarter income stmt)",
            quarterly.get("investment_gains"),
        ),
        _catalog_entry(
            "yahoo.q.investment_gains_ttm",
            "Investment gains/losses TTM sum (4 quarters, pre-tax)",
            quarterly.get("investment_gains_ttm"),
        ),
        _catalog_entry(
            "yahoo.q.net_income_ttm",
            "Net income TTM sum (4 quarters)",
            quarterly.get("net_income_ttm"),
        ),
        _catalog_entry(
            "yahoo.q.pretax_income_ttm",
            "Pre-tax income TTM sum (4 quarters)",
            quarterly.get("pretax_income_ttm"),
        ),
        _catalog_entry(
            "yahoo.q.other_income_ttm",
            "Other / non-operating income TTM sum (4 quarters, pre-tax)",
            quarterly.get("other_income_ttm"),
        ),
        _catalog_entry(
            "yahoo.q.earnings_distortion_pct",
            "|Other income TTM| / |pre-tax income TTM| % (suppress P/E above 5%)",
            quarterly.get("earnings_distortion_pct"),
        ),
        _catalog_entry(
            "yahoo.q.investment_gains_ttm_per_share_est",
            "After-tax TTM investment gains per share (estimate)",
            quarterly.get("investment_gains_ttm_per_share_est"),
        ),
        _catalog_entry(
            "yahoo.q.investment_gains_ttm_note",
            "TTM investment gains basis note (estimate)",
            quarterly.get("investment_gains_ttm_note"),
        ),
        _catalog_entry(
            "yahoo.q.net_income",
            "Net income (latest quarter)",
            quarterly.get("net_income"),
        ),
        _catalog_entry("yahoo.trailing_pe", "Trailing P/E", company_data.get("pe_ratio")),
        _catalog_entry("yahoo.trailing_eps", "Trailing EPS (GAAP TTM)", trailing_eps),
        _catalog_entry(
            "yahoo.forward_pe",
            "Forward P/E on +1y consensus EPS (Yahoo)",
            company_data.get("forward_pe"),
        ),
        _catalog_entry(
            "yahoo.forward_eps",
            "+1y consensus EPS (Yahoo; not current fiscal year)",
            forward_eps,
        ),
        _catalog_entry(
            "yahoo.forward_pe_context", "Forward P/E basis", forward_pe_ctx
        ),
        _catalog_entry("yahoo.price_to_book", "P/B", company_data.get("price_to_book")),
        _catalog_entry(
            "yahoo.dividend_yield", "Dividend yield", company_data.get("dividend_yield")
        ),
        _catalog_entry("yahoo.street_rec", "Street rec", company_data.get("recommendation")),
        _catalog_entry(
            "yahoo.target_mean", "Street target mean", company_data.get("target_mean_price")
        ),
        _catalog_entry("yahoo.beta", "Beta", raw_info.get("beta")),
        _catalog_entry("yahoo.peg", "PEG (Yahoo)", raw_info.get("pegRatio")),
        _catalog_entry("yahoo.peg_context", "PEG vs EPS growth basis", peg_ctx),
        _catalog_entry("yahoo.ps", "P/S", raw_info.get("priceToSalesTrailing12Months")),
        _catalog_entry("yahoo.ev_ebitda", "EV/EBITDA", raw_info.get("enterpriseToEbitda")),
        _catalog_entry("trend.summary", "Price trend narrative", format_trend_for_prompt(trend)),
        _catalog_entry("trend.rsi", "RSI (14)", trend.get("rsi_14")),
        _catalog_entry(
            "trend.ma_cross",
            "50/200-day moving average cross",
            humanize_trend_field("ma_cross", trend.get("ma_cross")),
        ),
        _catalog_entry(
            "trend.alignment",
            "Horizon trend alignment",
            humanize_trend_field("alignment", trend.get("alignment")),
        ),
        _catalog_entry("guidance.street", "Guidance proxy", "available" if guidance_available else "unavailable", guidance_available),
        _catalog_entry("capital.buyback", "Buyback signal", "available" if buyback_available else "unavailable", buyback_available),
        _catalog_entry("macro.feed", "Macro headline feed", macro_source),
    ]
    if not macro_citable or macro_source in (
        "stub",
        "cache",
        "prior_report",
        "none",
        "offline_stub",
        "cached_report",
    ):
        catalog.append(
            _catalog_entry(
                "macro.not_live",
                "Macro refresh status",
                "Macro headlines are cached, offline, or filtered out; do not cite news.macro.* or state live Fed/Treasury odds.",
            )
        )

    news_index: Dict[str, Dict] = {}
    for i, art in enumerate(company_news[:5]):
        eid = f"news.company.{i}"
        desc = (art.get("description") or "")[:220]
        news_index[eid] = {
            "id": eid,
            "title": art.get("title"),
            "description": desc,
            "source": art.get("source"),
            "published_at": art.get("published_at"),
            "url": art.get("url"),
        }
        catalog.append(
            _catalog_entry(
                eid,
                f"Company headline {i + 1} ({art.get('source', 'Finnhub')})",
                f"{art.get('title', '')[:100]} — {desc}".strip(" —"),
            )
        )

    from .sec_companyfacts import consolidated_snapshot_for_ticker
    from .sec_edgar import resolve_cik as resolve_sec_cik

    sec_snap, sec_fetch = consolidated_snapshot_for_ticker(ticker)
    sec_hit = resolve_sec_cik(ticker)
    if sec_hit:
        cik, _sec_title = sec_hit
        catalog.append(_catalog_entry("sec.edgar_cik", "SEC CIK (daily cache)", cik))
    else:
        catalog.append(
            _catalog_entry(
                "sec.edgar_cik",
                "SEC CIK (daily cache)",
                "unresolved",
                available=False,
            )
        )
    catalog.append(
        _catalog_entry(
            "sec.companyfacts_status",
            "SEC companyfacts consolidated extract",
            f"{sec_snap.get('status')}: {sec_fetch}",
            sec_snap.get("status") == "ok",
        )
    )
    if sec_snap.get("status") == "ok":
        catalog.append(
            _catalog_entry(
                "sec.revenue_fy_usd",
                "Revenue latest fiscal year (SEC us-gaap, consolidated)",
                sec_snap.get("latest_fy_revenue"),
            )
        )
        catalog.append(
            _catalog_entry(
                "sec.revenue_fy_basis",
                "SEC FY revenue period label",
                sec_snap.get("latest_fy_revenue_label"),
            )
        )
        catalog.append(
            _catalog_entry(
                "sec.revenue_latest_q_usd",
                "Revenue latest interim quarter (SEC us-gaap)",
                sec_snap.get("latest_q_revenue"),
            )
        )
        catalog.append(
            _catalog_entry(
                "sec.revenue_latest_q_yoy_pct",
                "Revenue YoY % same quarter prior year (SEC)",
                sec_snap.get("latest_q_revenue_yoy_pct"),
            )
        )
        catalog.append(
            _catalog_entry(
                "sec.op_income_latest_q_usd",
                "Operating income latest interim quarter (SEC)",
                sec_snap.get("latest_q_op_income"),
            )
        )
        catalog.append(
            _catalog_entry(
                "sec.eps_diluted_fy",
                "Diluted EPS latest fiscal year (SEC us-gaap)",
                sec_snap.get("latest_fy_eps_diluted"),
            )
        )
        catalog.append(
            _catalog_entry(
                "sec.capex_latest_q_usd",
                "Capex latest interim quarter (SEC cash flow tags)",
                sec_snap.get("latest_q_capex"),
            )
        )
        catalog.append(
            _catalog_entry(
                "sec.ocf_latest_q_usd",
                "Operating cash flow latest interim quarter (SEC)",
                sec_snap.get("latest_q_ocf"),
            )
        )
    catalog.append(
        _catalog_entry(
            "sec.segment_revenue",
            "Business segment / cloud revenue growth",
            "not in companyfacts us-gaap (entity-wide only); not covered unless cited from issuer news",
            available=False,
        )
    )

    macro_for_catalog = display_macro[:3] if macro_citable else []
    for i, art in enumerate(macro_for_catalog):
        eid = f"news.macro.{i}"
        desc = (art.get("description") or "")[:220]
        src = art.get("source") or "Macro"
        news_index[eid] = {
            "id": eid,
            "title": art.get("title"),
            "description": desc,
            "source": src,
            "published_at": art.get("published_at"),
            "url": art.get("url"),
        }
        catalog.append(
            _catalog_entry(
                eid,
                f"Macro headline {i + 1} ({src})",
                f"{art.get('title', '')[:100]} — {desc}".strip(" —"),
            )
        )

    for i, row in enumerate(finnhub.get("earnings_surprises") or []):
        eid = f"finnhub.earnings_surprise.{i}"
        catalog.append(
            _catalog_entry(
                eid,
                "Earnings vs consensus (Finnhub)",
                _earnings_catalog_line(row),
            )
        )

    for i, peer in enumerate(peer_snapshot):
        eid = f"peer.{i}"
        catalog.append(_catalog_entry(eid, f"Peer {peer.get('symbol')}", peer.get("summary")))

    present = sum(1 for c in catalog if c.get("available", True) and c.get("value") not in (None, "", "unavailable", "N/A"))
    expected = len(catalog)

    gaps = {
        "guidance": not guidance_available and not _headline_hits(company_news, _FIN_GUIDANCE),
        "buyback": not buyback_available and not _headline_hits(company_news, _FIN_BUYBACK),
    }

    if spot and trailing_eps and trailing_eps > 0 and trailing_pe_f:
        implied = round(spot / trailing_eps, 2)
        catalog.append(
            _catalog_entry(
                "yahoo.trailing_pe_sanity",
                "Implied trailing P/E from spot / trailing GAAP EPS (check)",
                f"price/eps={implied}; Yahoo trailing P/E={trailing_pe_f}",
            )
        )

    prompt_text = format_evidence_prompt(
        company_data=company_data,
        catalog=catalog,
        trend=trend,
        peers=peer_snapshot,
        finnhub=finnhub,
        macro_brief=macro_brief_raw if macro_citable else "",
    )

    return {
        "ticker": ticker,
        "company_name": company_name,
        "catalog": catalog,
        "news_index": news_index,
        "trend": trend,
        "statement_trends": stmt,
        "finnhub": finnhub,
        "peer_snapshot": peer_snapshot,
        "gaps": gaps,
        "issuer_web_hits": [],
        "book_sources": [],
        "evidence_present": present,
        "evidence_expected": expected,
        "prompt_text": prompt_text,
        "macro_brief_raw": macro_brief_raw,
        "global_news_source": macro_source,
        "macro_display_articles": display_macro,
        "macro_headlines_citable": macro_citable,
        "macro_headline_ids": macro_headline_ids,
        "spot_price": spot,
        "target_upside_pct": upside_pct,
        "peg_ratio": peg_ratio,
        "peg_implied_growth_pct": peg_implied_growth_pct,
        "peg_context": peg_ctx,
        "quarterly_summary": {
            "status": quarterly.get("status_display"),
            "period_end": quarterly.get("period_end"),
            "revenue_yoy_pct": quarterly.get("revenue_yoy_pct"),
            "op_margin_pct": quarterly.get("op_margin_pct"),
            "fcf": quarterly.get("fcf"),
            "fcf_ttm": quarterly.get("fcf_ttm"),
            "fcf_definition": quarterly.get("fcf_definition"),
            "capex": quarterly.get("capex"),
        },
        "sec_consolidated": sec_snap,
    }


def format_evidence_prompt(
    *,
    company_data: Dict[str, Any],
    catalog: List[Dict],
    trend: Dict,
    peers: List[Dict],
    finnhub: Dict,
    macro_brief: str,
) -> str:
    lines = [
        f"EVIDENCE CATALOG for {company_data.get('name')} ({company_data.get('symbol')})",
        "Use only these facts; cite evidence_ids in claims.",
        "Price and upside must use yahoo.current_price / yahoo.target_mean / yahoo.target_upside_pct.",
        "Forward P/E: cite yahoo.forward_pe, yahoo.forward_eps (+1y), yahoo.eps_current_year, yahoo.forward_pe_context.",
        "Statement EPS YoY is GAAP filings; may differ from adjusted EPS in earnings calls.",
        "Earnings beats/misses only from finnhub.earnings_surprise.*.",
        "Margin trend is from annual filings; quarter-level margin pressure must come from news.company.* if mentioned.",
        "Macro claims must cite news.macro.* ids when naming a forecast or headline; align macro_view with those headlines.",
        "Consolidated filing totals (revenue, EPS, capex, OCF) may cite sec.* ids when sec.companyfacts_status is ok.",
        "",
    ]
    by_id = {str(r.get("id")): r for r in catalog if r.get("id")}
    for row in catalog:
        if not row.get("available", True):
            continue
        val = row.get("value")
        if val in (None, "", "N/A"):
            continue
        lines.append(f"- [{row['id']}] {row['label']}: {val}")
    missing_q = []
    for eid, label in _QUARTERLY_UNAVAILABLE_HINTS:
        row = by_id.get(eid)
        if not row or row.get("value") in (None, "", "N/A", "unavailable"):
            missing_q.append(f"- [{eid}] {label}: unavailable (do not invent)")
    if missing_q:
        lines.append("")
        lines.append("QUARTERLY GAPS (explicit):")
        lines.extend(missing_q)
    if peers:
        lines.append("")
        lines.append("PEERS:")
        for p in peers:
            lines.append(f"- [{p.get('evidence_id', p.get('symbol'))}] {p.get('summary')}")
    if finnhub.get("earnings_surprises"):
        lines.append("")
        lines.append("RECENT EARNINGS VS ESTIMATE:")
        for i, row in enumerate(finnhub["earnings_surprises"][:3]):
            lines.append(
                f"- [finnhub.earnings_surprise.{i}] {_earnings_catalog_line(row)}"
            )
    lines.append("")
    lines.append("TREND (historical, not a forecast):")
    lines.append(format_trend_for_prompt(trend))
    if macro_brief:
        lines.append("")
        lines.append(f"MACRO DIGEST (Tavily): {macro_brief[:400]}")
    return "\n".join(lines)[:4800]