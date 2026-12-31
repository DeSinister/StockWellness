# StockWellness

One ticker → one **grounded equity brief**: a numbered **evidence catalog**, optional book excerpts, and usually a **BUY / HOLD / SELL** with cited thesis claims — or **No rating** when publish checks fail (not the same as HOLD). Educational only — not financial advice.

**Limitations (read before ship or demo):** Outputs are model-generated from third-party APIs (Yahoo, Finnhub, news search, Claude). They can be wrong, stale, or incomplete. Numbers are matched to catalog IDs within tolerance; that is **not** independent verification. No personalized advice. Disclaimer also appears in the app About copy and the report UI banner when the brief is degraded or withheld.

This document explains **how a run works** and **why each piece exists**, so you can ship, debug, or extend the pipeline without reverse-engineering the repo.

---

## Quick start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp env_template.txt .env   # add API keys
PORT=5055 python app.py
```

Open `http://127.0.0.1:5055/` or `/?ticker=MSFT`. First run often takes **60–90 seconds** (two Claude calls + optional Lambda book search).

**Production (Render):** `Dockerfile` → Gunicorn. Set `FLASK_ENV=production`, a strong `SECRET_KEY`, and the keys in `env_template.txt`.

---

## End-to-end flow

```mermaid
flowchart TD
  A[POST /analyze or Home form] --> B[Normalize ticker + cache lookup]
  B -->|miss| C[Yahoo: company + prices]
  B -->|miss| D[News bundle: Finnhub + Tavily/NewsData]
  C --> E[build_evidence_pack]
  D --> E
  E --> F[Optional issuer Tavily gap search]
  F --> G[Claude: book search queries only]
  G --> H[Lambda: up to 8 book RAG queries]
  E --> I[Claude: verdict JSON]
  F --> I
  D --> I
  G --> I
  H --> I
  I --> J[enforce_citations]
  J --> K[apply_grounded_fields + valuation prose]
  K --> M[brief_quality + executive sync]
  M --> N[publish_gate + API scrub]
  N --> L[JSON + UI]
  B -->|hit same day + schema| L
```

Verdict is **not** fed by the Lambda step alone. Call 2’s prompt merges **full `prompt_text` catalog** (from `E`, plus any issuer rows appended at `F`), **company/macro headline blocks** (from `D`), **book query list** (`G`), and **filtered book excerpts** (`H`). There is no research-memo thesis passed into verdict—only `book_rag_only` metadata for debugging.

```mermaid
flowchart LR
  subgraph verdict_inputs [Inputs to verdict Claude call]
    E2[Evidence catalog]
    D2[Headlines]
    F2[Issuer web hits]
    G2[Book query list]
    H2[Book excerpts]
  end
  E2 --> V[Verdict + claims + review_triggers]
  D2 --> V
  F2 --> V
  G2 --> V
  H2 --> V
```

**Cache key:** `ticker` + **calendar day** + `schema` (`CACHE_SCHEMA`, currently `v7-grounded-21`). Bump the schema when the response shape or grounding rules change so old briefs are not reused.

| Cache TTL | When |
|-----------|------|
| ~1 hour | Book RAG returned usable excerpts |
| ~21 min | No book excerpts matched |

**Why cache at all:** Each fresh run costs two Claude calls and external API quota. Same-day repeats are common when tuning UI or demos.

**Which rule wins:** The **expiry time on disk** decides whether a hit is served. The calendar **date in the key** only separates days (yesterday’s file is never reused today). After TTL (~1 h with books, ~21 min without), the same ticker on the same day runs the **full paid pipeline** again even though the key still matches.

**Where cache lives:** JSON files under `cache/` (or `STOCKWELLNESS_CACHE_DIR`). Gunicorn runs **2 workers** (`Dockerfile`); each worker has its own process memory but shares the directory on a single instance. Render restarts wipe a non-persistent disk path — set `STOCKWELLNESS_CACHE_DIR` on a persistent volume if you rely on hits.

**Withheld briefs:** Blocked or degraded briefs that **complete** are cached the same as published ones (full cost already spent). Retries within TTL return the same No-rating outcome without new Claude calls.

**Cache vs publish gate:** Hits skip the LLM but still run **`sanitize_payload_for_gate`**. They do **not** re-run `brief_quality` / `publish_gate` on stored JSON — bump **`CACHE_SCHEMA`** whenever block rules or withhold scrub logic change so same-day entries refresh.

**Why schema in the key:** Prevents serving a pre-grounded brief after a pipeline upgrade.

### Cost and limits (operator)

| Topic | Current behavior |
|-------|------------------|
| **Claude calls** | **Two** per fresh run (book-query plan → verdict on full catalog). JSON parse retry can add **one extra call per stage** on failure; see `analysis.cost_trace.claude_calls`. |
| **Dollar cost** | Not fixed in docs — read **`analysis.cost_trace`** on a smoke ticker (tokens per stage). Budget using Anthropic console limits/alerts. |
| **Tavily** | Macro fetch + **at most one** issuer gap search per run. |
| **Book RAG** | **8** Lambda queries (model + fallback themes), wide filter pool, **3** excerpts kept (`BOOK_QUERY_MAX` / `BOOK_EXCERPT_MAX` in `llm_client_lambda_api.py`); brief still completes with Section V empty if Lambda fails. |
| **Abuse** | Optional `STOCKWELLNESS_DAILY_FRESH_CAP` (UTC day, uncached LLM runs only). `GET /stats` includes `daily_fresh_analyze`. Cache hits and preflight-withhold skips do not consume the cap. |
| **Timeout** | Gunicorn **`--timeout 300`** in `Dockerfile` (env `TIMEOUT=120` in `env_template.txt` is not the Docker command). |
| **Model** | `ANTHROPIC_MODEL` (default `claude-sonnet-5-6` in `utils/claude_model.py`). |
| **Telemetry** | Per-run: `analysis.cost_trace` in JSON. Aggregate fulfilled count: `GET /stats`. **`GET /health`**: boolean key presence only, never secret values. |

---

## Layered design (what “robust” means here)

| Layer | Responsibility | Trust level |
|-------|------------------|-------------|
| **Evidence pack** | Fetch and label facts with stable IDs (`yahoo.*`, `finnhub.*`, `news.*`, `trend.*`) | **Source of record for this run** (third-party feeds, not audited) |
| **Grounded fields** | Server-built macro line, validated review triggers, `valuation_basis` | **Server-owned for consistency** |
| **Claude** | (1) Book-query plan only; (2) recommendation + **claims** + **review_triggers** on full `prompt_text` | **Synthesis only** — catalog is authoritative, not a memo summary |
| **Citation checker** | Drop claims with invalid IDs or numbers that don’t match cited evidence | **Gate before UI** |
| **Publish gate** | Named `block:*` rules; blocked → **No rating** (not HOLD), thesis/targets stripped from API | **Gate before UI** |
| **Quarterly catalog** | `yahoo.q.*` FCF, capex, margin, investment gains, quarter revenue YoY | **Authoritative when present** |

We deliberately **do not** let the model invent macro sections or ambiguous EPS triggers when the catalog already defines the basis.

Operator-facing architecture: this README, `/about`, and `utils/llm_client_lambda_api.py` (book query → RAG → full-catalog verdict).

---

## Request path (`app.py` → `run_full_analysis`)

1. **Validate ticker** (`utils/ticker.py`) — reject junk symbols before paid API calls.
2. **Yahoo** — `StockAPI.get_company_info`, 6m chart, 5y history for trends.
3. **`news_api.fetch_news_bundle`** — company + macro in parallel.
4. **`build_evidence_pack`** — single catalog + prompt text for the model.
5. **`LambdaAPILLMClient.get_stock_analysis`** — book-query pass → RAG → verdict (full catalog fan-in) → `enforce_citations` → `attach_fallback_facts` → `apply_grounded_fields` → `apply_server_valuation_prose` → `attach_brief_quality` (includes `claim_sanitize` / `data_consistency` scrubs) → `harmonize_executive_summary` → `attach_recommendation_tie_back` → `apply_publish_gate` → `scrub_withheld_analysis` when blocked.
6. **Plotly chart** + `evidence_snapshot` for the report grid.
7. **`sanitize_payload_for_gate`** on the API response (including cache hits) — fail closed on withheld targets/memo leaks.

If the LLM path throws `AnalysisUnavailableError`, the API returns an error **without** a BUY/HOLD/SELL. Blocked briefs that complete return **No rating** with `verdict_withheld: true`.

**Why Flask + one POST:** The product is a **document**, not a chat. One payload drives the whole scrollable brief.

---

## Components and decisions

### `utils/stock_api.py` — prices and fundamentals

| Decision | Why |
|----------|-----|
| **Yahoo via `yfinance` + chart API fallback** | Free, good enough for P/E, targets, and history; chart JSON fallback avoids brittle pandas-only paths in some environments. |
| **`display_format` sanitizers** | UI gets rounded display strings; evidence pack uses numeric values for citation matching. |
| **Peer snapshot (top Finnhub peers)** | Lightweight comp context without a second product surface. |

**Not chosen:** A paid fundamentals vendor — portfolio/demo scope; Yahoo aligns with what users see on public quote pages.

---

### `utils/trend_analysis.py` — computed price context

| Decision | Why |
|----------|-----|
| **Returns over 1m / 3m / 1y, RSI, 50/200 cross, SPY-relative lag** | Gives the model **historical** context without predicting prices. |
| **Stable IDs (`trend.summary`, `trend.rsi`, …)** | Claims can cite trend without pasting raw OHLC into prompts. |

**Why not more indicators:** Diminishing value vs prompt size; trend block is already capped for token cost.

---

### `utils/evidence_pack.py` — the catalog

The evidence pack is the **contract** between data APIs and the LLM.

| ID family | Source | Why |
|-----------|--------|-----|
| `yahoo.current_price`, `yahoo.target_*`, `yahoo.trailing_pe` | Yahoo `info` | Core valuation snapshot; matches Section I targets. |
| `yahoo.eps_current_year`, `yahoo.pe_current_year` | Yahoo `epsCurrentYear` / `earnings_estimate` **0y** | Verifiers flagged **forward P/E using +1y EPS** (~FY+1) while readers think “next report”. Two lanes are explicit. |
| `yahoo.forward_eps`, `yahoo.forward_pe` | Yahoo **+1y** consensus | “Forward” in Yahoo’s sense — labeled in catalog text, not left implicit. |
| `yahoo.eps_yoy` | **GAAP** diluted EPS from annual `financials` | Honest filing-based growth; may diverge from **adjusted** EPS in press releases (OpenAI marks, etc.). |
| `yahoo.margin_direction` | Operating margin across **annual** columns | Multi-year filing trend — **not** latest quarter. Latest quarter margin → `yahoo.q.op_margin_pct`. |
| `yahoo.q.*` (`status`, `period_end`, `revenue_yoy_pct`, `op_margin_pct`, `fcf`, `capex`, `investment_gains`, `net_income`) | `utils/quarterly_facts.py` + yfinance quarterly statements | **`yahoo.q.status`** is `ok` / `partial` / `unavailable`; stale-growth gate applies only when quarterly data is not unavailable. |
| `finnhub.earnings_surprise.*` | Finnhub `/stock/earnings` | Beat/miss computed from **actual vs estimate**; sub‑1.25% → **in-line** to avoid fake “mixed” quarters on rounding. |
| `news.company.*`, `news.macro.*` | News bundle | Headlines are first-class evidence; macro claims must cite these IDs. |
| `macro.feed`, `macro.not_live` | News pipeline metadata | When macro is stub/cache, model must not quote live Treasury levels as if refreshed. |
| `sec.edgar_cik`, `sec.companyfacts_status`, `sec.revenue_*`, `sec.eps_diluted_fy`, `sec.capex_latest_q_usd`, `sec.ocf_latest_q_usd` | `utils/sec_edgar.py` + `utils/sec_companyfacts.py` | **Free** [companyfacts](https://data.sec.gov/api/xbrl/companyfacts/) per CIK (daily file cache under `cache/sec_companyfacts/`). Consolidated **us-gaap** revenue, EPS, capex, OCF — not segment/Azure. Requires `STOCKWELLNESS_SEC_USER_AGENT` with contact email. Smoke: `scripts/test_edgar_api.py`. |
| `sec.segment_revenue` | Placeholder | Always **not covered** in the brief (see `analysis.coverage_limitations`). |

**Optional Tavily issuer search** (via gaps): Only when guidance/buyback signals are missing from structured data **and** headlines — **at most one** search per run to control cost.

---

### `utils/finnhub_extras.py` — earnings and peers

| Decision | Why |
|----------|-----|
| **Same API key as company news** | One Finnhub signup for issuer tape + surprises. |
| **Computed `beat_miss` + disclaimer in catalog line** | Finnhub consensus can disagree with other aggregators (verifier found MSFT estimate deltas); we show our source, not the web’s. |

---

### `utils/news_api.py` — company + macro news

| Fallback stage | Company news | Rating when unscreened |
|----------------|--------------|----------------------|
| Live Finnhub + Tavily/NewsData | `company_news_status: fresh` | Normal gate applies |
| Empty fetch (no headlines) | `empty` | May publish; material-news rule has nothing to match |
| Offline stub / placeholder headline | `failed` | **`block:company_news_unscreened`** → No rating |

Macro stub/cache: use `macro.not_live` in the catalog; do not treat placeholder macro headlines as live rate data.

| Decision | Why |
|----------|-----|
| **Finnhub for company news** | Ticker-scoped, fast, separate from NewsData rate limits. |
| **Tavily first for macro** | Search-style macro with optional **macro_brief** text for context. |
| **NewsData fallback** | When Tavily returns thin results. |
| **Fallback ladder** if bundle incomplete: persisted JSON → prior report cache → **offline stub** | Brief still completes when rate-limited; fundamentals-only runs are valid. |
| **`NEWS_SKIP_NEWSDATA` + `NEWSDATA_COOLDOWN_HOURS`** | After 402/rate limit, stop hammering NewsData; use cache/stub (critical on Render ephemeral disk). |
| **Parallel fetch** (company + global) | Cuts wall-clock latency. |

**Why stub is not “fake news”:** Placeholder titles state APIs were limited; macro/not_live catalog entries forbid inventing rates. Company news often still comes from Finnhub.

---

### `utils/macro_filters.py` — headline hygiene

| Decision | Why |
|----------|-----|
| **Recency window (~21 days), block social/low-quality hosts** | Macro section was polluted by undated or engagement bait. |
| **Sector relevance scoring** | Prefer US rates/market + sector keywords over random policy (e.g. IRA) headlines. |
| **Dedup near-duplicate titles** | Tavily/NewsData often return the same story twice. |

---

### `utils/llm_client_lambda_api.py` — two-call pipeline

| Stage | Output | Why split |
|-------|--------|-----------|
| **Book query pass** | `book_queries` only (no BUY/HOLD/SELL) | Cheap semantic plan for investing-book RAG; not a thesis. |
| **Book RAG** | Up to 8 Lambda queries → merge → filter/dedupe → **3** excerpts | Principle support only — books don’t set price targets. |
| **Verdict** | Full **`prompt_text`** catalog + headlines → recommendation, **`claims[]`**, **`review_triggers[]`** | One authoritative fact surface for rating and triggers. |

| Decision | Why |
|----------|-----|
| **`parse_llm_json` + `json-repair` + one retry** | Claude occasionally emits malformed JSON; 503s on parse were unacceptable UX. |
| **`sanitize_analysis_copy` / no em dashes** | Display consistency in UI copy rules. |
| **Issuer gap search only for `gaps.guidance` / `gaps.buyback`** | Avoid open-web spend on every ticker. |
| **Macro headlines injected into verdict prompt** | Model must cite `news.macro.*`; macro **prose** is still server-owned (below). |
| **Full `prompt_text` in verdict (no research memo)** | Rating and triggers read the same catalog as the UI grid; avoids “data missing” rationales while FCF/tape render below. |
| **`compact_verdict_anchors` + `utils/data_consistency.py`** | Anchor tape/FCF in verdict prompt; scrub false missing-data and incompatible “acceleration” copy before publish. |
| **`STOCKWELLNESS_VERDICT_CATALOG_MAX_CHARS=0`** | Default = no catalog truncation; set only for emergency caps. |

**Model:** Configurable via `utils/claude_model.py` (default Sonnet-class). **Two uncached Claude calls per fresh run** unless day cache hits.

**Debug payload:** `analysis.research_memo` is `{ purpose: book_rag_only, book_queries, observations: [] }` — not used as verdict input.

---

### `utils/grounded_fields.py` — server-owned brief fields

| Field | Behavior | Why |
|-------|----------|-----|
| **`macro_view`** | Built from `global_news` + `global_source` | Eliminates “no macro provided” while section IV lists Fed hikes — a verifier-blocker on AAPL/MSFT. |
| **`review_triggers`** | Validate `metric_id` ∈ `{yahoo.eps_current_year, yahoo.forward_eps, yahoo.current_price, yahoo.q.fcf, yahoo.q.capex}` against catalog; skip triggers already met | Stops “EPS below 23” without naming fiscal year; FCF triggers use catalog dollars. |
| **`change_the_call`** | Rendered from valid triggers only | User-facing triggers match catalog numbers at generation time. |
| **`valuation_basis`** | Snapshot object for UI/API consumers | Single struct for trailing vs current-year vs +1y P/E. |

**Why not regex-fix the model’s macro paragraph:** That was a band-aid; ownership belongs in deterministic code.

---

### `utils/citation_check.py` — claim gate

| Rule | Why |
|------|-----|
| Every claim needs ≥1 **valid** `evidence_id` | No uncited thesis bullets in bull/bear. |
| Numbers in claim text must **match** cited catalog blobs (tolerance) | Stops “37% upside” with wrong target math. |
| Filtered claims repopulate `key_factors` / `risks` | UI bull/bear lists stay aligned with surviving claims. |
| Empty `literature_note` when no books | No fake “Books” section in verdict. |

**Known limit:** We do not verify **adjusted vs GAAP** EPS without a second non-GAAP feed — catalog labels GAAP where applicable.

---

### `utils/cost_trace.py` / `utils/request_stats.py`

| Decision | Why |
|----------|-----|
| Per-run tokens, Tavily/Lambda counts, citation coverage, cache hit flag | Tune cost caps and debug bad runs without log archaeology. |
| `/stats` fulfilled counter | Simple production pulse on successful briefs. |

---

### Book RAG (`lambda_deploy/`, `utils/rag_filters.py`)

| Decision | Why |
|----------|-----|
| **Semantic search over six investing books on S3** | Teaches *principles* (margin of safety, etc.), not ticker-specific forecasts. |
| **`data/book_rag_manifest.json` + `utils/book_excerpt_editorial.py`** | Offline-built filler blocklist (ids + fingerprints); `is_listed_filler_excerpt` drops known front-matter at retrieve time. |
| **`is_junk_book_chunk` + substantive score** | Runtime safety net for TOC/dedication patterns not yet in the manifest; One Up on Wall Street exempt from junk heuristics (PDF encoding). |
| **`BOOK_QUERY_MAX` / `BOOK_EXCERPT_MAX` (8 / 3)** | More semantic queries widen the candidate pool; UI still shows at most three excerpts. |
| **Section V hidden when `literature_visible` is false** | Empty book UI erodes trust. |

Deploy details: `LAMBDA_DEPLOYMENT.md`.

---

### Frontend (`templates/`, `static/js/script.js`, `report-ui.css`)

| Decision | Why |
|----------|-----|
| **Sections I–VI fixed order** | Matches how investors read: call → factors → news → sources. |
| **Bull/bear from `claims` roles** | Same source of truth as citation checker. |
| **PEG as metrics + footnote** | Long PEG context in a grid cell broke layout. |
| **`companyNewsSourceLabel` → `Finnhub · TICKER`** | “This ticker” was placeholder copy, not data. |

---

## Environment variables

| Variable | Purpose |
|----------|---------|
| `ANTHROPIC_API_KEY` | Book-query pass + verdict |
| `STOCKWELLNESS_VERDICT_CATALOG_MAX_CHARS` | `0` = full evidence catalog in verdict prompt (default) |
| `STOCKWELLNESS_VERDICT_THINKING` | `0`/`false` disables extended thinking on verdict only |
| `FINNHUB_API_KEY` | Company news + earnings surprises + peers |
| `TAVILY_API_KEY` | Macro search + optional issuer gap |
| `NEW_NEWS_API_KEY` or `NEWS_API_KEY` | NewsData.io macro fallback |
| `NEWS_SKIP_NEWSDATA` | `1` = skip NewsData (cache/stub macro; use when rate-limited) |
| `NEWSDATA_COOLDOWN_HOURS` | After rate limit, skip NewsData locally (default 48) |
| `STOCKWELLNESS_SEMANTIC_API_URL` | Book RAG API Gateway override |
| `STOCKWELLNESS_ENV_FILE` | Optional path to `.env` (local/dev) |
| `STOCKWELLNESS_CACHE_DIR` | Disk path for analyze cache (required on Render if you rely on TTL hits) |
| `STOCKWELLNESS_DAILY_FRESH_CAP` | Optional UTC-day cap on uncached LLM runs (abuse guard) |
| `STOCKWELLNESS_SEC_USER_AGENT` | Contact string for `data.sec.gov` companyfacts (required for SEC rows in catalog) |
| `SECRET_KEY` | Flask secret (required in production) |

**Render note:** Set `NEWS_SKIP_NEWSDATA=1` while NewsData quota is exhausted; ephemeral disk does not preserve `news_api_state.json` reliably.

---

## Routes

| Route | Role |
|-------|------|
| `GET /` | Home + report UI |
| `POST /analyze` | Full brief JSON |
| `GET /about` | Shorter pipeline narrative for users |
| `GET /health` | Key / dependency checks |
| `GET /stats` | Fulfilled analysis counter |

---

## Repository layout

```
app.py                 # Flask entry, run_full_analysis, cache schema
utils/
  evidence_pack.py     # Catalog + prompt text
  data_consistency.py  # Verdict anchors, false-missing scrub, publish audits
  grounded_fields.py   # Macro + triggers + valuation_basis
  llm_client_lambda_api.py  # Book queries → RAG → verdict (full catalog)
  news_api.py          # Finnhub + Tavily + fallbacks
  citation_check.py
  stock_api.py
  trend_analysis.py
  …                    # filters, cache, trace, parse, display
templates/             # index (brief), about
static/                # script.js, report-ui.css
lambda_deploy/         # Book search Lambda (separate deploy)
scripts/run_local.sh   # Local runner helper
```

---

## Soundness vs groundedness (verifier feedback)

`enforce_citations` proves claims **use valid IDs and plausible numbers**. It does **not** prove the call is complete or that adjusted EPS, FCF, or segment growth were considered.

| Gap | Approach |
|-----|----------|
| Prompt leakage in `macro_view` | Server-owned **display** copy (no `news.*` / `Cite` in UI text) — `utils/brief_quality.py` |
| Macro/company headlines not in risks | `brief_quality_warnings` after citations |
| Quarterly FCF/capex (core `yahoo.q.*`) | **Shipped** (`utils/quarterly_facts.py`); segment/Azure still headline-only |
| Multi-agent debate on every run | **Offline only** — `scripts/AGENT_COUNCIL.md` |

**Publish `block:*` rules** (non-exhaustive; full set in `utils/brief_quality.py`, fixtures in `scripts/test_publish_gate_fixtures.py`):

- `block:leaked_internal_text` — `news.*`, `yahoo.*`, “Cite” in user-visible fields  
- `block:eps_trailing_forward_gap_unexplained` — trailing EPS >12% above forward or current-year consensus  
- `block:company_news_unscreened` — stub/failed company feed; cannot run material-news checks  
- `block:material_company_news_not_in_risks` — material headline must be cited by a **risk** claim on that `news.company.N` ID **that addresses the event** (not an unrelated sentence with the same ID)  
- `block:stale_growth_annual_without_quarterly_basis` — claim cites annual YoY while `yahoo.q.*` exists  
- `block:fcf_*_mismatch` / `block:capex_risk_without_figure` — one canonical FCF/capex story across grid, prose, and claims  
- `block:unformatted_large_number_in_copy` / `block:developer_wording_in_investor_copy` — no raw catalog floats or internal gate messages in UI text  
- `block:no_cited_claims` — citation gate removed everything  
- `block:verdict_one_sided_claims` — rating present but missing a cited `driver` or `risk` claim  

Blocked briefs: `recommendation: null`, `verdict_withheld: true`, targets omitted from payload (not HOLD).

---

## Explicit non-goals (and why)

| Non-goal | Reason |
|----------|--------|
| Per-run 8-K / Exhibit 99.1 narrative parser | Cost/complexity; consolidated **companyfacts** + Yahoo/Finnhub cover demo-grade fundamentals (no segment/Azure line items). |
| Open-web verification on every number | Expensive verifier pattern; we ground on **pack + citations**, not 50 URLs per ticker. |
| Chat / multi-turn | Product is a **single brief** artifact. |
| Personalized portfolio advice | Educational disclaimer; no account or holdings model. |

**Future hardening (if you extend):** non-GAAP EPS line from issuer feed; derived cash ratios + cash-claim gates; structured outputs (Pydantic) for verdict schema instead of prompt-only JSON shape.

---

## Operational checklist (ship)

1. **Gate code on the branch:** `utils/publish_gate.py`, `utils/brief_quality.py`, `utils/grounded_fields.py`, `utils/quarterly_facts.py`, fixtures — tracked in git and included in the deploy commit (not only README).
2. `python3 scripts/test_publish_gate_fixtures.py` and `python3 scripts/test_user_facing_prose.py` pass locally.
3. Push `main`, deploy Render from `Dockerfile`; `SECRET_KEY` set in production.
4. Env: all keys above + `NEWS_SKIP_NEWSDATA` if NewsData is still limited.
5. Bump `CACHE_SCHEMA` if payload, **publish gate**, or model default changed.
6. Smoke: one **fresh** ticker; `GET /health` ok (boolean flags only); note `cost_trace` token totals.
7. Smoke: `tests/fixtures/publish_gate/googl_bad_*` path blocks → `verdict_status: no_rating`, no targets in JSON.
8. Repeat same ticker within TTL → cache hit (`cost_trace.cache_hit: true`); response still runs `sanitize_payload_for_gate`.
9. Confirm: macro line matches section IV, claims have chips; UI shows disclaimer on degraded/withheld briefs.

More user-facing copy: [About page](/about) on the running app.