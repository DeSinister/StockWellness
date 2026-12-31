# Agent council (offline evaluation — not production)

## Why not 6–7 debating agents on every `/analyze`?

Production path is optimized for **one grounded brief per ticker** with:

- Deterministic evidence + server-owned macro/triggers  
- Citation gate (ID + number match)  
- `brief_quality_warnings` (headline coverage, dropped claims, prose leaks)

A **multi-agent debate** adds 6–7× LLM cost, latency, and variance. It does **not** replace missing catalog facts (capex, segment revenue, adjusted EPS). Verifiers are right that **soundness and completeness** are not proven by `enforce_citations` alone.

Use a **council offline** when changing pipeline rules or before a release — not on the hot user path.

## Model diversity (required)

The 2025-12-30 synthesis used **seven reviewers on one model family** — scores and “consensus” are **design opinions**, not regression evidence. Prefer **`scripts/test_publish_gate_fixtures.py`** when gate behavior matters.

For the next council run (**Cursor models only** — no direct OpenAI/Anthropic API from scripts):

1. **Roster:** `scripts/council_personas.json` — each persona has a distinct **`cursor_model`** slug (Gemini, Grok, Claude, GPT, Muse, etc.).
2. **Manifest:** `python3 scripts/run_architecture_council.py --manifest` — table of `persona_id` → model → Task prompt.
3. **Briefing:** `python3 scripts/run_architecture_council.py --briefing-only` — attach to every Task (or `@README` + gate files).
4. **Spawn seven Tasks** in Cursor (`generalPurpose`); set the subagent **model** to that row’s `cursor_model`. Save JSON to `scripts/council_reviews/{persona_id}.json`.
5. **Merge:** `python3 scripts/merge_council_reviews.py`.

Every review JSON must include `cursor_model`. Fixtures (`test_publish_gate_fixtures.py`) override council scores for gates.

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