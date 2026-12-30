import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Tuple

import requests

from .article_dates import resolve_article_published_at
from .macro_filters import filter_macro_articles, prepare_macro_display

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

    def fetch_news_bundle(
        self, ticker: str, sector: str = "N/A", company_name: str = "", days: int = 14
    ) -> Dict:
        """Fetch company + global news in parallel. Global uses Tavily first, then NewsData."""
        ticker = (ticker or "").upper().strip()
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

        return {
            "company_news": company_news,
            "global_news": global_news,
            "macro_brief": macro_brief,
            "global_source": global_source,
        }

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
        articles = prepare_macro_display(raw_tavily, sector=sector)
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

        raw_newsdata = self.get_global_affairs_news(max_articles=15)
        dated = filter_macro_articles(raw_newsdata, max_age_days=21, limit=12)
        articles = prepare_macro_display(dated, sector=sector)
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
            dated = filter_macro_articles(raw_rows, max_age_days=21, limit=12)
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
            response.raise_for_status()
            data = response.json()
            if data.get("status") != "success":
                logger.error("NewsData error: %s", data.get("message", "Unknown"))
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

    def format_news_for_llm(self, articles):
        if not articles:
            return "No recent news articles found."
        formatted_news = "Recent News Articles:\n\n"
        for i, article in enumerate(articles, 1):
            formatted_news += f"{i}. {article['title']}\n"
            formatted_news += f"   Source: {article.get('source', 'Unknown')}\n"
            formatted_news += f"   Summary: {article.get('description', '')}\n"
            formatted_news += f"   Published: {article.get('published_at', '')}\n\n"
        return formatted_news