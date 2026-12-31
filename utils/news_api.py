import json
import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import requests

from .article_dates import resolve_article_published_at
from .macro_filters import filter_macro_articles, prepare_macro_display
from .news_bundle_refresh import refresh_news_bundle

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _clean_env(value: str) -> str:
    """Strip whitespace and optional wrapping quotes from Render/host env values."""
    val = (value or "").strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
        val = val[1:-1].strip()
    return val


class NewsAPI:
    def __init__(self):
        self.newsdata_key = _clean_env(
            os.getenv("NEW_NEWS_API_KEY") or os.getenv("NEWS_API_KEY") or ""
        )
        self.finnhub_key = _clean_env(os.getenv("FINNHUB_API_KEY", ""))
        self.tavily_key = _clean_env(os.getenv("TAVILY_API_KEY", ""))
        self.newsdata_url = "https://newsdata.io/api/1/news"

        if not self.newsdata_key:
            logger.warning("NewsData API key not configured (NEW_NEWS_API_KEY / NEWS_API_KEY)")
        if not self.finnhub_key:
            logger.warning("FINNHUB_API_KEY not configured")
        if not self.tavily_key:
            logger.warning("TAVILY_API_KEY not configured")
        self._newsdata_rate_limited = False
        self._newsdata_cooldown_until = self._load_newsdata_cooldown_until()

    @staticmethod
    def _project_root() -> Path:
        return Path(__file__).resolve().parent.parent

    def _news_api_state_file(self) -> Path:
        root = self._project_root() / "cache"
        root.mkdir(parents=True, exist_ok=True)
        return root / "news_api_state.json"

    def _load_newsdata_cooldown_until(self) -> Optional[datetime]:
        force = (os.getenv("NEWS_SKIP_NEWSDATA") or "").strip().lower()
        if force in ("1", "true", "yes"):
            return datetime.now(timezone.utc) + timedelta(days=365)
        path = self._news_api_state_file()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            raw = data.get("newsdata_blocked_until")
            if not raw:
                return None
            return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        except (OSError, json.JSONDecodeError, ValueError):
            return None

    def _persist_newsdata_cooldown(self, hours: int = 48) -> None:
        hours = int(os.getenv("NEWSDATA_COOLDOWN_HOURS", str(hours)) or hours)
        until = datetime.now(timezone.utc) + timedelta(hours=hours)
        self._newsdata_cooldown_until = until
        self._newsdata_rate_limited = True
        try:
            self._news_api_state_file().write_text(
                json.dumps(
                    {
                        "newsdata_blocked_until": until.isoformat(),
                        "reason": "rate_limited",
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
        except OSError as err:
            logger.warning("Could not persist NewsData cooldown: %s", err)
        logger.warning(
            "NewsData skipped until %s (%sh cooldown); using cache/stub macro",
            until.strftime("%Y-%m-%d %H:%M UTC"),
            hours,
        )

    def _newsdata_skipped(self) -> bool:
        until = self._newsdata_cooldown_until
        if until is None:
            return False
        return datetime.now(timezone.utc) < until.replace(tzinfo=timezone.utc)

    def _news_bundle_cache_file(self, ticker: str) -> Path:
        root = self._project_root() / "cache" / "news_bundles"
        root.mkdir(parents=True, exist_ok=True)
        return root / f"{ticker.upper()}.json"

    def _persist_news_bundle(self, ticker: str, bundle: Dict) -> None:
        cn = bundle.get("company_news") or []
        gn = bundle.get("global_news") or []
        if not cn and not gn:
            return
        if bundle.get("global_source") == "offline_stub":
            return
        try:
            payload = {
                "saved_at": datetime.now(timezone.utc).isoformat(),
                "bundle": {
                    "company_news": cn,
                    "global_news": gn,
                    "macro_brief": bundle.get("macro_brief") or "",
                    "global_source": bundle.get("global_source") or "none",
                },
            }
            self._news_bundle_cache_file(ticker).write_text(
                json.dumps(payload, indent=2), encoding="utf-8"
            )
        except OSError as err:
            logger.warning("Could not persist news bundle cache: %s", err)

    def _load_persisted_news_bundle(self, ticker: str) -> Optional[Dict]:
        path = self._news_bundle_cache_file(ticker)
        try:
            if not path.is_file():
                return None
            data = json.loads(path.read_text(encoding="utf-8"))
            return data.get("bundle") if isinstance(data, dict) else None
        except (OSError, json.JSONDecodeError) as err:
            logger.warning("News bundle cache read failed: %s", err)
            return None

    def _load_news_from_report_cache(self, ticker: str) -> Optional[Dict]:
        """Reuse headlines from a prior successful /analyze cache entry."""
        ticker = ticker.upper()
        cache_dir = self._project_root() / "cache"
        if not cache_dir.is_dir():
            return None
        candidates = sorted(
            cache_dir.glob("*.json"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for path in candidates:
            try:
                envelope = json.loads(path.read_text(encoding="utf-8"))
                payload = envelope.get("value") if isinstance(envelope, dict) else None
                if not isinstance(payload, dict) or payload.get("ticker") != ticker:
                    continue
                rag = (payload.get("analysis") or {}).get("rag_context") or {}
                cn = rag.get("company_news") or []
                gn = rag.get("global_news") or []
                if not cn and not gn:
                    continue
                logger.info(
                    "Reusing news headlines from prior analysis cache (%s)", path.name
                )
                return {
                    "company_news": cn,
                    "global_news": gn,
                    "macro_brief": rag.get("macro_brief") or "",
                    "global_source": f"cached_report:{rag.get('global_news_source', 'unknown')}",
                }
            except (OSError, json.JSONDecodeError):
                continue
        return None

    @staticmethod
    def _stub_news_bundle(ticker: str, company_name: str = "") -> Dict:
        now = datetime.now(timezone.utc).isoformat()
        label = (company_name or ticker or "Issuer").strip()
        return {
            "company_news": [
                {
                    "title": f"{label} ({ticker}): headline placeholder (offline)",
                    "description": (
                        "Live news APIs were rate-limited or unavailable. "
                        "This run relies on Yahoo fundamentals, trend stats, and book RAG."
                    ),
                    "source": "offline_stub",
                    "published_at": now,
                    "category": "company",
                }
            ],
            "global_news": [
                {
                    "title": "Macro headlines unavailable (API limit)",
                    "description": (
                        "No fresh global headlines. Macro section uses evidence catalog "
                        "and any cached macro brief only."
                    ),
                    "source": "offline_stub",
                    "published_at": now,
                    "category": "global",
                }
            ],
            "macro_brief": "",
            "global_source": "offline_stub",
        }

    @staticmethod
    def _merge_news_bundles(live: Dict, fallback: Dict) -> Dict:
        live_cn = list(live.get("company_news") or [])
        live_gn = list(live.get("global_news") or [])
        fb_cn = fallback.get("company_news") or []
        fb_gn = fallback.get("global_news") or []
        macro = live.get("macro_brief") or fallback.get("macro_brief") or ""
        src = live.get("global_source") or "none"
        if not live_cn and fb_cn:
            live_cn = fb_cn
        if not live_gn and fb_gn:
            live_gn = fb_gn
            if src in ("none", ""):
                src = fallback.get("global_source") or "cached"
        return {
            "company_news": live_cn,
            "global_news": live_gn,
            "macro_brief": macro,
            "global_source": src,
        }

    def _finalize_news_bundle(self, bundle: Dict, *, sector: str = "N/A") -> Dict:
        out = refresh_news_bundle(dict(bundle), sector=sector)
        out["company_news_status"] = self._company_news_screen_status(out)
        return out

    def _apply_news_fallbacks(
        self,
        ticker: str,
        bundle: Dict,
        company_name: str = "",
        *,
        sector: str = "N/A",
    ) -> Dict:
        cn = bundle.get("company_news") or []
        gn = bundle.get("global_news") or []
        if cn and gn:
            return self._finalize_news_bundle(bundle, sector=sector)

        reason = "rate_limited" if self._newsdata_rate_limited else "partial_empty"
        logger.warning(
            "News bundle %s for %s; trying persisted / report cache / stub",
            reason,
            ticker,
        )
        fallback = (
            self._load_persisted_news_bundle(ticker)
            or self._load_news_from_report_cache(ticker)
        )
        if fallback:
            bundle = self._merge_news_bundles(bundle, fallback)
        cn = bundle.get("company_news") or []
        gn = bundle.get("global_news") or []
        if not cn or not gn:
            stub = self._stub_news_bundle(ticker, company_name)
            if not cn:
                bundle["company_news"] = stub["company_news"]
            if not gn:
                bundle["global_news"] = stub["global_news"]
                if bundle.get("global_source") in (None, "", "none"):
                    bundle["global_source"] = stub["global_source"]
        return self._finalize_news_bundle(bundle, sector=sector)

    def fetch_news_bundle(
        self, ticker: str, sector: str = "N/A", company_name: str = "", days: int = 14
    ) -> Dict:
        """Fetch company + global news in parallel. Global uses Tavily first, then NewsData."""
        ticker = (ticker or "").upper().strip()
        self._newsdata_rate_limited = False
        company_news: List[Dict] = []
        global_news: List[Dict] = []
        macro_brief = ""
        global_source = "none"

        with ThreadPoolExecutor(max_workers=2) as executor:
            company_future = executor.submit(
                self.get_company_news, ticker, days, company_name=company_name
            )
            global_future = executor.submit(self.get_global_market_context, sector)
            try:
                company_news = company_future.result(timeout=15)
            except Exception as exc:
                logger.error("Company news fetch failed: %s", exc)
            try:
                global_news, macro_brief, global_source = global_future.result(timeout=20)
            except Exception as exc:
                logger.error("Global news fetch failed: %s", exc)

        bundle = {
            "company_news": company_news,
            "global_news": global_news,
            "macro_brief": macro_brief,
            "global_source": global_source,
        }
        bundle = self._apply_news_fallbacks(
            ticker, bundle, company_name=company_name, sector=sector
        )
        self._persist_news_bundle(ticker, bundle)
        return bundle

    @staticmethod
    def _company_news_screen_status(bundle: Dict) -> str:
        """fresh | empty | failed — failed means stub/unscreened tape (publish gate may block)."""
        articles = list(bundle.get("company_news") or [])
        if not articles:
            return "empty"
        for art in articles[:8]:
            src = str(art.get("source") or "").lower()
            title = str(art.get("title") or "").lower()
            if src == "offline_stub" or "headline placeholder (offline)" in title:
                return "failed"
        return "fresh"

    @staticmethod
    def _company_name_hints(company_name: str) -> List[str]:
        name = (company_name or "").strip()
        if not name or name == "N/A":
            return []
        hints = [name.lower()]
        first = name.split()[0].lower()
        if len(first) >= 3:
            hints.append(first)
        return hints

    def _article_matches_company(
        self, article: Dict, ticker: str, company_name: str
    ) -> bool:
        ticker_u = (ticker or "").upper()
        text = " ".join(
            [
                article.get("title") or "",
                article.get("description") or "",
            ]
        ).lower()
        if ticker_u.lower() in text:
            return True
        if re.search(rf"\b{re.escape(ticker_u)}\b", text, re.I):
            return True
        for hint in self._company_name_hints(company_name):
            if hint in text:
                return True
        return False

    def get_company_news(
        self,
        ticker: str,
        days: int = 14,
        max_articles: int = 8,
        company_name: str = "",
    ) -> List[Dict]:
        if not ticker or not self.finnhub_key:
            return []

        to_date = datetime.now().date()
        from_date = (datetime.now() - timedelta(days=days)).date()
        url = "https://finnhub.io/api/v1/company-news"
        params = {
            "symbol": ticker,
            "from": from_date.isoformat(),
            "to": to_date.isoformat(),
            "token": self.finnhub_key,
        }
        try:
            response = requests.get(url, params=params, timeout=10)
            response.raise_for_status()
            raw = response.json()
            if not isinstance(raw, list):
                logger.error("Unexpected Finnhub payload: %s", str(raw)[:200])
                return []

            articles = []
            for item in raw[: max_articles * 3]:
                headline = item.get("headline") or ""
                if not headline:
                    continue
                summary = item.get("summary") or ""
                published = ""
                ts = item.get("datetime")
                if ts:
                    try:
                        published = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
                    except (TypeError, ValueError, OSError):
                        published = str(ts)
                candidate = {
                    "title": headline,
                    "description": (summary or "No summary available.")[:500],
                    "url": item.get("url") or "",
                    "source": item.get("source") or "Finnhub",
                    "published_at": published,
                    "category": item.get("category", "company"),
                }
                resolved = resolve_article_published_at(candidate)
                if resolved:
                    candidate["published_at"] = resolved
                if not self._article_matches_company(candidate, ticker, company_name):
                    continue
                articles.append(candidate)
                if len(articles) >= max_articles:
                    break

            logger.info("Finnhub returned %s relevant articles for %s", len(articles), ticker)
            return articles
        except requests.RequestException as exc:
            logger.error("Finnhub network error: %s", exc)
            return []
        except Exception as exc:
            logger.error("Finnhub error: %s", exc)
            return []

    def get_global_market_context(
        self, sector: str = "stock market"
    ) -> Tuple[List[Dict], str, str]:
        """Tavily first; NewsData fallback. Returns (articles, macro_brief, source_name)."""
        raw_tavily, brief, tavily_note = self.get_global_context_tavily(sector)
        articles = prepare_macro_display(raw_tavily, sector=sector, limit=2)
        if raw_tavily and not articles:
            logger.info(
                "Tavily dated articles failed relevance filter (count=%s)",
                len(raw_tavily),
            )
        if articles:
            if brief:
                return articles, brief, "tavily"
            return articles, "", "tavily"
        if tavily_note:
            logger.info("Tavily macro empty: %s", tavily_note)

        if self._newsdata_skipped():
            return [], "", "newsdata_cooldown"
        raw_newsdata = self.get_global_affairs_news(max_articles=15)
        dated = filter_macro_articles(raw_newsdata, max_age_days=7, fed_max_age_days=120, limit=12)
        articles = prepare_macro_display(dated, sector=sector, limit=2)
        if articles:
            logger.info(
                "NewsData macro fallback kept %s articles (raw=%s, dated=%s)",
                len(articles),
                len(raw_newsdata),
                len(dated),
            )
            return articles, "", "newsdata"
        if raw_newsdata:
            logger.info(
                "NewsData fallback dropped all %s articles (dated=%s) after relevance filter",
                len(raw_newsdata),
                len(dated),
            )

        return [], "", "none"

    @staticmethod
    def _tavily_published_at(item: Dict) -> str:
        for key in ("published_date", "published_at", "date"):
            val = item.get(key)
            if val:
                return str(val)
        return ""

    @staticmethod
    def _macro_window_dates(days: int = 21) -> tuple[str, str]:
        end = date.today()
        start = end - timedelta(days=days)
        return start.isoformat(), end.isoformat()

    def _tavily_rows_from_response(self, data: Dict) -> List[Dict]:
        articles: List[Dict] = []
        for item in data.get("results") or []:
            title = item.get("title") or ""
            if not title:
                continue
            content = item.get("content") or ""
            pub = self._tavily_published_at(item)
            row = {
                "title": title,
                "description": (content or title)[:500],
                "url": item.get("url") or "",
                "source": "Tavily",
                "published_at": pub or "",
                "category": "global",
            }
            resolved = resolve_article_published_at(row)
            if not resolved:
                continue
            row["published_at"] = resolved
            articles.append(row)
        return articles

    def _tavily_search(
        self,
        *,
        sector: str,
        topic: str,
        max_results: int = 12,
        filter_by_published_date: bool = True,
    ) -> Tuple[List[Dict], str, str]:
        """Returns (dated_articles, answer, status_note)."""
        sector_label = sector if sector and sector != "N/A" else "US equity markets"
        query = (
            f"US Federal Reserve interest rates inflation stock market {sector_label} "
            f"latest"
        )
        start_date, end_date = self._macro_window_dates(21)
        payload = {
            "query": query,
            "topic": topic,
            "search_depth": "advanced",
            "include_answer": True,
            "max_results": max_results,
            "start_date": start_date,
            "end_date": end_date,
            "include_published_date": True,
            "filter_by_published_date": filter_by_published_date,
        }
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.tavily_key}",
        }
        try:
            response = requests.post(
                "https://api.tavily.com/search",
                json=payload,
                headers=headers,
                timeout=15,
            )
            if response.status_code != 200:
                note = f"HTTP {response.status_code}: {response.text[:160]}"
                logger.error("Tavily %s error: %s", topic, note)
                return [], "", note

            data = response.json()
            answer = (data.get("answer") or "").strip()
            raw_rows = self._tavily_rows_from_response(data)
            dated = filter_macro_articles(raw_rows, max_age_days=7, fed_max_age_days=120, limit=12)
            note = (
                f"topic={topic} raw={len(raw_rows)} after_recency={len(dated)} "
                f"filter_by_date={filter_by_published_date}"
            )
            logger.info("Tavily %s: %s", topic, note)
            return dated, answer, note
        except requests.RequestException as exc:
            note = f"network error ({topic}): {exc}"
            logger.error("Tavily %s", note)
            return [], "", note
        except Exception as exc:
            note = f"error ({topic}): {exc}"
            logger.error("Tavily %s", note)
            return [], "", note

    def get_global_context_tavily(
        self, sector: str = "stock market", max_results: int = 12
    ) -> Tuple[List[Dict], str, str]:
        if not self.tavily_key:
            return [], "", "TAVILY_API_KEY not configured"

        articles, answer, note = self._tavily_search(
            sector=sector, topic="finance", max_results=max_results
        )
        if articles:
            return articles, answer, note

        if "after_recency=0" in note or "raw=0" in note:
            logger.info(
                "Tavily finance empty after date/recency filter; retrying topic=news"
            )
            news_articles, news_answer, news_note = self._tavily_search(
                sector=sector, topic="news", max_results=max_results
            )
            if news_articles:
                return news_articles, news_answer or answer, news_note
            return [], "", f"{note}; news retry: {news_note}"

        return [], "", note

    def get_global_affairs_news(
        self,
        topics=None,
        days=7,
        max_articles=15,
    ):
        """NewsData.io fallback for global headlines."""
        if self._newsdata_skipped():
            return []
        if not self.newsdata_key:
            logger.error("NewsData API key not configured")
            return []

        try:
            params = {
                "apikey": self.newsdata_key,
                "q": (
                    '"Federal Reserve" OR "interest rates" OR inflation OR '
                    '"stock market" OR "S&P 500" OR Nasdaq OR "Treasury yields"'
                ),
                "language": "en",
                "size": min(max_articles, 10),
                "removeduplicate": 1,
            }
            logger.info("NewsData request: %s", self.newsdata_url)
            response = requests.get(self.newsdata_url, params=params, timeout=10)
            if response.status_code in (401, 403, 422, 429):
                body = response.text[:240]
                logger.warning(
                    "NewsData unavailable HTTP %s: %s",
                    response.status_code,
                    body,
                )
                if "rate" in body.lower() or response.status_code in (422, 429):
                    self._persist_newsdata_cooldown()
                return []
            response.raise_for_status()
            data = response.json()
            if data.get("status") != "success":
                message = str(data.get("message", "Unknown"))
                logger.error("NewsData error: %s", message)
                if "rate" in message.lower():
                    self._persist_newsdata_cooldown()
                return []

            raw_articles = data.get("results", [])
            articles = []
            for article in raw_articles:
                if not article.get("title") or not article.get("link"):
                    continue
                if "[Removed]" in article.get("title", ""):
                    continue
                description = article.get("description", "No description available")
                content = article.get("content", "")
                full_details = description
                if content and content != description:
                    content_clean = content.split("[+")[0].strip()
                    if content_clean and len(content_clean) > len(description):
                        full_details = f"{description} {content_clean}"
                row = {
                    "title": article["title"],
                    "description": full_details[:500]
                    + ("..." if len(full_details) > 500 else ""),
                    "url": article["link"],
                    "source": article.get("source", {}).get("name", "NewsData"),
                    "published_at": article.get("pubDate", ""),
                    "content": content,
                    "category": "global",
                }
                resolved = resolve_article_published_at(row)
                if resolved:
                    row["published_at"] = resolved
                articles.append(row)
                if len(articles) >= max_articles:
                    break

            logger.info("NewsData returned %s articles", len(articles))
            return articles
        except requests.RequestException as exc:
            logger.error("NewsData network error: %s", exc)
            return []
        except Exception as exc:
            logger.error("NewsData error: %s", exc)
            return []

    def format_news_for_llm(self, articles, *, limit: int = 5, desc_max: int = 500):
        if not articles:
            return "No recent news articles found."
        formatted_news = "Recent News Articles:\n\n"
        for i, article in enumerate(articles[:limit], 1):
            desc = (article.get("description") or "")[:desc_max]
            formatted_news += f"{i}. {article['title']}\n"
            formatted_news += f"   Source: {article.get('source', 'Unknown')}\n"
            formatted_news += f"   Summary: {desc}\n"
            formatted_news += f"   Published: {article.get('published_at', '')}\n\n"
        return formatted_news

    def search_issuer_gap(
        self, ticker: str, company_name: str, gap_kind: str
    ) -> List[Dict]:
        """At most one allowlisted Tavily issuer search; returns up to 2 dated hits."""
        if not self.tavily_key or gap_kind not in ("guidance", "buyback"):
            return []
        ticker = (ticker or "").upper().strip()
        name = (company_name or ticker).strip()
        if gap_kind == "guidance":
            query = f"{ticker} {name} quarterly earnings guidance"
            prefix = "web.guidance"
        else:
            query = f"{ticker} {name} share repurchase"
            prefix = "web.buyback"

        start_date, end_date = self._macro_window_dates(21)
        payload = {
            "query": query,
            "topic": "news",
            "search_depth": "basic",
            "include_answer": False,
            "max_results": 4,
            "start_date": start_date,
            "end_date": end_date,
            "include_published_date": True,
            "filter_by_published_date": True,
        }
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.tavily_key}",
        }
        try:
            response = requests.post(
                "https://api.tavily.com/search",
                json=payload,
                headers=headers,
                timeout=12,
            )
            if response.status_code != 200:
                logger.warning("Issuer Tavily HTTP %s", response.status_code)
                return []
            raw_rows = self._tavily_rows_from_response(response.json())
            dated = filter_macro_articles(raw_rows, max_age_days=7, fed_max_age_days=120, limit=6)
        except Exception as exc:
            logger.warning("Issuer Tavily failed: %s", exc)
            return []

        kept: List[Dict] = []
        needle = ticker.lower()
        name_token = name.split()[0].lower() if name else ""
        for row in dated:
            blob = f"{row.get('title', '')} {row.get('description', '')}".lower()
            if needle not in blob and name_token and name_token not in blob:
                continue
            kept.append(
                {
                    "title": row.get("title"),
                    "description": (row.get("description") or "")[:180],
                    "url": row.get("url"),
                    "published_at": row.get("published_at"),
                    "source": "Tavily",
                    "category": "issuer_gap",
                    "evidence_id": f"{prefix}.{len(kept)}",
                }
            )
            if len(kept) >= 2:
                break
        logger.info(
            "Issuer gap search kind=%s ticker=%s kept=%s", gap_kind, ticker, len(kept)
        )
        return kept