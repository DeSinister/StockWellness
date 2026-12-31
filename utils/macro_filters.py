"""Filter macro/Tavily headlines for recency and source quality."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List
from urllib.parse import urlparse

from .article_dates import parse_published_at, resolve_article_published_at

_BLOCKED_HOST_FRAGMENTS = (
    "facebook.com",
    "fb.com",
    "instagram.com",
    "twitter.com",
    "x.com",
    "tiktok.com",
    "pinterest.com",
    "reddit.com",
    "linkedin.com",
    "telegram.",
    "whatsapp.com",
)

_LOW_QUALITY_HOST_FRAGMENTS = (
    "share-training",
    "training-class",
    "sarbaguna.com",
    "biyapay.com",
    "blogspot.",
    "wordpress.com",
    "medium.com/@",
    "dailyhunt.in",
)

_STALE_ROUNDUP_MARKERS = re.compile(
    r"\b(november|october|september|august)\s+20\d{2}\b.*\b(week\s+\d|roundup|recap)\b",
    re.I,
)

_CONFLICTING_FED_HOLD = re.compile(
    r"\b(hold(s|ing)?\s+rates|unchanged|pause[sd]?|skip(s|ped)?\s+(a\s+)?(rate\s+)?cut)\b",
    re.I,
)

_STALE_SEASONAL_MACRO = re.compile(
    r"\b(january|february|march|april|may|june|july|august|september|october|november)\s+"
    r"(cpi|inflation|ppi|jobs|employment)\b",
    re.I,
)

_RATE_CUT_HEADLINE = re.compile(
    r"\b(rate cut|cuts rates|cutting rates|expected cut|anticipat\w+ cut)\b",
    re.I,
)

_FED_RATE_DECISION = re.compile(
    r"\b("
    r"fomc|federal reserve|fed\s+(cuts|cut|holds|hold|hikes|hike|raises|raise|decision)|"
    r"interest rate decision|policy rate|fed funds"
    r")\b",
    re.I,
)


def _host(url: str) -> str:
    try:
        return (urlparse(url).netloc or "").lower()
    except Exception:
        return ""


def _blocked_url(url: str) -> bool:
    host = _host(url)
    if not host:
        return True
    path = (urlparse(url).path or "").lower()
    blob = host + path
    if any(frag in blob for frag in _BLOCKED_HOST_FRAGMENTS):
        return True
    if any(frag in blob for frag in _LOW_QUALITY_HOST_FRAGMENTS):
        return True
    return False


def _article_cutoff_dt(pub_iso: str, url: str, max_age_days: int) -> bool:
    """True if article is too old or undated (undated macro sources are dropped)."""
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=max_age_days)
    dt = parse_published_at(pub_iso)
    if not dt and url:
        from .article_dates import infer_date_from_url

        dt = infer_date_from_url(url)
    if not dt:
        return True
    return dt < cutoff


def is_fed_rate_decision_article(article: Dict[str, Any]) -> bool:
    text = f"{article.get('title') or ''} {article.get('description') or ''}"
    return bool(_FED_RATE_DECISION.search(text))


def _drop_stale_fed_story(article: Dict[str, Any], pub_iso: str) -> bool:
    title = article.get("title") or ""
    desc = article.get("description") or ""
    url = article.get("url") or ""
    text = f"{title} {desc} {url}"
    lower_title = title.lower()
    if is_fed_rate_decision_article(article):
        return False
    if _STALE_ROUNDUP_MARKERS.search(text):
        return True
    if "august-2026" in url.lower() or "august_2026" in url.lower():
        return True
    if _STALE_SEASONAL_MACRO.search(text) and not re.search(
        r"\b(december|january)\s+(cpi|inflation|fed|fomc)\b", text, re.I
    ):
        return True
    if _RATE_CUT_HEADLINE.search(lower_title) and not re.search(
        r"\b(hike|hiked|raises|raised|increase)\b", lower_title
    ):
        return True
    if _CONFLICTING_FED_HOLD.search(title) and "hike" not in lower_title:
        if "cut" in lower_title or "hold" in lower_title:
            return True
    return False


def is_blocked_macro_url(url: str) -> bool:
    return _blocked_url(url)


_US_MACRO_RE = re.compile(
    r"\b("
    r"federal reserve|\bfed\b|fomc|interest rate|treasury|yield curve|"
    r"inflation|cpi|ppi|jobs report|nonfarm|labor market|"
    r"s&p|s&p 500|nasdaq|dow jones|wall street|us stock|u\.s\. stock|"
    r"equit(?:y|ies)|rate cut|rate hike|monetary policy|soft landing|"
    r"gdp|recession|bond market|mortgage rate"
    r")\b",
    re.I,
)

_BROAD_US_MARKET_RE = re.compile(
    r"\b(stock market|shares rally|shares fall|market selloff|bull market|bear market)\b",
    re.I,
)

_FOREIGN_INDEX_RE = re.compile(
    r"\b(sensex|nifty|nikkei|ftse 100|dax|hang seng|shanghai composite|"
    r"bovespa|kospi|asx 200)\b",
    re.I,
)

_OFF_TOPIC_RE = re.compile(
    r"\b(cuba|caribbean|bollywood|cricket world cup|celebrity|royal family)\b",
    re.I,
)

_IRA_POLICY_RE = re.compile(
    r"\binflation reduction act\b|\bIRA\s+(bill|law|subsid|credit|tax)\b",
    re.I,
)

_SECTOR_EXTRAS: Dict[str, tuple[str, ...]] = {
    "communication services": ("advertising", "streaming", "search", "social media", "cloud"),
    "technology": ("software", "semiconductor", "cloud", "artificial intelligence", "chip"),
    "consumer cyclical": ("retail", "e-commerce", "autos", "travel"),
    "consumer defensive": ("grocery", "staples", "household"),
    "financial services": ("banks", "lending", "credit", "insurance"),
    "healthcare": ("biotech", "pharma", "hospitals"),
    "energy": ("oil", "natural gas", "opec", "crude"),
    "utilities": ("power grid", "electric utility"),
    "industrials": ("manufacturing", "aerospace", "defense"),
    "basic materials": ("mining", "metals", "commodities", "lumber"),
    "real estate": ("reit", "housing", "commercial property"),
}


def _sector_match_terms(sector: str) -> List[str]:
    base = (sector or "").strip()
    if not base or base.upper() == "N/A":
        return []
    lower = base.lower()
    terms = [t for t in re.split(r"[/,&]+", lower) if len(t.strip()) >= 3]
    terms.extend(lower.split())
    for key, extras in _SECTOR_EXTRAS.items():
        if key in lower:
            terms.extend(extras)
    seen: set[str] = set()
    out: List[str] = []
    for term in terms:
        t = term.strip()
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out


def _normalize_headline(title: str) -> str:
    t = re.sub(r"[^\w\s]", " ", (title or "").lower())
    return " ".join(t.split())


def headlines_near_duplicate(a: str, b: str) -> bool:
    na, nb = _normalize_headline(a), _normalize_headline(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    if len(na) > 24 and (na in nb or nb in na):
        return True
    sa, sb = set(na.split()), set(nb.split())
    if not sa or not sb:
        return False
    overlap = len(sa & sb) / len(sa | sb)
    return overlap >= 0.72


def dedupe_macro_headlines(articles: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    kept: List[Dict[str, Any]] = []
    for item in articles or []:
        title = item.get("title") or ""
        if any(headlines_near_duplicate(title, k.get("title") or "") for k in kept):
            continue
        kept.append(item)
    return kept


def macro_relevance_score(article: Dict[str, Any], sector: str = "N/A") -> int:
    text = " ".join(
        [
            article.get("title") or "",
            article.get("description") or "",
        ]
    )
    if not text.strip():
        return -10
    if _IRA_POLICY_RE.search(text) and not _US_MACRO_RE.search(text):
        return -10
    if _OFF_TOPIC_RE.search(text) and not _US_MACRO_RE.search(text):
        return -10
    if _FOREIGN_INDEX_RE.search(text) and not _US_MACRO_RE.search(text):
        return -10
    score = 0
    if _US_MACRO_RE.search(text):
        score += 3
    if _BROAD_US_MARKET_RE.search(text):
        score += 2
    for term in _sector_match_terms(sector):
        if term in text.lower():
            score += 2
            break
    return score


def filter_macro_relevance(
    articles: List[Dict[str, Any]], *, sector: str = "N/A", limit: int = 2
) -> List[Dict[str, Any]]:
    scored: List[tuple[int, Dict[str, Any]]] = []
    for item in articles or []:
        score = macro_relevance_score(item, sector)
        if score <= 0:
            continue
        scored.append((score, item))
    scored.sort(
        key=lambda pair: (pair[0], pair[1].get("published_at") or ""),
        reverse=True,
    )
    return [item for _, item in scored[:limit]]


def prepare_macro_display(
    articles: List[Dict[str, Any]], *, sector: str = "N/A", limit: int = 2
) -> List[Dict[str, Any]]:
    """Recency-qualified articles → dedupe → US/sector relevance cap."""
    deduped = dedupe_macro_headlines(articles)
    return filter_macro_relevance(deduped, sector=sector, limit=limit)


def filter_macro_articles(
    articles: List[Dict[str, Any]],
    *,
    max_age_days: int = 7,
    fed_max_age_days: int = 120,
    limit: int = 5,
) -> List[Dict[str, Any]]:
    """Non-Fed macro: short recency window. Fed/FOMC rate decisions: kept until superseded (long cap)."""
    cleaned: List[Dict[str, Any]] = []
    for item in articles or []:
        url = (item.get("url") or "").strip()
        if not url or _blocked_url(url):
            continue
        pub = resolve_article_published_at(item)
        if not pub:
            continue
        age_limit = fed_max_age_days if is_fed_rate_decision_article(item) else max_age_days
        if _article_cutoff_dt(pub, url, age_limit):
            continue
        candidate = dict(item)
        candidate["published_at"] = pub
        if _drop_stale_fed_story(candidate, pub):
            continue
        cleaned.append(candidate)

    cleaned.sort(key=lambda a: a.get("published_at") or "", reverse=True)
    return cleaned[:limit]