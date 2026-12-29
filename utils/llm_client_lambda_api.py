import anthropic
import os
import json
import logging
import requests
from typing import Any, Dict

from .news_api import NewsAPI
from .news_summarizer import NewsSummarizer
from .price_context import summarize_price_context
from .rag_filters import filter_rag_results
from .claude_model import AnalysisUnavailableError, claude_messages_create, extract_message_text

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class LambdaAPILLMClient:
    def __init__(self):
        self.api_key = os.getenv('ANTHROPIC_API_KEY')
        if not self.api_key or self.api_key == 'your_anthropic_api_key_here':
            logger.warning("ANTHROPIC_API_KEY not found or not configured in environment variables")
            self.client = None
        else:
            try:
                self.client = anthropic.Anthropic(api_key=self.api_key)
            except Exception as e:
                logger.error(f"Failed to initialize Anthropic client: {str(e)}")
                self.client = None

        self.lambda_api_endpoint = os.getenv(
            "STOCKWELLNESS_SEMANTIC_API_URL",
            "https://ni0jvfqned.execute-api.us-east-2.amazonaws.com/default/stockwellness-semantic-search-v2",
        )

        try:
            self.news_api = NewsAPI()
            self.news_summarizer = NewsSummarizer()
            logger.info("News components initialized successfully")
        except Exception as e:
            logger.error(f"Failed to initialize news systems: {e}")
            self.news_api = None
            self.news_summarizer = None

    def search_investment_books(self, query):
        """Search investment books using Lambda API. Returns (results, api_failed)."""
        try:
            response = requests.post(
                self.lambda_api_endpoint,
                json={"query": query},
                headers={"Content-Type": "application/json"},
                timeout=90
            )
            if response.status_code == 200:
                data = response.json()
                return data.get('results', []), False
            logger.error(f"Lambda API error: {response.status_code} - {response.text}")
            return [], True
        except Exception as e:
            logger.error(f"Error calling Lambda API: {e}")
            return [], True

    @staticmethod
    def _fmt(value, prefix="", suffix=""):
        if value is None or value == "N/A":
            return "N/A"
        if isinstance(value, (int, float)) and prefix == "$" and value > 1_000_000:
            return f"${value:,.0f}"
        if isinstance(value, float):
            return f"{prefix}{value:.2f}{suffix}"
        return f"{prefix}{value}{suffix}"

    def get_stock_analysis(
        self,
        company_data: Dict[str, Any],
        price_data,
        news_bundle: Dict[str, Any],
    ):
        """Get comprehensive stock analysis using Lambda-powered RAG and a pre-fetched news bundle."""
        if not self.client:
            raise AnalysisUnavailableError(
                "Analysis is temporarily unavailable. Check that ANTHROPIC_API_KEY is configured."
            )

        try:
            news_bundle = news_bundle or {}
            company_news = news_bundle.get('company_news', []) or []
            global_news = news_bundle.get('global_news', []) or []
            macro_brief = news_bundle.get('macro_brief', '') or ''
            global_source = news_bundle.get('global_source', 'none') or 'none'

            ticker = company_data.get('symbol', 'UNKNOWN')
            sector = company_data.get('sector', 'N/A')

            investment_themes = "investment principles risk management diversification"
            if self.news_summarizer:
                try:
                    investment_themes = self.news_summarizer.summarize_investment_themes(
                        global_news,
                        company_articles=company_news,
                        macro_brief=macro_brief,
                    )
                except Exception as e:
                    logger.error("Error deriving investment themes: %s", e)

            logger.info(
                "News: %s company, %s global (%s); themes: '%s...'",
                len(company_news),
                len(global_news),
                global_source,
                investment_themes[:60],
            )

            raw_rag, rag_api_failed = self.search_investment_books(investment_themes)
            rag_results = filter_rag_results(raw_rag, limit=3)

            book_context = ""
            if rag_results:
                book_context = "Relevant Investment Principles from Literature:\n\n"
                for i, result in enumerate(rag_results, 1):
                    book_context += f"{i}. From '{result['book_name']}' (Page {result['page']}):\n"
                    book_context += f"   {result['text'][:400]}{'...' if len(result['text']) > 400 else ''}\n\n"
            else:
                book_context = "Investment literature context not available for this run."

            company_news_block = "No company-specific headlines available."
            global_news_block = "No macro headlines available."
            if self.news_api:
                company_news_block = self.news_api.format_news_for_llm(company_news[:5])
                global_news_block = self.news_api.format_news_for_llm(global_news[:5])

            price_stats = summarize_price_context(price_data)
            summary_snippet = (company_data.get('summary') or 'N/A')[:400]
            if company_data.get('summary') and len(company_data['summary']) > 400:
                summary_snippet += "..."

            company_name = company_data.get('name', 'Unknown Company')
            prompt = f"""
You are a professional stock analyst. Analyze the company below and provide a recommendation in JSON format.

COMPANY:
- Name/Ticker: {company_name} ({ticker})
- Industry: {company_data.get('industry', 'N/A')}
- Sector: {sector}
- Current Price: ${company_data.get('current_price', 'N/A')}
- Market Cap: {self._fmt(company_data.get('market_cap'), '$')}
- Trailing P/E: {company_data.get('pe_ratio', 'N/A')}
- Forward P/E: {company_data.get('forward_pe', 'N/A')}
- Price/Book: {company_data.get('price_to_book', 'N/A')}
- Dividend Yield: {company_data.get('dividend_yield', 'N/A')}
- Street Recommendation (Yahoo): {company_data.get('recommendation', 'N/A')}
- Analyst Target (mean): {company_data.get('target_mean_price', 'N/A')}
- Analyst Target Range: {company_data.get('target_low_price', 'N/A')} - {company_data.get('target_high_price', 'N/A')}
- Business Summary: {summary_snippet}

PRICE CONTEXT (6 months):
- {price_stats}

COMPANY NEWS (Finnhub):
{company_news_block}

MACRO CONTEXT (source: {global_source}):
- Macro brief: {macro_brief or 'N/A'}
{global_news_block}

INVESTMENT THEMES (for book search): {investment_themes}

BOOK EXCERPTS (semantic search):
{book_context}

INSTRUCTIONS:
- Provide a concise BUY, HOLD, or SELL recommendation.
- Weigh fundamentals, price action, Street targets, the company and macro news above, and book excerpts.
- List key success factors and risks grounded in the inputs above; do not invent facts not supported by the data.
- Do not invent a price target; Street targets are shown separately from Yahoo Finance.
- Return strictly in JSON format as below:

{{
    "recommendation": "BUY|HOLD|SELL",
    "rationale": "<detailed explanation>",
    "key_factors": ["<factor 1>", "<factor 2>"],
    "risks": ["<risk 1>", "<risk 2>"]
}}
"""
            message = claude_messages_create(
                self.client,
                max_tokens=4096,
                messages=[{"role": "user", "content": prompt}],
                effort="medium",
            )

            response_text = extract_message_text(message)

            try:
                json_start = response_text.find('{')
                json_end = response_text.rfind('}') + 1

                if json_start != -1 and json_end != -1:
                    json_str = response_text[json_start:json_end]
                    analysis = json.loads(json_str)
                else:
                    raise ValueError("No JSON found in response")

            except (json.JSONDecodeError, ValueError) as e:
                logger.error(f"Failed to parse JSON: {e}")
                raise AnalysisUnavailableError(
                    "Could not read the recommendation from the model. Please try again."
                ) from e

            formatted_sources = []
            for r in rag_results:
                chapter = (r.get("chapter") or "").strip()
                if chapter.lower() in ("investment principles", "n/a", "unknown"):
                    chapter = ""
                formatted_sources.append({
                    'book': r.get('book_name', 'Unknown'),
                    'chapter': chapter,
                    'page': r.get('page', 'N/A'),
                    'text_preview': r.get('text', '')[:300] + ('...' if len(r.get('text', '')) > 300 else ''),
                    'relevance_score': r.get('similarity', 0.5)
                })

            analysis['rag_context'] = {
                'sources': formatted_sources,
                'reasoning': f"Found {len(rag_results)} relevant investment principles from classic literature",
                'global_news': global_news[:5],
                'company_news': company_news[:5],
                'macro_brief': macro_brief,
                'global_news_source': global_source,
            }
            analysis['rag_api_failed'] = rag_api_failed
            analysis['rag_had_usable_sources'] = bool(formatted_sources)
            return analysis

        except AnalysisUnavailableError:
            raise
        except Exception as e:
            logger.error(f"Error in stock analysis: {e}")
            raise AnalysisUnavailableError(
                "Analysis could not be completed. Please try again in a moment."
            ) from e