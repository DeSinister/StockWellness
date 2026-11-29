# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Flask (Jinja templates), static JS (`static/js/script.js`), `report-ui.css`, Plotly charts. Data: Yahoo Finance (`yfinance`), Finnhub + Tavily news, AWS Lambda/API Gateway book RAG, Anthropic Claude. Deploy target: Render (`PORT` env). Local dev: `PORT=5055 FLASK_DEBUG=true ./stockwellness_env/bin/python app.py`.

## Users

**Primary:** recruiters and hiring managers evaluating Nishq Desai’s ML / applied-science portfolio.

**Secondary:** curious visitors who enter one ticker to see how multi-source research is stitched together—not professional traders or registered advice seekers.

**Situation:** Short session (~2–5 minutes), often on laptop, judging whether the author can ship a credible, explainable data product.

## Product Purpose

Produce one **scrollable equity research demo** per ticker: fundamentals, company news, macro context, book excerpts, and a labeled BUY/HOLD/SELL synthesis with cited sources.

**Success:** A reviewer quickly understands *what runs*, *what data backs each section*, and *that claims are demo-only*—without wading through marketing chrome.

## Positioning

Truthfully combines **live APIs + semantic book search + LLM synthesis** in one report with named sources per block—a neighboring “single-score stock AI” could not copy without the same pipeline transparency.

## Operating Context

- **Home (`/`):** enter ticker → POST `/analyze` → inline report sections.
- **About (`/about`):** creator, architecture diagram, pipeline story (UI not yet aligned with report world).
- **Env:** `ANTHROPIC_API_KEY`, `FINNHUB_API_KEY`, `TAVILY_API_KEY`, news fallbacks; RAG via `STOCKWELLNESS_SEMANTIC_API_URL` (Lambda).
- **Cold paths:** first RAG call may take 30–90s+; loading copy must state that.

## Capabilities and Constraints

| Capability | Constraint |
|------------|------------|
| Fundamentals + 6mo chart | Yahoo; may lag or fail for illiquid tickers |
| Company news | Finnhub |
| Macro brief + articles | Tavily (+ fallbacks) |
| Book passages | 6-book corpus via Lambda RAG; quality varies (encoding/hits) |
| Recommendation | Claude; educational only—not investment advice |
| Cache | Server-side cache; `/clear-cache` exists |

**Terminology:** “Run report” (not “investment story”); sections: Verdict, Breakdown, Company news, Macro, Book excerpts, References.

**Undecided:** Whether About is folded into report chrome or kept as a separate portfolio page.

## Brand Commitments

- Name: **StockWellness**
- Voice: direct, source-cited, no “enterprise-grade” or guaranteed-return language
- Disclaimer: research demo, not financial advice, visible near verdict
- Creator attribution in footer (hiring CTA)

## Evidence on Hand

- Architecture image: `static/images/stock_wellness_architecture.png`
- About page: workflow steps, creator bio (do not invent employers, metrics, or testimonials)
- Critique snapshots: `.impeccable/critique/`
- **Absent:** real AUM, client logos, audited performance—must not fabricate

## Product Principles

1. **One job per screen:** analyze a ticker; everything else supports that report.
2. **Show the receipts:** every block maps to a named data source.
3. **Honest latency:** loading states describe pipeline steps and cold-start delay.
4. **Credibility over hype:** calm finance/report aesthetics, not generic AI SaaS.
5. **Portfolio clarity:** optimize for reviewer comprehension of engineering choices.

## Accessibility & Inclusion

- Target WCAG AA contrast on report surfaces (`report-ui.css`).
- Sensible heading order on home report flow.
- Loading and error states readable without relying on color alone (verdict uses text + badge class).