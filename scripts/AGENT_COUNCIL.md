# Agent council (offline evaluation — not production)

## Why not 6–7 debating agents on every `/analyze`?

Production path is optimized for **one grounded brief per ticker** with:

- Deterministic evidence + server-owned macro/triggers  
- Citation gate (ID + number match)  
- `brief_quality_warnings` (headline coverage, dropped claims, prose leaks)

A **multi-agent debate** adds 6–7× LLM cost, latency, and variance. It does **not** replace missing catalog facts (capex, segment revenue, adjusted EPS). Verifiers are right that **soundness and completeness** are not proven by `enforce_citations` alone.

Use a **council offline** when changing pipeline rules or before a release — not on the hot user path.

## What each “agent” critiques (same evidence pack, no new web search)

| Persona | Lens | Questions |
|---------|------|-----------|
| **Growth** | Revenue/EPS trajectory | Are forward vs GAAP bases labeled? Anything bullish missing from catalog only? |
| **Value** | Multiples & upside | P/E lanes consistent? Targets vs price math cited? |
| **Macro** | Rates & sector tape | Does macro_view match section IV? Macro risk cited? |
| **Risk / compliance** | Bear case | Company headlines → `news.company.*` risks? Legal/cyber in headlines but not claims? |
| **Earnings quality** | Surprises | Are `finnhub.earnings_surprise.*` reflected or dropped by citation gate? |
| **Ops / cash** | FCF & capex | Catalog gap acknowledged vs invented? |
| **Retail educator** | Clarity | Any internal tokens in UI prose? Triggers understandable? |

## Suggested run (manual or scripted)

1. `run_full_analysis("MSFT", use_cache=False)` (or golden tickers).  
2. Pass each persona **only** `evidence_pack.prompt_text`, `news` titles, and **final** `analysis` JSON.  
3. Each returns JSON: `{ "completeness", "correctness", "relevance", "groundedness": 1-5, "gaps": [] }`.  
4. Orchestrator merges gaps → backlog (catalog fields, filters, gates — not more prompts).

## Architecture guarantees vs what council checks

| Guarantee | Mechanism | Council checks |
|-----------|-----------|----------------|
| **Groundedness** | Catalog IDs + citation gate | Phantom numbers, wrong chips |
| **Relevance** | `macro_filters`, (future) company filter | Off-topic headlines |
| **Correctness** | Yahoo/Finnhub sources | Basis mismatches (GAAP vs adjusted) |
| **Completeness** | Partial — headline coverage warnings | Missing FCF, Azure, legal themes |

Completeness **requires richer evidence** (quarterly statements, segment lines) or explicit `brief_quality_warnings` — not more model opinions.