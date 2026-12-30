import anthropic
import os
import json
import logging
import requests
from typing import Any, Dict

from .news_api import NewsAPI
from .news_summarizer import NewsSummarizer
from .price_context import summarize_price_context
from .rag_filters import filter_rag_results, is_junk_book_chunk
from .display_format import sanitize_analysis_copy, strip_em_dashes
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
            if not global_news:
                macro_brief = ""
            if self.news_summarizer and global_news:
                try:
                    macro_brief = self.news_summarizer.synthesize_macro_display_brief(
                        global_news, macro_brief
                    )
                except Exception as e:
                    logger.error("Macro display synthesis failed: %s", e)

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
                global_news_block = self.news_api.format_news_for_llm(global_news)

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
- Provide BUY, HOLD, or SELL. Valuation metrics appear in a separate snapshot; do not repeat P/E, price, or market cap in prose.
- Do not use em dashes in any field. Use commas or short sentences instead.
- If no macro headlines were supplied, keep macro_view to one neutral sentence (no apology about weak coverage).
- When macro headlines are supplied, they are already relevance-filtered (US macro and sector). Tie macro_view only to those themes; do not import stories that are not in the bundle.
- Weigh fundamentals, price action, Street targets, news, macro, and book excerpts when present.
- key_factors: only supportive points (bull case); no risks or caveats here. Put negatives in risks.
- Do not invent a price target.
- If book excerpts are missing or irrelevant, say so briefly in literature_note; do not pretend books supported the call.
- Return strictly JSON:

{{
    "recommendation": "BUY|HOLD|SELL",
    "executive_summary": ["<sentence 1>", "<sentence 2>", "<sentence 3>"],
    "valuation_view": "<1-2 sentences on valuation vs Street, no repeated metrics>",
    "price_action_view": "<1-2 sentences on recent price trend>",
    "macro_view": "<1-2 sentences tying macro to this name>",
    "change_the_call": "<what would flip the recommendation>",
    "literature_note": "<how books informed the call, or honest gap>",
    "rationale": "<optional legacy paragraph; keep short if using blocks above>",
    "key_factors": ["<support 1>", "<support 2>"],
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
                    analysis = sanitize_analysis_copy(analysis)
                else:
                    raise ValueError("No JSON found in response")

            except (json.JSONDecodeError, ValueError) as e:
                logger.error(f"Failed to parse JSON: {e}")
                raise AnalysisUnavailableError(
                    "Could not read the recommendation from the model. Please try again."
                ) from e

            formatted_sources = []
            for r in rag_results:
                if is_junk_book_chunk(r.get("text")):
                    continue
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

            show_literature = bool(formatted_sources)
            analysis['rag_context'] = {
                'sources': formatted_sources if show_literature else [],
                'reasoning': (
                    f"Matched {len(formatted_sources)} investing-book excerpts"
                    if show_literature
                    else "No relevant book excerpts for this run"
                ),
                'global_news': global_news,
                'company_news': company_news[:5],
                'macro_brief': strip_em_dashes(macro_brief),
                'global_news_source': global_source,
                'literature_visible': show_literature,
            }
            analysis['rag_api_failed'] = rag_api_failed
            analysis['rag_had_usable_sources'] = show_literature
            return analysis

        except AnalysisUnavailableError:
            raise
        except Exception as e:
            logger.error(f"Error in stock analysis: {e}")
            raise AnalysisUnavailableError(
                "Analysis could not be completed. Please try again in a moment."
            ) from e