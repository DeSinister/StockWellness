"""Compact trend/technical facts from daily OHLC (no raw bars in LLM prompts)."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

SECTOR_ETF: Dict[str, str] = {
    "Technology": "XLK",
    "Financial Services": "XLF",
    "Energy": "XLE",
    "Healthcare": "XLV",
    "Consumer Cyclical": "XLY",
    "Consumer Defensive": "XLP",
    "Industrials": "XLI",
    "Basic Materials": "XLB",
    "Utilities": "XLU",
    "Real Estate": "XLRE",
    "Communication Services": "XLC",
}


def _closes(price_data: Optional[List[Dict[str, Any]]]) -> List[float]:
    if not price_data:
        return []
    out: List[float] = []
    for row in price_data:
        try:
            c = float(row.get("close"))
        except (TypeError, ValueError):
            continue
        if math.isfinite(c):
            out.append(c)
    return out


def _volumes(price_data: Optional[List[Dict[str, Any]]]) -> List[float]:
    if not price_data:
        return []
    return [float(row.get("volume") or 0) for row in price_data]


def period_return_pct(closes: List[float], trading_days: int) -> Optional[float]:
    if len(closes) < 2:
        return None
    current = closes[-1]
    if len(closes) <= trading_days:
        base = closes[0]
    else:
        base = closes[-(trading_days + 1)]
    if base == 0:
        return None
    return round((current - base) / base * 100, 2)


def simple_moving_average(closes: List[float], window: int) -> Optional[float]:
    if len(closes) < window or window < 1:
        return None
    chunk = closes[-window:]
    return sum(chunk) / len(chunk)


def rsi_14(closes: List[float], period: int = 14) -> Optional[float]:
    if len(closes) < period + 1:
        return None
    gains = []
    losses = []
    for i in range(-period, 0):
        delta = closes[i] - closes[i - 1]
        if delta >= 0:
            gains.append(delta)
            losses.append(0.0)
        else:
            gains.append(0.0)
            losses.append(-delta)
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return round(100 - (100 / (1 + rs)), 2)


def _regime(ret_pct: Optional[float], threshold: float = 2.0) -> str:
    if ret_pct is None:
        return "unavailable"
    if ret_pct > threshold:
        return "up"
    if ret_pct < -threshold:
        return "down"
    return "sideways"


def _pct_vs_level(price: float, level: Optional[float]) -> Tuple[str, Optional[float]]:
    if level is None or level == 0:
        return "unavailable", None
    gap = round((price - level) / level * 100, 2)
    rel = "above" if price > level else "below" if price < level else "at"
    return rel, gap


def max_drawdown_pct(closes: List[float], lookback: int = 252) -> Optional[float]:
    if len(closes) < 2:
        return None
    series = closes[-lookback:] if len(closes) > lookback else closes
    peak = series[0]
    worst = 0.0
    for c in series:
        peak = max(peak, c)
        if peak > 0:
            dd = (c - peak) / peak * 100
            worst = min(worst, dd)
    return round(worst, 2)


def compute_trend_block(
    price_data: Optional[List[Dict[str, Any]]],
    *,
    info: Optional[Dict[str, Any]] = None,
    benchmark_3m: Optional[float] = None,
    benchmark_1y: Optional[float] = None,
    sector_label: str = "",
) -> Dict[str, Any]:
    closes = _closes(price_data)
    volumes = _volumes(price_data)
    if len(closes) < 22:
        return {"available": False, "summary": "Price history insufficient for trend analysis."}

    current = closes[-1]
    ret_1m = period_return_pct(closes, 21)
    ret_3m = period_return_pct(closes, 63)
    ret_1y = period_return_pct(closes, 252) if len(closes) > 253 else period_return_pct(closes, len(closes) - 2)
    ret_5y = None
    if len(closes) >= 252:
        years = min(5, len(closes) / 252)
        if years >= 1 and closes[0] > 0:
            ret_5y = round((current / closes[0]) ** (1 / years) - 1, 4) * 100 if years else None

    ma20 = simple_moving_average(closes, 20)
    ma50 = info.get("fiftyDayAverage") if info else None
    ma200 = info.get("twoHundredDayAverage") if info else None
    try:
        ma50 = float(ma50) if ma50 is not None else simple_moving_average(closes, 50)
    except (TypeError, ValueError):
        ma50 = simple_moving_average(closes, 50)
    try:
        ma200 = float(ma200) if ma200 is not None else simple_moving_average(closes, 200)
    except (TypeError, ValueError):
        ma200 = simple_moving_average(closes, 200)

    short_regime = _regime(ret_1m, threshold=3.0)
    mid_regime = _regime(ret_3m, threshold=4.0)
    long_regime = _regime(ret_1y, threshold=5.0)

    vs50, gap50 = _pct_vs_level(current, ma50)
    vs200, gap200 = _pct_vs_level(current, ma200)
    vs20, gap20 = _pct_vs_level(current, ma20)

    cross = "neither"
    if ma50 and ma200:
        if ma50 > ma200:
            cross = "golden_cross"
        elif ma50 < ma200:
            cross = "death_cross"

    alignment = "mixed"
    regimes = {short_regime, mid_regime, long_regime} - {"unavailable"}
    if len(regimes) == 1:
        alignment = f"aligned_{regimes.pop()}"
    elif short_regime != long_regime and short_regime != "unavailable" and long_regime != "unavailable":
        alignment = "short_vs_long_divergence"

    rsi = rsi_14(closes)
    rsi_label = "neutral"
    if rsi is not None:
        if rsi >= 70:
            rsi_label = "overbought"
        elif rsi <= 30:
            rsi_label = "oversold"

    hi_52 = info.get("fiftyTwoWeekHigh") if info else None
    lo_52 = info.get("fiftyTwoWeekLow") if info else None
    try:
        hi_52 = float(hi_52) if hi_52 is not None else max(closes[-252:]) if len(closes) >= 252 else max(closes)
    except (TypeError, ValueError):
        hi_52 = max(closes)
    try:
        lo_52 = float(lo_52) if lo_52 is not None else min(closes[-252:]) if len(closes) >= 252 else min(closes)
    except (TypeError, ValueError):
        lo_52 = min(closes)

    from_high = round((current - hi_52) / hi_52 * 100, 2) if hi_52 else None
    from_low = round((current - lo_52) / lo_52 * 100, 2) if lo_52 else None

    avg_vol = sum(volumes) / len(volumes) if volumes else 0
    recent_vol = sum(volumes[-21:]) / min(21, len(volumes)) if volumes else 0
    vol_ratio = round(recent_vol / avg_vol, 2) if avg_vol else 1.0
    price_up = (ret_1m or 0) > 0
    vol_up = vol_ratio > 1.05
    vol_confirm = "confirming" if (price_up and vol_up) or (not price_up and vol_ratio < 0.95) else "diverging"

    rel_3m = None
    rel_1y = None
    if ret_3m is not None and benchmark_3m is not None:
        rel_3m = round(ret_3m - benchmark_3m, 2)
    if ret_1y is not None and benchmark_1y is not None:
        rel_1y = round(ret_1y - benchmark_1y, 2)

    total_1y_return = ret_1y
    cagr_5y = ret_5y
    drawdown_1y = max_drawdown_pct(closes, 252)

    summary_parts = [
        f"short({short_regime}): 1m {ret_1m}% vs MA20 {vs20} {gap20}%",
        f"mid({mid_regime}): 3m {ret_3m}% vs MA50 {vs50} {gap50}%",
        f"long({long_regime}): 1y {total_1y_return}% vs MA200 {vs200} {gap200}%",
        f"MA50/MA200: {cross}",
        f"RSI14 {rsi} ({rsi_label})",
        f"volume {vol_confirm} ({vol_ratio}x avg)",
        f"vs 52w high {from_high}% / low +{from_low}%",
    ]
    if rel_3m is not None:
        summary_parts.append(f"vs SPY 3m excess {rel_3m}%")
    if rel_1y is not None:
        summary_parts.append(f"vs SPY 1y excess {rel_1y}%")

    sector_etf = SECTOR_ETF.get(sector_label, "")

    return {
        "available": True,
        "last_close": current,
        # Aliases used by valuation prose and UI grids (ret_* is canonical from compute).
        "return_1m_pct": ret_1m,
        "return_3m_pct": ret_3m,
        "return_1y_pct": total_1y_return,
        "vs_spy_3m_pct": rel_3m,
        "vs_spy_1y_pct": rel_1y,
        "summary": "; ".join(summary_parts),
        "short_regime": short_regime,
        "mid_regime": mid_regime,
        "long_regime": long_regime,
        "alignment": alignment,
        "ret_1m_pct": ret_1m,
        "ret_3m_pct": ret_3m,
        "ret_1y_pct": total_1y_return,
        "cagr_5y_pct": cagr_5y,
        "rsi_14": rsi,
        "rsi_label": rsi_label,
        "ma_cross": cross,
        "volume_vs_avg": vol_ratio,
        "volume_confirmation": vol_confirm,
        "from_52w_high_pct": from_high,
        "from_52w_low_pct": from_low,
        "max_drawdown_1y_pct": drawdown_1y,
        "relative_vs_spy_3m": rel_3m,
        "relative_vs_spy_1y": rel_1y,
        "sector_etf": sector_etf,
    }


def format_trend_for_prompt(block: Dict[str, Any]) -> str:
    if not block.get("available"):
        return block.get("summary") or "Trend unavailable."
    return block.get("summary") or "Trend unavailable."