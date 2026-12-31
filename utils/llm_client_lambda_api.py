import json
import logging
import os
import re
from typing import Any, Dict, List, Optional, Tuple

import anthropic
import requests

from .citation_check import enforce_citations
from .grounded_fields import apply_grounded_fields
from .brief_quality import attach_brief_quality
from .publish_gate import apply_publish_gate, scrub_withheld_analysis
from .risk_obligations import (
    build_risk_obligations,
    flagged_events_for_ui,
    obligations_prompt_lines,
)
from .valuation_prose import apply_server_valuation_prose
from .executive_sync import attach_recommendation_tie_back, harmonize_executive_summary
from .fallback_facts import attach_fallback_facts, build_fallback_facts
from .claude_model import AnalysisUnavailableError, claude_messages_create, extract_message_text
from .cost_trace import CostTrace, estimate_prompt_tokens
from .display_format import sanitize_analysis_copy, strip_em_dashes
from .news_api import NewsAPI
from .parse_llm_json import parse_llm_json
from .rag_filters import filter_rag_results, is_junk_book_chunk

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class LambdaAPILLMClient:
    def __init__(self):
        self.api_key = os.getenv("ANTHROPIC_API_KEY")
        if not self.api_key or self.api_key == "your_anthropic_api_key_here":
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
        except Exception as e:
            logger.error(f"Failed to initialize news API: {e}")
            self.news_api = None

    def search_investment_books(self, query: str) -> Tuple[List[Dict], bool]:
        try:
            response = requests.post(
                self.lambda_api_endpoint,
                json={"query": query},
                headers={"Content-Type": "application/json"},
                timeout=90,
            )
            if response.status_code == 200:
                data = response.json()
                return data.get("results", []), False
            logger.error("Lambda API error: %s - %s", response.status_code, response.text)
            return [], True
        except Exception as e:
            logger.error("Error calling Lambda API: %s", e)
            return [], True

    def _format_news_block(
        self, articles: List[Dict], *, limit: int, desc_max: int
    ) -> str:
        if not self.news_api:
            return "No recent news articles found."
        articles = (articles or [])[:limit]
        try:
            return self.news_api.format_news_for_llm(
                articles, limit=limit, desc_max=desc_max
            )
        except TypeError:
            return self.news_api.format_news_for_llm(articles)

    def _call_json_model(
        self,
        *,
        stage: str,
        prompt: str,
        trace: CostTrace,
        max_tokens: int,
        effort: str,
        system: str | None = None,
        use_thinking: bool | None = None,
    ) -> Dict[str, Any]:
        if use_thinking is None:
            use_thinking = False
        message = claude_messages_create(
            self.client,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            effort=effort,
            use_thinking=use_thinking,
        )
        trace.record_claude(stage, message, max_tokens=max_tokens)
        text = extract_message_text(message)
        try:
            return parse_llm_json(text, context=stage)
        except ValueError as err:
            snippet = (text or "")[:1200].replace("\n", "\\n")
            logger.warning(
                "%s parse failed (%s); response_len=%s snippet=%r; retrying JSON-only",
                stage,
                err,
                len(text or ""),
                snippet,
                exc_info=True,
            )
            retry = claude_messages_create(
                self.client,
                max_tokens=max_tokens,
                system=(
                    "You output exactly one JSON object. "
                    "No markdown fences, no comments, no trailing commas, valid JSON only."
                ),
                messages=[{"role": "user", "content": prompt}],
                effort=effort,
                use_thinking=use_thinking,
            )
            trace.record_claude(f"{stage}_retry", retry, max_tokens=max_tokens)
            return parse_llm_json(extract_message_text(retry), context=f"{stage}_retry")

    def _issuer_gap_search(
        self,
        evidence_pack: Dict[str, Any],
        company_data: Dict[str, Any],
        trace: CostTrace,
    ) -> List[Dict]:
        if not self.news_api:
            return []
        gaps = evidence_pack.get("gaps") or {}
        ticker = company_data.get("symbol", "")
        name = company_data.get("name", "")
        kind = None
        if gaps.get("guidance"):
            kind = "guidance"
        elif gaps.get("buyback"):
            kind = "buyback"
        if not kind:
            return []
        trace.tavily_calls += 1
        trace.issuer_search_triggered = True
        return self.news_api.search_issuer_gap(ticker, name, kind)

    def _run_research_memo(
        self,
        evidence_pack: Dict[str, Any],
        news_bundle: Dict[str, Any],
        issuer_hits: List[Dict],
        trace: CostTrace,
    ) -> Dict[str, Any]:
        company_news = news_bundle.get("company_news") or []
        display_macro = evidence_pack.get("macro_display_articles") or news_bundle.get(
            "global_news"
        ) or []
        macro_brief = (
            evidence_pack.get("macro_brief_raw") or ""
            if evidence_pack.get("macro_headlines_citable")
            else ""
        )

        company_block = "No company headlines."
        macro_block = "No macro headlines."
        if self.news_api:
            company_block = self._format_news_block(company_news, limit=3, desc_max=160)
            macro_block = self._format_news_block(display_macro, limit=2, desc_max=160)

        web_block = ""
        if issuer_hits:
            web_block = "ISSUER WEB GAP-FILL:\n"
            for hit in issuer_hits:
                web_block += (
                    f"- [{hit.get('evidence_id')}] {hit.get('title')}: "
                    f"{hit.get('description')}\n"
                )

        prompt = f"""
You are an equity research assistant. Read the evidence catalog and headlines.
Write a structured research memo in JSON. Do NOT output BUY, HOLD, or SELL.

{evidence_pack.get("prompt_text", "")}

COMPANY NEWS:
{company_block}

MACRO HEADLINES:
{macro_block}

MACRO DIGEST (may be partial):
{macro_brief[:500] if macro_brief else "(none)"}

{web_block}

Return strictly JSON:
{{
  "observations": [
    {{"id": "obs.valuation", "text": "...", "evidence_ids": ["yahoo.forward_pe", "yahoo.forward_pe_context"]}},
    {{"id": "obs.growth", "text": "forward vs trailing EPS growth context", "evidence_ids": ["yahoo.forward_eps", "yahoo.eps_yoy"]}},
    {{"id": "obs.quality", "text": "...", "evidence_ids": ["finnhub.earnings_surprise.0"]}},
    {{"id": "obs.trend", "text": "...", "evidence_ids": ["trend.summary"]}},
    {{"id": "obs.macro", "text": "...", "evidence_ids": ["news.macro.0"]}},
    {{"id": "obs.risk", "text": "headline or legal risk", "evidence_ids": ["news.company.0"]}},
    {{"id": "obs.catalyst", "text": "...", "evidence_ids": []}}
  ],
  "book_queries": [
    "<short semantic query for valuation/margin of safety>",
    "<short query for quality/moat or risk>"
  ],
  "macro_view_draft": "<1-2 sentences using only supplied macro/headlines>"
}}

Rules:
- Every observation must list evidence_ids that exist in the catalog above (empty only for obs.catalyst when truly unknown).
- Earnings quality uses finnhub beat/miss lines only, not guesswork.
- obs.macro must cite news.macro.* when any macro headline is present; note macro.not_live if cached/offline.
- obs.risk must cite news.company.* when company headlines mention regulation, margins, costs, or legal themes.
- Do not invent numbers, guidance, or products.
- book_queries: at most 2 strings, under 120 chars each.
- Trend observations are historical context, not forecasts.
- Do not use em dashes.
"""
        trace.prompt_tokens_est += estimate_prompt_tokens(prompt)
        memo = self._call_json_model(
            stage="research",
            prompt=prompt,
            trace=trace,
            max_tokens=2048,
            effort="low",
        )
        if not isinstance(memo.get("observations"), list):
            memo["observations"] = []
        queries = memo.get("book_queries") or []
        memo["book_queries"] = [str(q).strip() for q in queries if str(q).strip()][:2]
        return memo

    def _fetch_matched_books(
        self,
        queries: List[str],
        trace: CostTrace,
    ) -> Tuple[List[Dict], bool]:
        merged: List[Dict] = []
        api_failed = False
        for q in queries[:2]:
            raw, failed = self.search_investment_books(q)
            trace.lambda_calls += 1
            trace.rag_candidates += len(raw or [])
            api_failed = api_failed or failed
            for row in raw or []:
                row = dict(row)
                row["query_used"] = q
                merged.append(row)
        filtered = filter_rag_results(merged, limit=2)
        trace.rag_kept = len(filtered)
        out = []
        for i, row in enumerate(filtered):
            text = (row.get("text") or "")[:280]
            if is_junk_book_chunk(text):
                continue
            book = row.get("book_name") or "Unknown"
            page = row.get("page", "N/A")
            slug = re.sub(r"[^a-z0-9]+", "_", book.lower())[:40].strip("_")
            out.append(
                {
                    **row,
                    "text": text,
                    "evidence_id": f"book.{slug}.p{page}",
                    "matched": True,
                }
            )
        trace.rag_matched = len(out)
        return out, api_failed

    def _run_verdict(
        self,
        company_data: Dict[str, Any],
        evidence_pack: Dict[str, Any],
        research_memo: Dict[str, Any],
        book_rows: List[Dict],
        issuer_hits: List[Dict],
        news_bundle: Dict[str, Any],
        trace: CostTrace,
    ) -> Dict[str, Any]:
        book_context = "No matched book excerpts."
        if book_rows:
            lines = []
            for i, row in enumerate(book_rows, 1):
                lines.append(
                    f"{i}. [{row.get('evidence_id')}] From '{row.get('book_name')}' "
                    f"(p.{row.get('page')}): {row.get('text')}"
                )
            book_context = "\n".join(lines)

        web_lines = ""
        for hit in issuer_hits:
            web_lines += f"- [{hit.get('evidence_id')}] {hit.get('title')}: {hit.get('description')}\n"

        display_macro = evidence_pack.get("macro_display_articles") or []
        company_headline_block = "COMPANY HEADLINES (material items first):\n"
        company_news = news_bundle.get("company_news") or []
        if company_news:
            for i, art in enumerate(company_news[:5]):
                company_headline_block += (
                    f"- [news.company.{i}] {art.get('title', '')}: "
                    f"{(art.get('description') or '')[:160]}\n"
                )
        else:
            company_headline_block += "(none in this run)\n"

        macro_headline_block = "MACRO HEADLINES (section IV):\n"
        if display_macro and evidence_pack.get("macro_headlines_citable"):
            for i, art in enumerate(display_macro[:3]):
                macro_headline_block += (
                    f"- [news.macro.{i}] {art.get('title', '')}: "
                    f"{(art.get('description') or '')[:160]}\n"
                )
        else:
            macro_headline_block += "(none citable this run — use macro.not_live; do not cite news.macro.*)\n"

        obligations = build_risk_obligations(
            news_bundle=news_bundle, evidence_pack=evidence_pack
        )
        obligations_block = obligations_prompt_lines(obligations)

        prompt = f"""
You are a professional stock analyst. Using ONLY the research memo, evidence, books, and headlines below,
provide BUY, HOLD, or SELL in JSON.

COMPANY: {company_data.get("name")} ({company_data.get("symbol")})

RESEARCH MEMO:
{json.dumps(research_memo, separators=(',', ':'))[:2400]}

BOOK EXCERPTS (principles only, not price forecasts):
{book_context}

ISSUER WEB HITS:
{web_lines or "(none)"}

{company_headline_block}

{macro_headline_block}

{obligations_block}

EVIDENCE REMINDER (cite ids in claims):
{evidence_pack.get("prompt_text", "")[:2200]}

INSTRUCTIONS:
- Recommendation must follow the memo and cited evidence, not book excerpts alone.
- claims: REQUIRED at least 5 items (2 driver, 3 risk), each with non-empty evidence_ids from the catalog.
- Share price and upside MUST cite yahoo.current_price and/or yahoo.target_upside_pct when mentioned.
- Forward P/E: cite yahoo.forward_pe, yahoo.forward_eps (+1y), yahoo.eps_current_year, yahoo.pe_current_year, yahoo.forward_pe_context.
- GAAP statement EPS YoY (yahoo.eps_yoy) may exceed adjusted EPS; note GAAP basis when citing it.
- PEG commentary MUST cite yahoo.peg and yahoo.peg_context (growth basis).
- EV/EBITDA or P/B "elevated" language MUST include the numeric multiple and cite yahoo.ev_ebitda or yahoo.price_to_book.
- Earnings beats/misses ONLY from finnhub.earnings_surprise.* catalog lines (actual vs est).
- Treat Finnhub "inline" quarters as in-line, not a miss; do not call results "mixed" unless at least one clear beat and one clear miss.
- If MACRO HEADLINES above are non-empty, include exactly one risk claim citing news.macro.0 (or .1).
- If company headlines mention legal, margins, memory, or costs, one risk claim must cite news.company.*.
- recommendation_rationale: 2–4 sentences. State BUY/HOLD/SELL and explain how valuation, price action, macro/headlines,
  and the balance of driver vs risk claims fit together over a 6–18 month owner horizon. Interpret; do not recite EPS tables or claim text verbatim.
- executive_summary: up to 3 short bullets (6–18 month horizon). Add angles not repeated in recommendation_rationale
  (valuation, price action, macro). Do not restate driver/risk claim text verbatim.
- review_triggers: exactly three objects with metric_id (yahoo.eps_current_year | yahoo.forward_eps | yahoo.current_price | yahoo.q.fcf | yahoo.q.capex),
  operator (lt|lte|gt|gte), value (number), stance (HOLD|SELL|BUY). Include at least one SELL stance when recommendation is BUY, and a cash-flow trigger (yahoo.q.fcf or yahoo.q.capex) when capex/FCF appear in risks.
- claims: never paste catalog ids (yahoo.*) inside claim text; ids belong only in evidence_ids.
- change_the_call: leave empty string (filled from review_triggers when valid).
- key_factors and risks: leave empty arrays (claims are source of truth).
- Do not invent a price target. Do not repeat P/E in prose.
- literature_note: empty string when no book excerpts were used.
- Do not use em dashes.

Return strictly JSON:
{{
  "recommendation": "BUY|HOLD|SELL",
  "recommendation_rationale": "...",
  "executive_summary": ["...", "...", "..."],
  "valuation_view": "...",
  "price_action_view": "...",
  "change_the_call": "",
  "review_triggers": [
    {{"stance": "HOLD", "metric_id": "yahoo.eps_current_year", "operator": "lt", "value": 19.0}},
    {{"stance": "HOLD", "metric_id": "yahoo.current_price", "operator": "gt", "value": 560}}
  ],
  "literature_note": "...",
  "rationale": "",
  "claims": [
    {{"text": "...", "role": "driver", "evidence_ids": ["yahoo.forward_pe"]}},
    {{"text": "...", "role": "risk", "evidence_ids": ["trend.summary"]}}
  ],
  "key_factors": [],
  "risks": []
}}
"""
        trace.prompt_tokens_est += estimate_prompt_tokens(prompt)
        verdict_thinking = os.getenv("STOCKWELLNESS_VERDICT_THINKING", "1").strip().lower() not in (
            "0",
            "false",
            "no",
        )
        analysis = self._call_json_model(
            stage="verdict",
            prompt=prompt,
            trace=trace,
            max_tokens=3072,
            effort="medium",
            use_thinking=verdict_thinking,
            system=(
                "Reason step by step internally if needed, then output exactly one JSON object "
                "matching the schema in the user message. No markdown outside the JSON."
            ),
        )
        return sanitize_analysis_copy(analysis)

    def get_stock_analysis(
        self,
        company_data: Dict[str, Any],
        price_data,
        news_bundle: Dict[str, Any],
        evidence_pack: Dict[str, Any],
        cost_trace: Optional[CostTrace] = None,
    ):
        if not self.client:
            raise AnalysisUnavailableError(
                "Analysis is temporarily unavailable. Check that ANTHROPIC_API_KEY is configured."
            )

        trace = cost_trace or CostTrace()
        news_bundle = news_bundle or {}

        try:
            issuer_hits = self._issuer_gap_search(evidence_pack, company_data, trace)
            evidence_pack["issuer_web_hits"] = issuer_hits
            trace.issuer_search_kept = len(issuer_hits)
            for hit in issuer_hits:
                evidence_pack.setdefault("catalog", []).append(
                    {
                        "id": hit.get("evidence_id"),
                        "label": "Issuer web",
                        "value": hit.get("title"),
                        "available": True,
                    }
                )

            research_memo = self._run_research_memo(
                evidence_pack, news_bundle, issuer_hits, trace
            )
            book_queries = research_memo.get("book_queries") or []
            evidence_pack["book_queries_attempted"] = len(book_queries)
            trace.book_rag_attempted = bool(book_queries)
            book_rows, rag_api_failed = self._fetch_matched_books(book_queries, trace)
            evidence_pack["book_sources"] = book_rows
            trace.book_rag_matched = bool(book_rows)

            analysis = self._run_verdict(
                company_data,
                evidence_pack,
                research_memo,
                book_rows,
                issuer_hits,
                news_bundle,
                trace,
            )

            trace.evidence_present = evidence_pack.get("evidence_present", 0)
            trace.evidence_expected = evidence_pack.get("evidence_expected", 0)
            claims_before = len(analysis.get("claims") or [])
            analysis, coverage = enforce_citations(
                analysis, evidence_pack, research_memo=research_memo
            )
            analysis = attach_fallback_facts(analysis, evidence_pack)
            trace.citation_coverage = coverage
            drops = analysis.get("citation_drop_log") or []
            if drops:
                logger.info(
                    "Citation gate dropped %s claims: %s",
                    len(drops),
                    [d.get("reason") for d in drops[:8]],
                )
            analysis = apply_grounded_fields(
                analysis,
                news_bundle=news_bundle,
                evidence_pack=evidence_pack,
                company_data=company_data,
            )
            analysis = apply_server_valuation_prose(
                analysis,
                evidence_pack=evidence_pack,
                company_data=company_data,
            )
            analysis = attach_brief_quality(
                analysis,
                news_bundle=news_bundle,
                evidence_pack=evidence_pack,
                claims_before=claims_before,
            )
            analysis = harmonize_executive_summary(analysis)
            analysis = attach_recommendation_tie_back(
                analysis,
                symbol=str(company_data.get("symbol") or ""),
            )
            flagged = flagged_events_for_ui(news_bundle)
            analysis, brief_status = apply_publish_gate(
                analysis,
                citation_coverage=coverage,
                claims_before=claims_before,
                flagged_events=flagged or None,
            )
            if brief_status == "blocked":
                analysis["fallback_facts"] = build_fallback_facts(evidence_pack)
            trace.brief_quality_warnings = analysis.get("brief_quality_warnings") or []
            trace.brief_status = brief_status

            formatted_sources = []
            for r in book_rows:
                formatted_sources.append(
                    {
                        "book": r.get("book_name", "Unknown"),
                        "chapter": "",
                        "page": r.get("page", "N/A"),
                        "text_preview": r.get("text", ""),
                        "relevance_score": r.get("similarity", 0.5),
                        "evidence_id": r.get("evidence_id"),
                    }
                )

            show_literature = bool(formatted_sources)
            macro_brief = ""
            if evidence_pack.get("macro_headlines_citable"):
                macro_brief = (evidence_pack.get("macro_brief_raw") or "")[:400]
            company_news = news_bundle.get("company_news") or []
            global_news = evidence_pack.get("macro_display_articles") or []

            analysis["research_memo"] = research_memo
            analysis["cost_trace"] = trace.to_dict()
            analysis["rag_context"] = {
                "sources": formatted_sources if show_literature else [],
                "reasoning": (
                    f"Matched {len(formatted_sources)} book excerpts to memo observations"
                    if show_literature
                    else "No relevant book excerpts for this run"
                ),
                "global_news": global_news[:5],
                "company_news": company_news[:5],
                "issuer_web_hits": issuer_hits,
                "macro_brief": strip_em_dashes(macro_brief),
                "global_news_source": evidence_pack.get("global_news_source", "none"),
                "literature_visible": show_literature,
            }
            analysis["rag_api_failed"] = rag_api_failed
            analysis["rag_had_usable_sources"] = show_literature
            analysis["evidence_pack_summary"] = {
                "present": trace.evidence_present,
                "expected": trace.evidence_expected,
            }
            return scrub_withheld_analysis(analysis)

        except AnalysisUnavailableError:
            raise
        except (json.JSONDecodeError, ValueError) as e:
            logger.error("Grounded pipeline parse error: %s", e, exc_info=True)
            raise AnalysisUnavailableError(
                "Could not read the recommendation from the model. Please try again."
            ) from e
        except Exception as e:
            logger.error("Error in stock analysis: %s", e, exc_info=True)
            raise AnalysisUnavailableError(
                "Analysis could not be completed. Please try again in a moment."
            ) from e