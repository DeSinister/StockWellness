import logging
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

import requests

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class NewsAPI:
    def __init__(self):
        self.newsdata_key = (
            os.getenv("NEW_NEWS_API_KEY")
            or os.getenv("NEWS_API_KEY")
            or ""
        ).strip()
        self.finnhub_key = os.getenv("FINNHUB_API_KEY", "").strip()
        self.tavily_key = os.getenv("TAVILY_API_KEY", "").strip()
        self.newsdata_url = "https://newsdata.io/api/1/news"

        if not self.newsdata_key:
            logger.warning("NewsData API key not configured (NEW_NEWS_API_KEY / NEWS_API_KEY)")
        if not self.finnhub_key:
            logger.warning("FINNHUB_API_KEY not configured")
        if not self.tavily_key:
            logger.warning("TAVILY_API_KEY not configured")

    def fetch_news_bundle(
        self, ticker: str, sector: str = "N/A", days: int = 14
    ) -> Dict:
        """Fetch company + global news in parallel. Global uses Tavily first, then NewsData."""
        ticker = (ticker or "").upper().strip()
        company_news: List[Dict] = []
        global_news: List[Dict] = []
        macro_brief = ""
        global_source = "none"

        with ThreadPoolExecutor(max_workers=2) as executor:
            company_future = executor.submit(self.get_company_news, ticker, days)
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

    def get_company_news(self, ticker: str, days: int = 14, max_articles: int = 8) -> List[Dict]:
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
            for item in raw[: max_articles * 2]:
                headline = item.get("headline") or ""
                if not headline:
                    continue
                summary = item.get("summary") or ""
                published = ""
                ts = item.get("datetime")
                if ts:
                    try:
                        published = datetime.utcfromtimestamp(ts).isoformat() + "Z"
                    except (TypeError, ValueError, OSError):
                        published = str(ts)
                articles.append(
                    {
                        "title": headline,
                        "description": (summary or "No summary available.")[:500],
                        "url": item.get("url") or "",
                        "source": item.get("source") or "Finnhub",
                        "published_at": published,
                        "category": item.get("category", "company"),
                    }
                )
                if len(articles) >= max_articles:
                    break

            logger.info("Finnhub returned %s articles for %s", len(articles), ticker)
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
        articles, brief = self.get_global_context_tavily(sector)
        if articles or brief:
            return articles, brief, "tavily"

        articles = self.get_global_affairs_news(max_articles=8)
        if articles and not self._is_demo_news(articles):
            return articles, "", "newsdata"

        if articles:
            return articles, "", "demo"
        return [], "", "none"

    def get_global_context_tavily(
        self, sector: str = "stock market", max_results: int = 5
    ) -> Tuple[List[Dict], str]:
        if not self.tavily_key:
            return [], ""

        sector_label = sector if sector and sector != "N/A" else "US equity markets"
        query = (
            f"Federal Reserve interest rates geopolitical risk stock market impact "
            f"{sector_label} latest news"
        )
        payload = {
            "api_key": self.tavily_key,
            "query": query,
            "search_depth": "basic",
            "include_answer": True,
            "max_results": max_results,
        }
        try:
            response = requests.post(
                "https://api.tavily.com/search", json=payload, timeout=15
            )
            if response.status_code != 200:
                logger.error("Tavily error %s: %s", response.status_code, response.text[:300])
                return [], ""

            data = response.json()
            answer = (data.get("answer") or "").strip()
            articles = []
            for item in data.get("results") or []:
                title = item.get("title") or ""
                if not title:
                    continue
                content = item.get("content") or ""
                articles.append(
                    {
                        "title": title,
                        "description": (content or title)[:500],
                        "url": item.get("url") or "",
                        "source": "Tavily",
                        "published_at": datetime.utcnow().isoformat() + "Z",
                        "category": "global",
                    }
                )
            logger.info("Tavily returned %s results", len(articles))
            return articles, answer
        except requests.RequestException as exc:
            logger.error("Tavily network error: %s", exc)
            return [], ""
        except Exception as exc:
            logger.error("Tavily error: %s", exc)
            return [], ""

    def get_global_affairs_news(
        self,
        topics=None,
        days=7,
        max_articles=15,
        use_demo_on_failure: bool = True,
    ):
        """NewsData.io fallback for global headlines."""
        topics = topics or ["Global Tension", "Federal Reserve", "Interest Rates"]
        if not self.newsdata_key:
            logger.error("NewsData API key not configured")
            return self._get_demo_global_news(topics) if use_demo_on_failure else []

        try:
            params = {
                "apikey": self.newsdata_key,
                "q": "geopolitical tension OR Federal Reserve OR interest rates OR stock market",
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
                return self._get_demo_global_news(topics) if use_demo_on_failure else []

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
                articles.append(
                    {
                        "title": article["title"],
                        "description": full_details[:500]
                        + ("..." if len(full_details) > 500 else ""),
                        "url": article["link"],
                        "source": article.get("source", {}).get("name", "NewsData"),
                        "published_at": article.get("pubDate", ""),
                        "content": content,
                        "category": "global",
                    }
                )
                if len(articles) >= max_articles:
                    break

            logger.info("NewsData returned %s articles", len(articles))
            return articles
        except requests.RequestException as exc:
            logger.error("NewsData network error: %s", exc)
            return self._get_demo_global_news(topics) if use_demo_on_failure else []
        except Exception as exc:
            logger.error("NewsData error: %s", exc)
            return self._get_demo_global_news(topics) if use_demo_on_failure else []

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

    @staticmethod
    def _is_demo_news(articles: List[Dict]) -> bool:
        if not articles:
            return False
        sample = (articles[0].get("url") or "") + (articles[0].get("content") or "")
        return "example.com" in sample or "[Demo]" in sample

    def _get_demo_global_news(self, topics):
        demo_articles = [
            {
                "title": "Iran Threatens Strait of Hormuz Closure Amid Rising Oil Tensions",
                "description": "Escalating tensions could affect oil supply and equity volatility.",
                "url": "https://example.com/energy/iran-hormuz",
                "source": "Energy Intelligence",
                "published_at": (datetime.now() - timedelta(hours=3)).isoformat() + "Z",
                "content": "[Demo]",
                "category": "global",
            },
            {
                "title": "US-China Trade Relations Deteriorate as New Tariffs Take Effect",
                "description": "Tariff escalation may disrupt supply chains and hit technology names.",
                "url": "https://example.com/trade/us-china-tariffs",
                "source": "Global Trade Monitor",
                "published_at": (datetime.now() - timedelta(hours=6)).isoformat() + "Z",
                "content": "[Demo]",
                "category": "global",
            },
            {
                "title": "Federal Reserve Signals Rate Path Following Inflation Data",
                "description": "Rates policy remains a key driver for growth vs defensive positioning.",
                "url": "https://example.com/economics/fed-rates",
                "source": "Financial Times",
                "published_at": (datetime.now() - timedelta(hours=12)).isoformat() + "Z",
                "content": "[Demo]",
                "category": "global",
            },
        ]
        logger.info("Using demo global affairs articles for topics: %s", topics)
        return demo_articles