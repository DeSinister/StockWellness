# Architecture fix plan (scoped)

**Goal:** Move completeness, correctness, relevance, groundedness toward ~4 without extra LLM calls or heavy scraping (README contract: 2 Claude calls, evidence pack, optional issuer search).

**Evidence over council scores:** `tests/test_publish_gate_fixtures.py`, `tests/test_investor_payload_scrub.py`.

## Pillar A — Investor payload + valuation lanes (groundedness + trust)

[Value](d3ab08c3-a9f7-493b-9634-44ebdf8dad09) (README-only, 8 recs): P/E claims must cite matching lane ID; recompute price÷EPS before prompt; single withhold before cache (value-3 partially done); EPS gap both directions; optional valuation preflight before Claude (0 extra calls). See `readme_council/value.json` `scope_guardrails`.

- [x] `scrub_withheld_analysis` / `sanitize_payload_for_gate` — memo, `valuation_basis`, snapshot targets
- [x] UI: do not repaint target range when `verdict_withheld`
- [x] Plain `change_the_call` fallback (no `yahoo.*` self-block)
- [x] `no_rating` teaching envelope + plain-English banner (blocked briefs)
- [x] Prose audit on all visible strings (claims, executive_summary, macro_view, …)
- [x] Fixture: full serialized blocked `/analyze` JSON (`tests/fixtures/publish_gate/blocked_analyze_response.json`)

## Pillar B — Quarterly catalog + earnings basis (correctness)

[Growth](72b2e3fa-9924-442d-b411-ab7ace446f86): expand `yahoo.q.*`, **growth_basis**, horizon tags on claims (later).

[Earnings quality](e793b241-35b3-4fea-a31c-8535b871cc96) (README-only): basis/period/provider on facts; comparison-aware citation; EPS gap = review flag + cited reconciliation; Finnhub quarter for beat/miss only.

- [x] `yahoo.eps_growth_0y` / `yahoo.eps_growth_1y` / `yahoo.eps_bridge` (server-computed)

- [x] True revenue YoY (same quarter prior year)
- [x] FCF = reported FCF or OCF − capex (not OCF labeled as FCF)
- [x] Investment-gains row priority (no “Other Income Expense” catch-all)
- [x] TTM gains/NI + per-share estimate; unknown → `degraded:pe_peg_unreliable_investment_gains_*`
- [x] Scale-aware citation for `$B` / million dollar facts (`citation_check`)
- [x] `yahoo.q.status` (ok / partial / unavailable) — [Ops/cash](e6310611-05b8-4d18-8cba-4216e56a6fa4) F1+F2
- [x] `cash_basis` + `growth_basis` on analysis (`grounded_fields`); `yahoo.q.fcf_margin_pct`, `capex_to_revenue_pct`, `fcf_ttm` in catalog
- [x] `sec.segment_revenue` explicit unavailable row (no EDGAR ingest — true segment data still deferred)

**Ops/runbook** ([Ops/cash](1d8d1cc7-6199-4485-8e5d-06968be975fc) README pass): cost/cache/abuse docs — `STOCKWELLNESS_DAILY_FRESH_CAP` + `/stats` daily usage.

## Pillar C — One macro/news surface (relevance)

[Macro](4c82505f-03e7-43fa-9cf8-5140b4229764) (README-only): canonical spine headline after filters; no `news.macro.*` on stub/cache; ladder = completeness predicate (≥1 filtered live headline); Tavily digest not in UI unless sentence-mapped to IDs; gate macro_view ↔ section IV ↔ cited IDs.

- [x] Macro recency: **7d** general tape; **Fed/FOMC rate decisions kept up to ~120d** (not dropped at 21d)
- [x] Canonical macro story drives `macro_view` + section IV primary line (filtered `macro_display_articles`; no `news.macro.*` when offline/stub)
- [x] `macro_brief` / memo draft not user-visible; server macro only (`rag_context` uses catalog tape, not memo draft)
- [x] Stub/cache: `macro.not_live` only — no assignable `news.macro.*`
- [x] Publish-gate or brief_quality: claim cites macro ID not in filtered set → block (`block:macro_citation_not_in_tape`)
- [x] COMPANY HEADLINES block in verdict prompt (material first)
- [x] Re-filter cached news on read (`news_bundle_refresh` on every bundle finalize)
- [ ] Fixtures: stub bundle, thin-Tavily fallthrough, macro_view/IV story match (see `readme_council/macro.json` `offline_tests`)

## Pillar D — Risk obligations ([Risk](a5efcaa0-e636-4068-bcee-a5769f022c97))

- [x] `company_news_status` + `block:company_news_unscreened` on stub/failed feed
- [x] Material-news rule: risk claim must cite matching `news.company.{i}`
- [x] `risk_obligations` object in pack + verdict prompt; pre_gate skip Claude when unscreened
- [x] `flagged_events` / material events list on withheld briefs (UI banner)

## Pillar E — Gate consumers (correctness + completeness)

- [x] UI + API `suppress_multiples_in_payload` (P/E, forward P/E, PEG hidden)
- [x] Material-news: ID + claim text must match headline event (same rule in D and E)
- [x] Server `valuation_view` / `price_action_view` templates (`utils/valuation_prose.py`)
- [x] Material-news rule: cite matching headline ID (duplicate tracked under D)

## Token / cost guardrails

| Keep | Avoid |
|------|--------|
| 2-call memo → verdict | 6–7 agent debate per `/analyze` |
| 0–1 Tavily issuer gap | 8–10 page scrape per run |
| yfinance + Finnhub + news ladder | Paid fundamentals vendor |
| Offline council on README only | RAG on full 10-K each run |

README council output: `scripts/readme_council/*.json` → merge with `scripts/merge_readme_council.py`.