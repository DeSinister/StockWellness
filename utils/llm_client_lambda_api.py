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
from .rag_filters import is_junk_book_chunk, select_book_excerpts

BOOK_QUERY_MAX = 8
BOOK_EXCERPT_MAX = 3
_FALLBACK_BOOK_QUERIES = (
    "margin of safety intrinsic value price vs business value",
    "durable competitive advantage quality business moat",
    "portfolio risk diversification downside protection",
    "long term investing patience market psychology discipline",
    "earnings growth reinvestment return on capital compounding",
    "valuation multiples price earnings free cash flow yield",
    "balance sheet leverage debt liquidity financial distress",
    "market efficiency indexing low cost funds fees active management",
)


def expand_book_queries(model_queries: List[str]) -> List[str]:
    """Merge model queries with diversified fallbacks up to BOOK_QUERY_MAX."""
    out: List[str] = []
    seen: set[str] = set()
    for raw in list(model_queries or []) + list(_FALLBACK_BOOK_QUERIES):
        q = str(raw or "").strip()
        if not q:
            continue
        key = q.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(q[:120])
        if len(out) >= BOOK_QUERY_MAX:
            break
    return out

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def verdict_evidence_catalog_text(evidence_pack: Dict[str, Any]) -> str:
    """Full catalog prompt for verdict; optional cap via env (0 = no cap)."""
    text = str(evidence_pack.get("prompt_text") or "").strip()
    if not text:
        return "(empty evidence catalog)"
    cap_raw = os.getenv("STOCKWELLNESS_VERDICT_CATALOG_MAX_CHARS", "0").strip()
    try:
        cap = int(cap_raw)
    except ValueError:
        cap = 0
    if cap > 0 and len(text) > cap:
        logger.warning(
            "Verdict evidence catalog truncated at %s chars (full length %s)",
            cap,
            len(text),
        )
        return (
            text[:cap]
            + "\n...(catalog truncated; set STOCKWELLNESS_VERDICT_CATALOG_MAX_CHARS=0 for full)"
        )
    return text


def format_book_queries_block(book_queries: List[str]) -> str:
    if not book_queries:
        return "BOOK SEARCH QUERIES: (none; literature section may be empty)"
    lines = [
        "BOOK SEARCH QUERIES (RAG only — not a thesis; verdict must use EVIDENCE CATALOG):"
    ]
    for i, q in enumerate(book_queries[:BOOK_QUERY_MAX], 1):
        lines.append(f"{i}. {q}")
    return "\n".join(lines)


def _compact_book_rag_theme_lines(
    evidence_pack: Dict[str, Any],
    company_data: Dict[str, Any],
) -> str:
    """Minimal facts to phrase semantic book queries (not the verdict catalog)."""
    want = (
        "yahoo.forward_pe",
        "trend.summary",
        "yahoo.q.fcf",
        "yahoo.q.capex",
        "yahoo.eps_growth_1y",
    )
    by_id = {
        str(r.get("id")): r
        for r in (evidence_pack.get("catalog") or [])
        if r.get("id")
    }
    lines = [
        f"Ticker: {company_data.get('symbol')} — {company_data.get('name')}",
        f"Sector: {company_data.get('sector', 'n/a')}",
    ]
    for eid in want:
        row = by_id.get(eid)
        if row and row.get("value") not in (None, "", "N/A"):
            lines.append(f"- [{eid}] {row.get('value')}")
    return "\n".join(lines)


def build_verdict_user_prompt(
    *,
    company_data: Dict[str, Any],
    evidence_pack: Dict[str, Any],
    book_queries: List[str],
    book_context: str,
    web_lines: str,
    company_headline_block: str,
    macro_headline_block: str,
    obligations_block: str,
    anchor_block: str,
) -> str:
    catalog_block = verdict_evidence_catalog_text(evidence_pack)
    book_header = format_book_queries_block(book_queries)
    return f"""
You are a professional stock analyst. Using the evidence catalog, headlines, and book excerpts below,
provide BUY, HOLD, or SELL in JSON.

COMPANY: {company_data.get("name")} ({company_data.get("symbol")})

{anchor_block}

{book_header}

BOOK EXCERPTS (principles only, not price forecasts):
{book_context}

ISSUER WEB HITS:
{web_lines or "(none)"}

{company_headline_block}

{macro_headline_block}

{obligations_block}

EVIDENCE CATALOG (cite evidence_ids in claims — authoritative; use all relevant lines):
{catalog_block}

INSTRUCTIONS:
- Base recommendation, claims, and review_triggers on the EVIDENCE CATALOG and headlines, not book excerpts alone.
- Never claim price history or cash flow were omitted when ANCHOR FACTS or the catalog include tape or FCF lines.
- Do not describe EPS growth as accelerating or slowing when comparing GAAP statement YoY (yahoo.eps_yoy) with consensus forward growth; state next-year consensus growth (yahoo.eps_growth_1y) on its own.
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
  operator (lt|lte|gt|gte), value (number), stance (HOLD|SELL|BUY). Values must match numbers in the catalog. Include at least one SELL stance when recommendation is BUY, and a cash-flow trigger (yahoo.q.fcf or yahoo.q.capex) when capex/FCF appear in risks.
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
        company_data: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Book RAG only: semantic queries for Lambda search (not a thesis for verdict)."""
        company_news = news_bundle.get("company_news") or []
        display_macro = evidence_pack.get("macro_display_articles") or news_bundle.get(
            "global_news"
        ) or []

        company_block = "No company headlines."
        macro_block = "No macro headlines."
        if self.news_api:
            company_block = self._format_news_block(company_news, limit=3, desc_max=160)
            macro_block = self._format_news_block(display_macro, limit=2, desc_max=160)

        theme_lines = _compact_book_rag_theme_lines(evidence_pack, company_data)

        prompt = f"""
You plan investing-book searches for an equity brief. Do NOT output BUY, HOLD, or SELL.
Do NOT write a research memo or observations — only book search queries.

{theme_lines}

COMPANY NEWS:
{company_block}

MACRO HEADLINES:
{macro_block}

Return strictly JSON:
{{
  "book_queries": [
    "<valuation / margin of safety / price vs fundamentals>",
    "<business quality, moat, or competitive advantage>",
    "<risk, diversification, or downside protection>",
    "<long-term mindset, market psychology, or patience>",
    "<earnings, growth, reinvestment, or return on capital>",
    "<multiples, cash flow, dividends, or shareholder returns>",
    "<balance sheet, leverage, liquidity, or distress>",
    "<indexing, fees, active vs passive, or market efficiency>"
  ]
}}

Rules:
- book_queries: 6–8 distinct strings, each under 120 characters, in English.
- Cover different angles (valuation, quality, risk, behavior, growth, capital structure, passive investing); not ticker price targets.
- Use themes from headlines and the fact lines above; do not invent numbers.
- Do not use em dashes.
"""
        trace.prompt_tokens_est += estimate_prompt_tokens(prompt)
        memo = self._call_json_model(
            stage="research",
            prompt=prompt,
            trace=trace,
            max_tokens=768,
            effort="low",
        )
        queries = memo.get("book_queries") or []
        cleaned = expand_book_queries(
            [str(q).strip() for q in queries if str(q).strip()]
        )
        return {
            "purpose": "book_rag_only",
            "book_queries": cleaned,
            "observations": [],
        }

    def _fetch_matched_books(
        self,
        queries: List[str],
        trace: CostTrace,
    ) -> Tuple[List[Dict], bool]:
        run_queries = expand_book_queries(queries)
        merged: List[Dict] = []
        api_failed = False
        for q in run_queries:
            raw, failed = self.search_investment_books(q)
            trace.lambda_calls += 1
            trace.rag_candidates += len(raw or [])
            api_failed = api_failed or failed
            for row in raw or []:
                row = dict(row)
                row["query_used"] = q
                merged.append(row)
        pool = max(BOOK_EXCERPT_MAX * 4, BOOK_QUERY_MAX * 2)
        filtered = select_book_excerpts(
            merged, excerpt_limit=BOOK_EXCERPT_MAX, pool_limit=pool
        )
        trace.rag_kept = len(filtered)
        out = []
        for i, row in enumerate(filtered):
            book = row.get("book_name") or row.get("book") or "Unknown"
            text = (row.get("text") or "")[:280]
            if is_junk_book_chunk(text, book_name=book):
                continue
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
        book_queries: List[str],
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
        from .data_consistency import compact_verdict_anchors

        anchor_block = compact_verdict_anchors(evidence_pack)

        prompt = build_verdict_user_prompt(
            company_data=company_data,
            evidence_pack=evidence_pack,
            book_queries=book_queries,
            book_context=book_context,
            web_lines=web_lines,
            company_headline_block=company_headline_block,
            macro_headline_block=macro_headline_block,
            obligations_block=obligations_block,
            anchor_block=anchor_block,
        )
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
                evidence_pack, news_bundle, issuer_hits, trace, company_data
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
                book_queries,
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
                evidence_pack=evidence_pack,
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
                    f"Matched {len(formatted_sources)} book excerpts from search queries"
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