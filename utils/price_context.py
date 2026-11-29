"""Compact price statistics from existing Yahoo history (no extra API calls)."""

from typing import Any, Dict, List, Optional


def summarize_price_context(price_data: Optional[List[Dict[str, Any]]]) -> str:
    if not price_data or len(price_data) < 2:
        return "Price history unavailable."

    closes = [float(p["close"]) for p in price_data if p.get("close") is not None]
    volumes = [float(p.get("volume") or 0) for p in price_data]
    if len(closes) < 2:
        return "Price history unavailable."

    current = closes[-1]
    start = closes[0]

    def period_return(trading_days: int) -> Optional[float]:
        if len(closes) <= trading_days:
            base = closes[0]
        else:
            base = closes[-(trading_days + 1)]
        if base == 0:
            return None
        return round((current - base) / base * 100, 2)

    high_6m = max(closes)
    low_6m = min(closes)
    from_high = round((current - high_6m) / high_6m * 100, 2) if high_6m else 0
    from_low = round((current - low_6m) / low_6m * 100, 2) if low_6m else 0
    total_return = round((current - start) / start * 100, 2) if start else 0

    avg_vol = sum(volumes) / len(volumes) if volumes else 0
    recent_vol = sum(volumes[-5:]) / min(5, len(volumes)) if volumes else 0
    vol_ratio = round(recent_vol / avg_vol, 2) if avg_vol else 1.0

    ret_1m = period_return(21)
    ret_3m = period_return(63)
    lines = [
        f"6-month return: {total_return}%",
        f"1-month return: {ret_1m if ret_1m is not None else 'N/A'}%",
        f"3-month return: {ret_3m if ret_3m is not None else 'N/A'}%",
        f"Vs 6-month high: {from_high}%",
        f"Vs 6-month low: +{from_low}%",
        f"Recent volume vs average: {vol_ratio}x",
    ]
    return "; ".join(lines)