import logging
import math
import os
import tempfile
from datetime import datetime, timedelta, timezone

import requests
import yfinance as yf

from .ticker import is_valid_ticker_symbol, normalize_ticker
from .display_format import format_company_data_for_display

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

_YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
_YAHOO_CHART_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; StockWellness/1.0)",
}


def _configure_yfinance_cache() -> None:
    cache_dir = os.getenv("YFINANCE_CACHE_DIR")
    if not cache_dir:
        cache_dir = os.path.join(tempfile.gettempdir(), "stockwellness-yfinance")
    try:
        os.makedirs(cache_dir, exist_ok=True)
        yf.set_tz_cache_location(cache_dir)
    except Exception as err:
        logger.debug("yfinance cache location not set: %s", err)


_configure_yfinance_cache()


def _finite_float(value, *, places: int = 2):
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return round(num, places)


def _finite_volume(value) -> int:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return 0
    if not math.isfinite(num):
        return 0
    return int(num)


def _fetch_history_via_yahoo_chart(ticker: str, start_date: datetime, end_date: datetime):
    """Yahoo chart JSON API — no pandas/numpy (fallback when yfinance history fails)."""
    period1 = int(start_date.timestamp())
    period2 = int(end_date.timestamp())
    url = _YAHOO_CHART_URL.format(symbol=ticker.upper())
    params = {
        "period1": period1,
        "period2": period2,
        "interval": "1d",
        "events": "history",
        "includeAdjustedClose": "true",
    }
    response = requests.get(
        url, params=params, headers=_YAHOO_CHART_HEADERS, timeout=25
    )
    response.raise_for_status()
    payload = response.json()
    results = (payload.get("chart") or {}).get("result") or []
    if not results:
        return None

    quote = results[0]
    timestamps = quote.get("timestamp") or []
    indicators = (quote.get("indicators") or {}).get("quote") or [{}]
    if not timestamps or not indicators:
        return None

    row = indicators[0]
    opens = row.get("open") or []
    highs = row.get("high") or []
    lows = row.get("low") or []
    closes = row.get("close") or []
    volumes = row.get("volume") or []

    price_data = []
    for i, ts in enumerate(timestamps):
        if ts is None:
            continue
        close_raw = closes[i] if i < len(closes) else None
        close = _finite_float(close_raw)
        if close is None:
            continue
        open_ = opens[i] if i < len(opens) and opens[i] is not None else close_raw
        high = highs[i] if i < len(highs) and highs[i] is not None else close_raw
        low = lows[i] if i < len(lows) and lows[i] is not None else close_raw
        volume = volumes[i] if i < len(volumes) and volumes[i] is not None else 0
        day = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
        price_data.append(
            {
                "date": day,
                "open": _finite_float(open_) or close,
                "high": _finite_float(high) or close,
                "low": _finite_float(low) or close,
                "close": close,
                "volume": _finite_volume(volume),
            }
        )

    return price_data or None


def _history_from_yfinance(ticker: str, start_date: datetime, end_date: datetime):
    stock = yf.Ticker(ticker)
    hist_data = stock.history(start=start_date, end=end_date)
    if hist_data.empty:
        return None

    hist_data.reset_index(inplace=True)
    hist_data["Date"] = hist_data["Date"].dt.strftime("%Y-%m-%d")

    price_data = []
    for _, row in hist_data.iterrows():
        close = _finite_float(row["Close"])
        if close is None:
            continue
        price_data.append(
            {
                "date": row["Date"],
                "open": _finite_float(row["Open"]) or close,
                "high": _finite_float(row["High"]) or close,
                "low": _finite_float(row["Low"]) or close,
                "close": close,
                "volume": _finite_volume(row["Volume"]),
            }
        )
    return price_data or None


class StockAPI:
    def __init__(self):
        pass
    
    def get_company_info(self, ticker):
        """Get company information and key metrics"""
        try:
            stock = yf.Ticker(ticker)
            info = stock.info
            
            # Extract key metrics
            company_data = {
                'symbol': ticker.upper(),
                'name': info.get('longName', 'N/A'),
                'sector': info.get('sector', 'N/A'),
                'industry': info.get('industry', 'N/A'),
                'market_cap': info.get('marketCap', 'N/A'),
                'pe_ratio': info.get('trailingPE', 'N/A'),
                'forward_pe': info.get('forwardPE', 'N/A'),
                'price_to_book': info.get('priceToBook', 'N/A'),
                'dividend_yield': info.get('dividendYield', 'N/A'),
                'current_price': info.get('currentPrice', 'N/A'),
                'target_high_price': info.get('targetHighPrice', 'N/A'),
                'target_low_price': info.get('targetLowPrice', 'N/A'),
                'target_mean_price': info.get('targetMeanPrice', 'N/A'),
                'recommendation': info.get('recommendationKey', 'N/A'),
                'summary': info.get('longBusinessSummary', 'N/A')
            }
            
            logger.info(f"Successfully fetched company info for {ticker}")
            return format_company_data_for_display(company_data)
            
        except Exception as e:
            logger.error(f"Error fetching company info for {ticker}: {str(e)}")
            return None
    
    def get_historical_data(self, ticker, months=6):
        """Get historical stock prices for the last specified months"""
        end_date = datetime.now()
        start_date = end_date - timedelta(days=months * 30)

        price_data = None
        try:
            price_data = _history_from_yfinance(ticker, start_date, end_date)
        except Exception as yf_err:
            logger.warning(
                "yfinance history failed for %s (%s); trying Yahoo chart API",
                ticker,
                yf_err,
            )

        if not price_data:
            try:
                price_data = _fetch_history_via_yahoo_chart(ticker, start_date, end_date)
                if price_data:
                    logger.info(
                        "Fetched %s days of history for %s via Yahoo chart API",
                        len(price_data),
                        ticker,
                    )
            except Exception as chart_err:
                logger.error(
                    "Error fetching historical data for %s: %s",
                    ticker,
                    chart_err,
                )
                return None

        if not price_data:
            logger.warning("No historical data found for %s", ticker)
            return None

        logger.info(
            "Successfully fetched %s days of historical data for %s",
            len(price_data),
            ticker,
        )
        return price_data

    def get_peer_snapshot(self, peer_tickers: list) -> list:
        """Light peer multiples for relative valuation (max 3)."""
        snapshots = []
        for sym in (peer_tickers or [])[:3]:
            sym = str(sym).upper().strip()
            if not sym:
                continue
            try:
                info = yf.Ticker(sym).info or {}
                pe = info.get("trailingPE")
                fwd = info.get("forwardPE")
                rev_g = info.get("revenueGrowth")
                if rev_g is not None:
                    try:
                        rev_g = round(float(rev_g) * 100, 2)
                    except (TypeError, ValueError):
                        rev_g = None
                snapshots.append(
                    {
                        "symbol": sym,
                        "trailing_pe": _finite_float(pe),
                        "forward_pe": _finite_float(fwd),
                        "revenue_growth_pct": rev_g,
                        "summary": (
                            f"trailing P/E {pe}, forward P/E {fwd}"
                            if pe or fwd
                            else f"{sym} (limited fundamentals)"
                        ),
                    }
                )
            except Exception as err:
                logger.debug("Peer snapshot skip %s: %s", sym, err)
        return snapshots

    def validate_ticker(self, ticker):
        """Validate if the ticker symbol exists"""
        ticker = normalize_ticker(ticker)
        if not is_valid_ticker_symbol(ticker):
            return False
        try:
            stock = yf.Ticker(ticker)
            info = stock.info
            
            # Check if we got valid data
            if 'symbol' in info or 'longName' in info:
                return True
            return False
            
        except Exception as e:
            logger.error(f"Error validating ticker {ticker}: {str(e)}")
            return False 
