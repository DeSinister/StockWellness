import anthropic
import os
import logging
from typing import List, Dict, Any

from .claude_model import claude_messages_create, extract_message_text

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class NewsSummarizer:
    def __init__(self):
        self.api_key = os.getenv('ANTHROPIC_API_KEY')
        if not self.api_key or self.api_key == 'your_anthropic_api_key_here':
            logger.warning("ANTHROPIC_API_KEY not found - news summarizer will use fallback")
            self.client = None
        else:
            try:
                self.client = anthropic.Anthropic(api_key=self.api_key)
            except Exception as e:
                logger.error(f"Failed to initialize Anthropic client: {str(e)}")
                self.client = None
    
    def summarize_investment_themes(
        self,
        global_articles: List[Dict[str, Any]],
        company_articles: List[Dict[str, Any]] = None,
        macro_brief: str = "",
    ) -> str:
        """Derive investment-literature search themes from global + company news."""
        company_articles = company_articles or []
        combined = global_articles + company_articles
        if not combined and not macro_brief:
            return "investment principles risk management diversification"

        news_context = ""
        if macro_brief:
            news_context += f"Macro context:\n{macro_brief}\n\n"
        if global_articles:
            news_context += "Global / macro headlines:\n"
            for i, article in enumerate(global_articles[:4], 1):
                news_context += f"{i}. {article['title']}\n   {article.get('description', '')}\n"
            news_context += "\n"
        if company_articles:
            news_context += "Company-specific headlines:\n"
            for i, article in enumerate(company_articles[:4], 1):
                news_context += f"{i}. {article['title']}\n   {article.get('description', '')}\n"
            news_context += "\n"

        return self._summarize_from_context(news_context, combined)

    def summarize_market_impact(self, news_articles: List[Dict[str, Any]]) -> str:
        """Summarize how global news affects stock markets in generic terms."""
        if not news_articles:
            return "stable market conditions defensive investing risk management"
        news_context = "Recent Global News:\n\n"
        for i, article in enumerate(news_articles[:5], 1):
            news_context += f"{i}. {article['title']}\n"
            news_context += f"   {article['description']}\n\n"
        return self._summarize_from_context(news_context, news_articles)

    def _summarize_from_context(self, news_context: str, articles_for_fallback: List[Dict[str, Any]]) -> str:
        
        if not self.client:
            return self._get_fallback_summary(articles_for_fallback)

        try:
            prompt = f"""
Analyze the following news (global macro and company-specific when present) and identify investment themes.
Focus on patterns useful for equity analysis and for searching classic investment literature.

{news_context}

Provide a concise analysis in 2-3 sentences about:
1. Market conditions suggested (volatility, rates, geopolitical risk, sector themes)
2. Investment principles that apply (margin of safety, diversification, quality, etc.)
3. Factors relevant to the company and broader market

Return ONLY key investment themes as a short summary suitable for semantic book search.
"""
            
            response = claude_messages_create(
                self.client,
                max_tokens=512,
                system="You are a financial analyst who identifies general investment themes from current events.",
                messages=[{"role": "user", "content": prompt}],
                effort="low",
            )

            summary = extract_message_text(response).strip()
            if not summary:
                return self._get_fallback_summary(articles_for_fallback)

            logger.info(f"Generated market impact summary: {summary[:100]}...")
            return summary
            
        except Exception as e:
            logger.error(f"Error generating news summary: {e}")
            return self._get_fallback_summary(articles_for_fallback)
    
    @staticmethod
    def _finish_prose(text: str, max_len: int = 720) -> str:
        text = (text or "").strip()
        if not text:
            return ""
        if len(text) <= max_len:
            if text[-1] not in ".!?":
                return f"{text}."
            return text
        chunk = text[:max_len]
        for idx in range(len(chunk) - 1, 48, -1):
            if chunk[idx] in ".!?":
                return chunk[: idx + 1].strip()
        trimmed = chunk.rsplit(" ", 1)[0].strip()
        return f"{trimmed}." if trimmed else text[:max_len].strip() + "."

    def synthesize_macro_display_brief(
        self, global_articles: List[Dict[str, Any]], tavily_answer: str = ""
    ) -> str:
        """Coherent macro paragraph for Section IV (not book-search keywords)."""
        if not global_articles:
            return ""
        if not self.client:
            return self._finish_prose(tavily_answer or "")

        lines = []
        for i, article in enumerate(global_articles, 1):
            title = article.get("title") or ""
            desc = (article.get("description") or "")[:280]
            pub = article.get("published_at") or "date not listed"
            lines.append(f"{i}. [{pub}] {title}: {desc}")
        context = "\n".join(lines)
        prompt = f"""
Write 2-4 complete sentences summarizing the macro backdrop for this equity.
These headlines are already filtered for US rates, inflation, broad US markets, or the issuer sector.
Use only what they support. Do not add foreign-index stories, geopolitical history, or themes absent from the list.
If the list is thin, keep the summary short and neutral rather than padding.
End on a finished sentence. Do not use bullet points, semicolon chains, or em dashes.

Headlines:
{context}

Optional Tavily digest (may be partial; rewrite cleanly, same relevance rules):
{tavily_answer or "(none)"}
"""
        try:
            response = claude_messages_create(
                self.client,
                max_tokens=640,
                system=(
                    "You write clear investor-facing macro summaries from pre-filtered headlines only."
                ),
                messages=[{"role": "user", "content": prompt}],
                effort="low",
            )
            text = extract_message_text(response).strip()
            return self._finish_prose(text or tavily_answer or "")
        except Exception as exc:
            logger.error("Macro display brief failed: %s", exc)
            return self._finish_prose(tavily_answer or "")

    def _get_fallback_summary(self, news_articles: List[Dict[str, Any]]) -> str:
        """Provide fallback summary when LLM is not available"""
        
        keywords = []
        for article in news_articles:
            title_lower = article.get('title', '').lower()
            desc_lower = article.get('description', '').lower()
            text = f"{title_lower} {desc_lower}"
            
            if any(word in text for word in ['tension', 'war', 'conflict', 'dispute']):
                keywords.extend(['geopolitical risk', 'defensive investing', 'volatility management'])
            
            if any(word in text for word in ['trade', 'tariff', 'agreement', 'cooperation']):
                keywords.extend(['international trade', 'supply chain risk', 'global commerce'])
            
            if any(word in text for word in ['oil', 'energy', 'commodity']):
                keywords.extend(['commodity investing', 'inflation hedging', 'energy sector'])
            
            if any(word in text for word in ['economic', 'growth', 'recession']):
                keywords.extend(['economic cycles', 'market timing', 'recession preparation'])
        
        if not keywords:
            keywords = ['market uncertainty', 'risk management', 'diversification strategies']
        
        unique_keywords = list(set(keywords))
        summary = f"Current global events suggest focus on {' '.join(unique_keywords[:6])} when evaluating investment strategies."
        
        logger.info(f"Generated fallback summary with themes: {unique_keywords[:3]}")
        return summary