"""Infer publication dates from URLs and normalize article timestamps."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from urllib.parse import urlparse

_SLASH_DATE = re.compile(
    r"/(20\d{2})/(0[1-9]|1[0-2])/(0[1-9]|[12]\d|3[01])(?:/|$|-)"
)
_ISO_IN_PATH = re.compile(
    r"(20\d{2})-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])"
)
_MONTH_YEAR = re.compile(
    r"(january|february|march|april|may|june|july|august|september|october|november|december)"
    r"[-_](20\d{2})",
    re.I,
)
_MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}


def _utc_date(y: int, m: int, d: int) -> datetime:
    return datetime(y, m, d, tzinfo=timezone.utc)


def infer_date_from_url(url: str) -> Optional[datetime]:
    if not url:
        return None
    path = urlparse(url).path.lower() + "?" + (urlparse(url).query or "").lower()

    m = _SLASH_DATE.search(path)
    if m:
        return _utc_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))

    m = _ISO_IN_PATH.search(path)
    if m:
        return _utc_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))

    m = _MONTH_YEAR.search(path)
    if m:
        month = _MONTHS.get(m.group(1).lower())
        year = int(m.group(2))
        if month:
            return _utc_date(year, month, 1)

    return None


def parse_published_at(value: str) -> Optional[datetime]:
    if not value or not str(value).strip():
        return None
    raw = str(value).strip()
    try:
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(raw[:40], fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def resolve_article_published_at(article: Dict[str, Any]) -> str:
    """Return ISO date string (UTC) or empty if unknown."""
    existing = parse_published_at(article.get("published_at") or "")
    if existing:
        return existing.date().isoformat()

    inferred = infer_date_from_url(article.get("url") or "")
    if inferred:
        return inferred.date().isoformat()
    return ""