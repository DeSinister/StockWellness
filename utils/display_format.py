"""Format Yahoo numeric fields for API responses and UI."""

import re
from typing import Any


def strip_em_dashes(text: str) -> str:
    """Replace em dashes with commas for reader-facing prose."""
    if not text or not isinstance(text, str):
        return text
    out = text.replace(" \u2014 ", ", ").replace("\u2014", ", ")
    out = re.sub(r",\s*,", ",", out)
    out = re.sub(r"\s+,", ",", out)
    return out


def sanitize_analysis_copy(value: Any) -> Any:
    """Walk analysis JSON and remove em dashes from strings."""
    if isinstance(value, str):
        return strip_em_dashes(value)
    if isinstance(value, list):
        return [sanitize_analysis_copy(item) for item in value]
    if isinstance(value, dict):
        return {key: sanitize_analysis_copy(item) for key, item in value.items()}
    return value


def format_dividend_yield(value) -> str:
    if value is None or value == "N/A" or value == "":
        return "No dividend"
    try:
        num = float(value)
    except (TypeError, ValueError):
        if str(value).strip().lower() in ("none", "0", "0.0"):
            return "No dividend"
        return str(value)
    if num <= 0:
        return "No dividend"
    # Yahoo often returns decimal (0.0085) not percent
    pct = num * 100 if num < 0.2 else num
    return f"{pct:.2f}%"


def format_ratio(value, decimals: int = 2) -> str:
    if value is None or value == "N/A":
        return "N/A"
    try:
        return f"{float(value):.{decimals}f}"
    except (TypeError, ValueError):
        return str(value)


def format_price(value) -> str:
    if value is None or value == "N/A":
        return "N/A"
    try:
        return f"{float(value):.2f}"
    except (TypeError, ValueError):
        return str(value)


def format_company_data_for_display(company_data: dict) -> dict:
    """Return a copy with human-friendly metric strings where useful."""
    out = dict(company_data)
    out["dividend_yield_display"] = format_dividend_yield(company_data.get("dividend_yield"))
    out["pe_ratio_display"] = format_ratio(company_data.get("pe_ratio"))
    out["forward_pe_display"] = format_ratio(company_data.get("forward_pe"))
    out["price_to_book_display"] = format_ratio(company_data.get("price_to_book"))
    out["current_price_display"] = format_price(company_data.get("current_price"))
    rec = company_data.get("recommendation")
    if rec and rec != "N/A":
        out["recommendation_display"] = str(rec).replace("_", " ").title()
    else:
        out["recommendation_display"] = "N/A"
    return out