"""Human labels for evidence IDs (UI chips and trend tokens)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

_EVIDENCE_CHIP: Dict[str, str] = {
    "yahoo.revenue_yoy": "Yahoo · revenue YoY",
    "yahoo.revenue_cagr_3y": "Yahoo · 3y revenue CAGR",
    "yahoo.eps_yoy": "Yahoo · EPS YoY (statements)",
    "yahoo.margin_direction": "Yahoo · operating margin trend",
    "yahoo.trailing_pe": "Yahoo · trailing P/E",
    "yahoo.forward_pe": "Yahoo · forward P/E (+1y EPS)",
    "yahoo.forward_eps": "Yahoo · +1y consensus EPS",
    "yahoo.eps_current_year": "Yahoo · current-year EPS",
    "yahoo.eps_prior_fy_gaap": "Yahoo · prior FY GAAP EPS",
    "yahoo.eps_growth_fy_consensus": "Yahoo · FY EPS growth (consensus)",
    "yahoo.eps_growth_1y": "Yahoo · +1y EPS growth",
    "yahoo.q.revenue_yoy_pct": "Yahoo · quarter revenue YoY",
    "yahoo.q.op_margin_pct": "Yahoo · quarter op margin",
    "yahoo.q.fcf": "Yahoo · quarter free cash flow",
    "yahoo.q.capex": "Yahoo · quarter capex",
    "yahoo.q.fcf_ttm": "Yahoo · trailing four-quarter FCF",
    "yahoo.q.other_income_ttm": "Yahoo · other income (TTM)",
    "yahoo.q.investment_gains_ttm": "Yahoo · investment gains (TTM)",
    "yahoo.q.investment_gains": "Yahoo · investment gains (quarter)",
    "yahoo.eps_growth_0y": "Yahoo · EPS growth (trailing basis)",
    "yahoo.eps_bridge": "Yahoo · EPS trailing vs consensus",
    "yahoo.pe_current_year": "Yahoo · P/E (current-year EPS)",
    "yahoo.forward_pe_context": "Forward P/E basis",
    "yahoo.price_to_book": "Yahoo · price/book",
    "yahoo.dividend_yield": "Yahoo · dividend yield",
    "yahoo.street_rec": "Yahoo · Street consensus",
    "yahoo.target_mean": "Yahoo · Street target",
    "yahoo.current_price": "Yahoo · share price",
    "yahoo.target_upside_pct": "Yahoo · upside to Street target",
    "yahoo.beta": "Yahoo · beta",
    "yahoo.peg": "Yahoo · PEG ratio",
    "yahoo.peg_context": "Yahoo · PEG vs EPS growth basis",
    "yahoo.ps": "Yahoo · price/sales",
    "yahoo.ev_ebitda": "Yahoo · EV/EBITDA",
    "trend.summary": "Computed · price trend",
    "trend.rsi": "Computed · RSI (14)",
    "trend.ma_cross": "Computed · 50/200 MA cross",
    "trend.alignment": "Computed · trend alignment",
    "guidance.street": "Guidance proxy",
    "capital.buyback": "Buyback / capital return",
    "sec.revenue_fy_usd": "SEC filing · FY revenue",
    "sec.revenue_latest_q_usd": "SEC filing · quarter revenue",
    "sec.revenue_latest_q_yoy_pct": "SEC filing · quarter revenue YoY",
    "sec.eps_diluted_fy": "SEC filing · diluted EPS (FY)",
    "sec.capex_latest_q_usd": "SEC filing · quarter capex",
    "sec.ocf_latest_q_usd": "SEC filing · quarter operating cash flow",
}

_TREND_CROSS = {
    "golden_cross": "50-day above 200-day (golden cross)",
    "death_cross": "50-day below 200-day (death cross)",
    "neither": "No clear 50/200 cross",
}

_TREND_ALIGNMENT = {
    "aligned_up": "Short, mid, and long returns aligned up",
    "aligned_down": "Short, mid, and long returns aligned down",
    "aligned_sideways": "Returns range-bound across horizons",
    "short_vs_long_divergence": "Short-term trend diverges from long-term",
    "mixed": "Mixed horizon signals",
}


def evidence_chip_label(eid: str) -> str:
    eid = str(eid or "").strip()
    if eid in _EVIDENCE_CHIP:
        return _EVIDENCE_CHIP[eid]
    if eid.startswith("news.company."):
        return f"Finnhub headline {eid.split('.')[-1]}"
    if eid.startswith("news.macro."):
        return f"Macro headline {eid.split('.')[-1]}"
    if eid.startswith("finnhub.earnings_surprise."):
        return "Finnhub · earnings surprise"
    if eid.startswith("peer."):
        return "Peer comp"
    if eid.startswith("book."):
        return "Investing book excerpt"
    if eid.startswith("web."):
        return "Issuer web search"
    if eid.startswith("yahoo."):
        return "Yahoo · filing or quote"
    if eid.startswith("sec."):
        return "SEC filing"
    return "Cited source"


def humanize_trend_field(key: str, value: Any) -> str:
    if value is None or value == "":
        return "N/A"
    if key == "ma_cross":
        return _TREND_CROSS.get(str(value), str(value).replace("_", " "))
    if key == "alignment":
        return _TREND_ALIGNMENT.get(str(value), str(value).replace("_", " "))
    return str(value)


def chip_labels_for_ids(ids: List[str]) -> List[str]:
    return [evidence_chip_label(i) for i in ids if i]