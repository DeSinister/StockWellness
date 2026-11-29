import anthropic
import os
import json
import logging
import requests
from typing import Dict, Any

from .news_api import NewsAPI
from .news_summarizer import NewsSummarizer
from .price_context import summarize_price_context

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
        """Search investment books using Lambda API. Returns (results, api_failed). api_failed=True means do not cache (e.g. 502)."""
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

    def get_stock_analysis(self, company_data, price_data, news_articles):
        """Get comprehensive stock analysis using Lambda-powered RAG"""
        try:
            if not self.client:
                return {
                    'recommendation': 'HOLD',
                    'confidence_score': 0,
                    'rationale': 'LLM client not available - Anthropic API key may be missing or invalid.',
                    'key_factors': [],
                    'risks': ['LLM analysis unavailable'],
                    'price_target': 'N/A',
                    'rag_context': {
                        'sources': [],
                        'reasoning': 'LLM client not initialized.',
                        'global_news': [],
                        'company_news': [],
                    },
                    'rag_api_failed': True,
                }

            global_news = []
            company_news = []
            macro_brief = ""
            global_source = "none"
            investment_themes = "investment principles risk management diversification"

            ticker = company_data.get('symbol', 'UNKNOWN')
            sector = company_data.get('sector', 'N/A')

            if self.news_api and self.news_summarizer:
                try:
                    bundle = self.news_api.fetch_news_bundle(ticker, sector=sector)
                    company_news = bundle.get('company_news', [])
                    global_news = bundle.get('global_news', [])
                    macro_brief = bundle.get('macro_brief', '')
                    global_source = bundle.get('global_source', 'none')

                    investment_themes = self.news_summarizer.summarize_investment_themes(
                        global_news,
                        company_articles=company_news,
                        macro_brief=macro_brief,
                    )
                    logger.info(
                        "News: %s company, %s global (%s); themes: '%s...'",
                        len(company_news),
                        len(global_news),
                        global_source,
                        investment_themes[:60],
                    )
                except Exception as e:
                    logger.error(f"Error getting news: {e}")

            rag_results, rag_api_failed = self.search_investment_books(investment_themes)

            book_context = ""
            if rag_results:
                book_context = "Relevant Investment Principles from Literature:\n\n"
                for i, result in enumerate(rag_results[:3], 1):
                    book_context += f"{i}. From '{result['book_name']}' (Page {result['page']}):\n"
                    book_context += f"   {result['text'][:400]}{'...' if len(result['text']) > 400 else ''}\n\n"
            else:
                book_context = "Investment literature context not available."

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
                - Street Recommendation: {company_data.get('recommendation', 'N/A')}
                - Analyst Target (mean): {company_data.get('target_mean_price', 'N/A')}
                - Analyst Target Range: {company_data.get('target_low_price', 'N/A')} - {company_data.get('target_high_price', 'N/A')}
                - Business Summary: {summary_snippet}

                PRICE CONTEXT (6 months):
                - {price_stats}

                NEWS & THEMES:
                - Investment themes (for literature search): {investment_themes}
                - Macro brief: {macro_brief or 'N/A'}
                - Relevant Investment Principles: {book_context}

                INSTRUCTIONS:
                - Provide a concise BUY, HOLD, or SELL recommendation.
                - Include a confidence score (0-100).
                - Weigh fundamentals, price action, Street targets, news, and investment principles.
                - List key success factors and risks.
                - Provide a 12-month price target or "N/A" if uncertain.
                - Return strictly in JSON format as below:

                {{
                    "recommendation": "BUY|HOLD|SELL",
                    "confidence_score": <number between 0-100>,
                    "rationale": "<detailed explanation>",
                    "key_factors": ["<factor 1>", "<factor 2>"],
                    "risks": ["<risk 1>", "<risk 2>"],
                    "price_target": "<12-month target or N/A>"
                }}
            """
            message = self.client.messages.create(
                model="claude-sonnet-4-5-20250929",
                max_tokens=2000,
                temperature=0.3,
                messages=[{"role": "user", "content": prompt}]
            )

            response_text = ""
            for content_block in message.content:
                if hasattr(content_block, 'text'):
                    response_text += content_block.text
                elif hasattr(content_block, 'content'):
                    response_text += str(content_block.content)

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
                analysis = {
                    'recommendation': 'HOLD',
                    'confidence_score': 50,
                    'rationale': f'Analysis completed but parsing failed: {response_text[:300]}...',
                    'key_factors': ['LLM analysis available'],
                    'risks': ['JSON parsing error'],
                    'price_target': 'N/A'
                }

            formatted_sources = []
            for r in rag_results[:3]:
                formatted_sources.append({
                    'book': r.get('book_name', 'Unknown'),
                    'chapter': 'Investment Principles',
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
            return analysis

        except Exception as e:
            logger.error(f"Error in stock analysis: {e}")
            return {
                'recommendation': 'HOLD',
                'confidence_score': 0,
                'rationale': f'Analysis failed: {str(e)}',
                'key_factors': [],
                'risks': ['Technical error'],
                'price_target': 'N/A',
                'rag_context': {
                    'sources': [],
                    'reasoning': 'Error occurred.',
                    'global_news': [],
                    'company_news': [],
                },
                'rag_api_failed': True,
            }