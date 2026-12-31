## File: README.md

# StockWellness

One ticker → one **grounded equity brief**: numbered evidence, a research memo, optional book excerpts, and a **BUY / HOLD / SELL** with cited thesis claims. Educational only — not financial advice.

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
  F --> G[Claude: research memo JSON]
  G --> H[Lambda: up to 2 book queries]
  H --> I[Claude: verdict JSON + review_triggers]
  I --> J[enforce_citations]
  J --> K[apply_grounded_fields]
  K --> M[brief_quality audit]
  M --> N[publish_gate]
  N --> L[JSON + UI]
  B -->|hit same day + schema| L
```

**Cache key:** `ticker` + **calendar day** + `schema` (`CACHE_SCHEMA`, currently `v7-grounded-5`). Bump the schema when the response shape or grounding rules change so old briefs are not reused.

| Cache TTL | When |
|-----------|------|
| ~1 hour | Book RAG returned usable excerpts |
| ~21 min | No book excerpts matched |

**Why cache at all:** Each fresh run costs two Claude calls and external API quota. Same-day repeats are common when tuning UI or demos.

**Why schema in the key:** Prevents serving a pre-grounded brief after a pipeline upgrade.

---

## Layered design (what “robust” means here)

| Layer | Responsibility | Trust level |
|-------|------------------|-------------|
| **Evidence pack** | Fetch and label facts with stable IDs (`yahoo.*`, `finnhub.*`, `news.*`, `trend.*`) | **Authoritative for numbers** |
| **Grounded fields** | Server-built macro line, validated review triggers, `valuation_basis` | **Authoritative for consistency** |
| **Claude** | Research memo + recommendation + **claims** with `evidence_ids` | **Synthesis only** |
| **Citation checker** | Drop claims with invalid IDs or numbers that don’t match cited evidence | **Gate before UI** |
| **Publish gate** | Named `block:*` rules; blocked → **No rating** (not HOLD), thesis/targets stripped from API | **Gate before UI** |
| **Quarterly catalog** | `yahoo.q.*` FCF, capex, margin, investment gains, quarter revenue YoY | **Authoritative when present** |

We deliberately **do not** let the model invent macro sections or ambiguous EPS triggers when the catalog already defines the basis.

Council synthesis and follow-ups: `scripts/ARCHITECTURE_COUNCIL_SYNTHESIS.md`.

---

## Request path (`app.py` → `run_full_analysis`)

1. **Validate ticker** (`utils/ticker.py`) — reject junk symbols before paid API calls.
2. **Yahoo** — `StockAPI.get_company_info`, 6m chart, 5y history for trends.
3. **`news_api.fetch_news_bundle`** — company + macro in parallel.
4. **`build_evidence_pack`** — single catalog + prompt text for the model.
5. **`LambdaAPILLMClient.get_stock_analysis`** — memo → books → verdict → cite → grounded fields.
6. **Plotly chart** + `evidence_snapshot` for the report grid.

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
| `yahoo.margin_direction` | Operating margin across **annual** columns | Multi-year filing trend — **not** latest quarter; quarter margin must come from `news.company.*` if mentioned. |
| `finnhub.earnings_surprise.*` | Finnhub `/stock/earnings` | Beat/miss computed from **actual vs estimate**; sub‑1.25% → **in-line** to avoid fake “mixed” quarters on rounding. |
| `news.company.*`, `news.macro.*` | News bundle | Headlines are first-class evidence; macro claims must cite these IDs. |
| `macro.feed`, `macro.not_live` | News pipeline metadata | When macro is stub/cache, model must not quote live Treasury levels as if refreshed. |

**Optional Tavily issuer search** (via gaps): Only when guidance/buyback signals are missing from structured data **and** headlines — **at most one** search per run to control cost.

---

### `utils/finnhub_extras.py` — earnings and peers

| Decision | Why |
|----------|-----|
| **Same API key as company news** | One Finnhub signup for issuer tape + surprises. |
| **Computed `beat_miss` + disclaimer in catalog line** | Finnhub consensus can disagree with other aggregators (verifier found MSFT estimate deltas); we show our source, not the web’s. |

---

### `utils/news_api.py` — company + macro news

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
| **Research memo** | Observations + `book_queries` (no BUY/HOLD/SELL) | Forces “what we know” before recommendation; reduces verdict hallucination. |
| **Book RAG** | ≤2 Lambda queries from memo | Principle support only — books don’t set price targets. |
| **Verdict** | Recommendation, views, **`claims[]`**, **`review_triggers[]`** | Claims are the thesis; triggers are structured for validation. |

| Decision | Why |
|----------|-----|
| **`parse_llm_json` + `json-repair` + one retry** | Claude occasionally emits malformed JSON; 503s on parse were unacceptable UX. |
| **`sanitize_analysis_copy` / no em dashes** | Display consistency in UI copy rules. |
| **Issuer gap search only for `gaps.guidance` / `gaps.buyback`** | Avoid open-web spend on every ticker. |
| **Macro headlines injected into verdict prompt** | Model must cite `news.macro.*`; macro **prose** is still server-owned (below). |

**Model:** Configurable via `utils/claude_model.py` (default Sonnet-class). **Two uncached Claude calls per fresh run** unless day cache hits.

---

### `utils/grounded_fields.py` — server-owned brief fields

| Field | Behavior | Why |
|-------|----------|-----|
| **`macro_view`** | Built from `global_news` + `global_source` | Eliminates “no macro provided” while section IV lists Fed hikes — a verifier-blocker on AAPL/MSFT. |
| **`review_triggers`** | Validate `metric_id` ∈ `{yahoo.eps_current_year, yahoo.forward_eps, yahoo.current_price}` against catalog | Stops “EPS below 23” without naming fiscal year (+1y vs current-year). |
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
| **`is_junk_book_chunk` / TOC filters** | RAG was surfacing copyright pages and tables of contents. |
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
| `ANTHROPIC_API_KEY` | Research memo + verdict |
| `FINNHUB_API_KEY` | Company news + earnings surprises + peers |
| `TAVILY_API_KEY` | Macro search + optional issuer gap |
| `NEW_NEWS_API_KEY` or `NEWS_API_KEY` | NewsData.io macro fallback |
| `NEWS_SKIP_NEWSDATA` | `1` = skip NewsData (cache/stub macro; use when rate-limited) |
| `NEWSDATA_COOLDOWN_HOURS` | After rate limit, skip NewsData locally (default 48) |
| `STOCKWELLNESS_SEMANTIC_API_URL` | Book RAG API Gateway override |
| `STOCKWELLNESS_ENV_FILE` | Optional path to `.env` (local/dev) |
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
  grounded_fields.py   # Macro + triggers + valuation_basis
  llm_client_lambda_api.py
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
| Quarterly FCF/capex/Azure | Add catalog fields from quarterly `yfinance` / issuer (see non-goals) |
| Multi-agent debate on every run | **Offline only** — `scripts/AGENT_COUNCIL.md` |

**Publish `block:*` rules** (see `utils/brief_quality.py`, `scripts/test_publish_gate_fixtures.py`):

- `block:leaked_internal_text` — `news.*`, `yahoo.*`, “Cite” in user-visible fields  
- `block:eps_trailing_forward_gap_unexplained` — trailing EPS >12% above forward or current-year consensus  
- `block:material_company_news_not_in_risks` — cyber/legal/capital headline, no `news.company.*` risk claim  
- `block:stale_growth_annual_without_quarterly_basis` — claim cites annual YoY while `yahoo.q.*` exists  
- `block:no_cited_claims` — citation gate removed everything  

Blocked briefs: `recommendation: null`, `verdict_withheld: true`, targets omitted from payload (not HOLD).

---

## Explicit non-goals (and why)

| Non-goal | Reason |
|----------|--------|
| Live SEC filing parser per run | Cost/complexity; Yahoo + Finnhub cover demo-grade fundamentals. |
| Open-web verification on every number | Expensive verifier pattern; we ground on **pack + citations**, not 50 URLs per ticker. |
| Chat / multi-turn | Product is a **single brief** artifact. |
| Personalized portfolio advice | Educational disclaimer; no account or holdings model. |

**Future hardening (if you extend):** non-GAAP EPS line from issuer feed; cash-flow/capex block in catalog; structured outputs (Pydantic) for verdict schema instead of prompt-only JSON shape.

---

## Operational checklist (ship)

1. Push `main`, deploy Render from `Dockerfile`.
2. Env: all keys above + `NEWS_SKIP_NEWSDATA` if NewsData is still limited.
3. Smoke: one **fresh** ticker (cache schema bump or new day).
4. Confirm: macro line matches section IV, claims have chips, triggers name `yahoo.eps_current_year` or `yahoo.forward_eps`.

More user-facing copy: [About page](/about) on the running app.

---

## File: scripts/AGENT_COUNCIL.md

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

---

## File: utils/publish_gate.py

"""Certify briefs before UI. Block = no rating; do not substitute HOLD (also advice)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

# Named rules (documented in README / council synthesis)
BLOCK_PREFIX = "block:"
DEGRADED_PREFIX = "degraded:"


def _partition_warnings(warnings: List[str]) -> Tuple[List[str], List[str]]:
    blocks: List[str] = []
    degraded: List[str] = []
    for w in warnings:
        if w.startswith(BLOCK_PREFIX):
            blocks.append(w)
        elif w.startswith("degraded:") or w.startswith("macro_headlines") or w.startswith("company_headlines"):
            degraded.append(w)
        elif "internal tokens" in w:
            blocks.append(f"block:leaked_internal_text:{w}")
        else:
            degraded.append(w)
    return blocks, degraded


def strip_unpublished_verdict(analysis: Dict[str, Any]) -> Dict[str, Any]:
    """Remove rating, thesis, and target-derived narrative from a blocked brief."""
    out = dict(analysis)
    out["recommendation"] = None
    out["rating_display"] = "No rating"
    out["verdict_withheld"] = True
    out["claims"] = []
    out["executive_summary"] = [
        "No rating: this brief did not pass publish checks. "
        "Fundamentals and news sections may still be useful for research."
    ]
    out["key_factors"] = []
    out["risks"] = []
    for field in (
        "valuation_view",
        "price_action_view",
        "change_the_call",
        "macro_view",
        "review_triggers",
        "publish_gate_banner",
    ):
        out[field] = ""
    out["suppress_valuation_multiples"] = True
    return out


def sanitize_payload_for_gate(result: Dict[str, Any]) -> Dict[str, Any]:
    """Strip target-upside fields from API payload when verdict withheld."""
    if not (result.get("analysis") or {}).get("verdict_withheld"):
        return result
    out = dict(result)
    snap = dict(out.get("evidence_snapshot") or {})
    snap["target_upside_pct"] = None
    out["evidence_snapshot"] = snap
    cd = dict(out.get("company_data") or {})
    for key in (
        "target_mean_price",
        "target_high_price",
        "target_low_price",
        "target_mean_price_display",
    ):
        cd.pop(key, None)
    out["company_data"] = cd
    return out


def apply_publish_gate(
    analysis: Dict[str, Any],
    *,
    citation_coverage: Optional[float] = None,
    claims_before: int = 0,
) -> Tuple[Dict[str, Any], str]:
    """
    Set brief_status: ok | degraded | blocked.

    Block reasons are prefixed with block: in brief_quality_warnings.
    """
    out = dict(analysis)
    warnings = list(out.get("brief_quality_warnings") or [])
    claims = out.get("claims") or []

    block_rules, degrade_rules = _partition_warnings(warnings)

    if claims_before > 0 and not claims:
        block_rules.append("block:no_cited_claims_after_gate")
    elif not claims:
        block_rules.append("block:no_cited_claims")

    if citation_coverage is not None and citation_coverage < 0.35:
        degrade_rules.append(f"degraded:low_citation_coverage:{citation_coverage}")

    status = "ok"
    if block_rules:
        status = "blocked"
    elif degrade_rules:
        status = "degraded"

    reasons = (block_rules + degrade_rules)[:16]
    out["brief_quality_warnings"] = warnings
    out["brief_status"] = status
    out["publish_block_rules"] = block_rules
    out["publish_degrade_rules"] = degrade_rules
    out["publish_gate_reasons"] = reasons

    if status == "blocked":
        out = strip_unpublished_verdict(out)
        out["publish_gate_banner"] = (
            "Publish check failed "
            f"({', '.join(r.replace('block:', '') for r in block_rules[:3])}). "
            "No rating or price-target thesis is shown."
        )
    elif status == "degraded":
        out["publish_gate_banner"] = (
            "Brief completeness warning: some tape or valuation multiples may be incomplete. "
            "Read sections II and IV alongside the rating."
        )
        if out.get("suppress_valuation_multiples"):
            pass
        elif any("pe_peg_unreliable" in r for r in degrade_rules):
            out["suppress_valuation_multiples"] = True

    return out, status

---

## File: utils/brief_quality.py

"""User-facing prose checks and coverage audits (post-citation, pre-UI)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

# Internal catalog / prompt leakage into investor-visible copy
_USER_FACING_FORBIDDEN = re.compile(
    r"(?i)"
    r"\bCite\s+news\.|"
    r"\bnews\.(?:macro|company)\.\d+|"
    r"\byahoo\.[a-z_]+\b|"
    r"\bcatalog basis\b|"
    r"\bevidence_id|"
    r"\bmetric_id\b"
)

_MATERIAL_COMPANY_RE = re.compile(
    r"\b(breach|cyber|ransomware|lawsuit|antitrust|ftc|sec\s+(probe|investigation)|"
    r"stock offering|capital raise|subpoena)\b",
    re.I,
)

_EPS_GAP_RATIO = 1.12  # trailing EPS > 12% above forward / current-year → block


def user_facing_violations(text: str) -> List[str]:
    if not text or not str(text).strip():
        return []
    found = _USER_FACING_FORBIDDEN.findall(str(text))
    return [f for f in found if f]


def audit_user_facing_analysis(analysis: Dict[str, Any]) -> List[str]:
    warnings: List[str] = []
    for field in ("macro_view", "change_the_call", "valuation_view", "price_action_view"):
        blob = analysis.get(field) or ""
        bad = user_facing_violations(blob)
        if bad:
            warnings.append(
                f"block:leaked_internal_text:{field}:"
                f"{','.join(sorted(set(bad))[:3])}"
            )
    return warnings


def _catalog_float(evidence_pack: Dict[str, Any], eid: str) -> Optional[float]:
    for row in evidence_pack.get("catalog") or []:
        if row.get("id") == eid:
            try:
                return float(row.get("value"))
            except (TypeError, ValueError):
                return None
    return None


def audit_eps_trailing_forward_gap(evidence_pack: Dict[str, Any]) -> List[str]:
    trailing = _catalog_float(evidence_pack, "yahoo.trailing_eps")
    forward = _catalog_float(evidence_pack, "yahoo.forward_eps")
    current = _catalog_float(evidence_pack, "yahoo.eps_current_year")
    if trailing is None:
        return []
    refs = [x for x in (forward, current) if x and x > 0]
    if not refs:
        return []
    if any(trailing > ref * _EPS_GAP_RATIO for ref in refs):
        return ["block:eps_trailing_forward_gap_unexplained"]
    return []


def audit_material_company_news_in_risks(
    analysis: Dict[str, Any],
    news_bundle: Dict[str, Any],
) -> List[str]:
    claims = analysis.get("claims") or []
    risk_company_ids = [
        eid
        for c in claims
        if c.get("role") == "risk"
        for eid in (c.get("evidence_ids") or [])
        if str(eid).startswith("news.company.")
    ]
    for art in news_bundle.get("company_news") or []:
        blob = f"{art.get('title', '')} {art.get('description', '')}"
        if _MATERIAL_COMPANY_RE.search(blob):
            if not risk_company_ids:
                return ["block:material_company_news_not_in_risks"]
            return []
    return []


def audit_stale_growth_vs_quarterly(
    analysis: Dict[str, Any],
    evidence_pack: Dict[str, Any],
) -> List[str]:
    has_q = _catalog_float(evidence_pack, "yahoo.q.revenue_yoy_pct") is not None
    if not has_q:
        return []
    annual_ids = {"yahoo.revenue_yoy", "yahoo.eps_yoy"}
    for c in analysis.get("claims") or []:
        ids = {str(x) for x in (c.get("evidence_ids") or [])}
        if ids & annual_ids and not any(i.startswith("yahoo.q.") for i in ids):
            return ["block:stale_growth_annual_without_quarterly_basis"]
    return []


def audit_headline_coverage(
    analysis: Dict[str, Any],
    news_bundle: Dict[str, Any],
) -> List[str]:
    """Degraded (not block): macro/company tape present but not cited in any claim."""
    warnings: List[str] = []
    claims = analysis.get("claims") or []

    def _has_prefix(prefix: str) -> bool:
        for c in claims:
            for eid in c.get("evidence_ids") or []:
                if str(eid).startswith(prefix):
                    return True
        return False

    macro_news = [
        a
        for a in (news_bundle.get("global_news") or [])
        if "unavailable" not in (a.get("title") or "").lower()
    ]
    if macro_news and not _has_prefix("news.macro."):
        warnings.append("degraded:macro_headlines_not_cited")

    company_news = [
        a
        for a in (news_bundle.get("company_news") or [])
        if "placeholder" not in (a.get("title") or "").lower()
    ]
    if len(company_news) >= 2 and not _has_prefix("news.company."):
        warnings.append("degraded:company_headlines_not_cited")

    return warnings


def audit_dropped_claims(
    analysis: Dict[str, Any],
    *,
    claims_before: int,
) -> List[str]:
    claims_after = len(analysis.get("claims") or [])
    if claims_before > 0 and claims_after < claims_before:
        return [f"degraded:citation_gate_dropped_{claims_before - claims_after}_claims"]
    return []


def audit_valuation_multiples_unreliable(evidence_pack: Dict[str, Any]) -> List[str]:
    """Degraded: material investment gains vs net income — P/E and PEG unreliable."""
    gains = _catalog_float(evidence_pack, "yahoo.q.investment_gains")
    ni = _catalog_float(evidence_pack, "yahoo.q.net_income")
    if gains is None or ni in (None, 0):
        return []
    if abs(gains) / abs(ni) >= 0.12:
        return ["degraded:pe_peg_unreliable_investment_gains_in_quarter"]
    return []


def attach_brief_quality(
    analysis: Dict[str, Any],
    *,
    news_bundle: Dict[str, Any],
    evidence_pack: Dict[str, Any],
    claims_before: int | None = None,
) -> Dict[str, Any]:
    out = dict(analysis)
    warnings: List[str] = []
    warnings.extend(audit_user_facing_analysis(out))
    warnings.extend(audit_eps_trailing_forward_gap(evidence_pack))
    warnings.extend(audit_material_company_news_in_risks(out, news_bundle))
    warnings.extend(audit_stale_growth_vs_quarterly(out, evidence_pack))
    warnings.extend(audit_headline_coverage(out, news_bundle))
    warnings.extend(audit_valuation_multiples_unreliable(evidence_pack))
    if claims_before is not None:
        warnings.extend(audit_dropped_claims(out, claims_before=claims_before))
    if warnings:
        out["brief_quality_warnings"] = warnings
    return out

---

## File: utils/evidence_pack.py

"""Compact grounded facts + stable evidence IDs for the LLM pipeline."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from .evidence_labels import humanize_trend_field
from .finnhub_extras import fetch_finnhub_extras
from .stock_api import StockAPI
from .quarterly_facts import fetch_quarterly_facts
from .trend_analysis import compute_trend_block, format_trend_for_prompt

_FIN_GUIDANCE = ("guidance", "outlook", "forecast", "earnings", "quarter", "eps")
_FIN_BUYBACK = ("buyback", "repurchase", "share repurchase")


def _safe_float(val, *, places: int = 2) -> Optional[float]:
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return round(num, places)


def _pct_change(current, prior) -> Optional[float]:
    c = _safe_float(current)
    p = _safe_float(prior)
    if c is None or p in (None, 0):
        return None
    return round((c - p) / p * 100, 2)


def _statement_trends(ticker: str) -> Dict[str, Any]:
    import yfinance as yf

    out: Dict[str, Any] = {
        "revenue_yoy_pct": None,
        "revenue_cagr_3y_pct": None,
        "eps_yoy_pct": None,
        "margin_direction": "unavailable",
    }
    try:
        t = yf.Ticker(ticker)
        inc = t.financials
        if inc is not None and not inc.empty and "Total Revenue" in inc.index:
            rev_row = inc.loc["Total Revenue"]
            cols = list(rev_row.index)[:4]
            vals = [_safe_float(rev_row[c]) for c in cols]
            vals = [v for v in vals if v is not None]
            if len(vals) >= 2:
                out["revenue_yoy_pct"] = _pct_change(vals[0], vals[1])
            if len(vals) >= 3:
                base = vals[-1]
                latest = vals[0]
                years = len(vals) - 1
                if base and base > 0 and years > 0:
                    out["revenue_cagr_3y_pct"] = round(
                        ((latest / base) ** (1 / years) - 1) * 100, 2
                    )
        if inc is not None and not inc.empty:
            for eps_key in ("Diluted EPS", "Basic EPS"):
                if eps_key in inc.index:
                    row = inc.loc[eps_key]
                    cols = list(row.index)[:2]
                    if len(cols) >= 2:
                        out["eps_yoy_pct"] = _pct_change(row[cols[0]], row[cols[1]])
                    break
            if "Operating Income" in inc.index and "Total Revenue" in inc.index:
                oi = inc.loc["Operating Income"]
                rev = inc.loc["Total Revenue"]
                margins = []
                for col in list(oi.index)[:3]:
                    r = _safe_float(rev.get(col))
                    o = _safe_float(oi.get(col))
                    if r and r != 0 and o is not None:
                        margins.append(o / r * 100)
                if len(margins) >= 2:
                    if margins[0] > margins[-1] + 0.5:
                        out["margin_direction"] = "improving"
                    elif margins[0] < margins[-1] - 0.5:
                        out["margin_direction"] = "deteriorating"
                    else:
                        out["margin_direction"] = "stable"
    except Exception:
        pass
    return out


def _headline_hits(company_news: List[Dict], keywords: tuple) -> bool:
    for art in company_news or []:
        blob = f"{art.get('title', '')} {art.get('description', '')}".lower()
        if any(k in blob for k in keywords):
            return True
    return False


def _catalog_entry(eid: str, label: str, value: Any, available: bool = True) -> Dict:
    return {"id": eid, "label": label, "value": value, "available": available}


def _resolve_price(
    company_data: Dict[str, Any], price_data_6m: List[Dict[str, Any]]
) -> Optional[float]:
    raw = company_data.get("current_price")
    price = _safe_float(raw)
    if price is not None:
        return price
    if price_data_6m:
        try:
            return _safe_float(price_data_6m[-1].get("close"))
        except (TypeError, ValueError, IndexError):
            pass
    return None


def _peg_context(
    peg: Any, trailing_pe: Any, eps_yoy: Optional[float]
) -> Optional[str]:
    peg_f = _safe_float(peg)
    pe_f = _safe_float(trailing_pe)
    if peg_f in (None, 0) or pe_f is None:
        return None
    implied = round(pe_f / peg_f, 2)
    stmt = (
        f"PEG {peg_f} with trailing P/E {pe_f} implies ~{implied}% long-term EPS growth "
        f"(Yahoo PEG definition). Statement EPS YoY {eps_yoy}% uses the latest two "
        f"reported fiscal years and can differ from the forward growth embedded in PEG."
    )
    return stmt


def _yahoo_consensus_eps(ticker: str, raw_info: Dict[str, Any]) -> Dict[str, Optional[float]]:
    out: Dict[str, Optional[float]] = {
        "current_year": _safe_float(raw_info.get("epsCurrentYear")),
        "forward_year": _safe_float(raw_info.get("forwardEps")),
        "pe_current_year": _safe_float(raw_info.get("priceEpsCurrentYear")),
    }
    try:
        import yfinance as yf

        est = yf.Ticker(ticker).earnings_estimate
        if est is not None and not getattr(est, "empty", True):
            if out["current_year"] is None and "0y" in est.index:
                out["current_year"] = _safe_float(est.loc["0y", "avg"])
            if out["forward_year"] is None and "+1y" in est.index:
                out["forward_year"] = _safe_float(est.loc["+1y", "avg"])
    except Exception:
        pass
    return out


def _forward_pe_context(
    forward_pe: Any,
    forward_eps: Optional[float],
    trailing_eps: Optional[float],
    *,
    eps_current_year: Optional[float] = None,
    pe_current_year: Optional[float] = None,
) -> Optional[str]:
    pe_f = _safe_float(forward_pe)
    if pe_f is None:
        return None
    parts = [
        f"Yahoo forward P/E {pe_f} uses Yahoo +1y consensus EPS",
    ]
    if forward_eps is not None:
        parts.append(f"~{forward_eps}")
    if eps_current_year is not None:
        parts.append(f"Current fiscal-year consensus EPS ~{eps_current_year}")
    if pe_current_year is not None:
        parts.append(f"(price ÷ current-year EPS ≈ {pe_current_year}×).")
    parts.append(
        "Forward EPS is not the same as current-year EPS; state which basis triggers use."
    )
    if trailing_eps is not None:
        parts.append(f"Trailing EPS ~{trailing_eps} (GAAP TTM).")
    return " ".join(parts)


def _earnings_catalog_line(row: Dict[str, Any]) -> str:
    period = row.get("period") or "?"
    actual = row.get("actual")
    estimate = row.get("estimate")
    beat = row.get("beat_miss")
    pct = row.get("surprise_percent")
    label = beat or "vs consensus"
    if label == "inline":
        label = "in-line vs consensus"
    pct_s = f", {pct}% vs est" if pct is not None else ""
    return (
        f"{period}: {label} — actual {actual} vs est {estimate}{pct_s} "
        f"(Finnhub consensus; other aggregators may differ)"
    ).strip()


def build_evidence_pack(
    *,
    company_data: Dict[str, Any],
    price_data_6m: List[Dict[str, Any]],
    price_data_long: Optional[List[Dict[str, Any]]],
    news_bundle: Dict[str, Any],
    stock_api: Optional[StockAPI] = None,
) -> Dict[str, Any]:
    stock_api = stock_api or StockAPI()
    ticker = company_data.get("symbol") or ""
    sector = company_data.get("sector") or "N/A"
    company_name = company_data.get("name") or ticker

    company_news = news_bundle.get("company_news") or []
    global_news = news_bundle.get("global_news") or []
    macro_brief_raw = news_bundle.get("macro_brief") or ""

    long_data = price_data_long or price_data_6m
    bench_3m = bench_1y = None
    try:
        spy_long = stock_api.get_historical_data("SPY", months=60)
        if spy_long:
            from .trend_analysis import _closes, period_return_pct

            spy_closes = _closes(spy_long)
            bench_3m = period_return_pct(spy_closes, 63)
            bench_1y = period_return_pct(spy_closes, 252)
    except Exception:
        pass

    raw_info = {}
    try:
        import yfinance as yf

        raw_info = yf.Ticker(ticker).info or {}
    except Exception:
        raw_info = {}

    trend = compute_trend_block(
        long_data,
        info=raw_info,
        benchmark_3m=bench_3m,
        benchmark_1y=bench_1y,
        sector_label=sector,
    )
    stmt = _statement_trends(ticker)
    quarterly = fetch_quarterly_facts(ticker)
    finnhub = fetch_finnhub_extras(ticker)

    peers = finnhub.get("peers") or []
    peer_snapshot = stock_api.get_peer_snapshot(peers[:3])

    guidance_available = bool(
        company_data.get("forward_pe")
        and company_data.get("forward_pe") != "N/A"
    ) or bool(finnhub.get("earnings_surprises"))
    buyback_available = bool(
        raw_info.get("sharesOutstanding")
        and raw_info.get("floatShares")
    ) or _safe_float(raw_info.get("trailingAnnualDividendYield")) is not None

    spot = _resolve_price(company_data, price_data_6m or [])
    target_mean = _safe_float(company_data.get("target_mean_price"))
    upside_pct = None
    if spot and target_mean:
        upside_pct = round((target_mean - spot) / spot * 100, 2)

    peg_raw = raw_info.get("pegRatio")
    peg_ratio = _safe_float(peg_raw)
    trailing_pe_f = _safe_float(company_data.get("pe_ratio"))
    peg_implied_growth_pct = None
    if peg_ratio not in (None, 0) and trailing_pe_f is not None:
        peg_implied_growth_pct = round(trailing_pe_f / peg_ratio, 2)
    peg_ctx = _peg_context(
        peg_raw, company_data.get("pe_ratio"), stmt.get("eps_yoy_pct")
    )
    eps_lane = _yahoo_consensus_eps(ticker, raw_info)
    forward_eps = eps_lane.get("forward_year")
    eps_current_year = eps_lane.get("current_year")
    pe_current_year = eps_lane.get("pe_current_year")
    trailing_eps = _safe_float(raw_info.get("trailingEps"))
    forward_pe_ctx = _forward_pe_context(
        company_data.get("forward_pe"),
        forward_eps,
        trailing_eps,
        eps_current_year=eps_current_year,
        pe_current_year=pe_current_year,
    )
    macro_source = news_bundle.get("global_source") or news_bundle.get("global_news_source") or "none"

    catalog: List[Dict[str, Any]] = [
        _catalog_entry("yahoo.current_price", "Share price (Yahoo / last close)", spot),
        _catalog_entry(
            "yahoo.target_upside_pct",
            "Upside to Street mean target %",
            upside_pct,
        ),
        _catalog_entry("yahoo.revenue_yoy", "Revenue YoY %", stmt.get("revenue_yoy_pct")),
        _catalog_entry(
            "yahoo.revenue_cagr_3y", "Revenue 3y CAGR %", stmt.get("revenue_cagr_3y_pct")
        ),
        _catalog_entry(
            "yahoo.eps_yoy",
            "GAAP diluted EPS YoY % (annual filings)",
            stmt.get("eps_yoy_pct"),
        ),
        _catalog_entry(
            "yahoo.eps_current_year",
            "Current fiscal-year consensus EPS (Yahoo 0y)",
            eps_current_year,
        ),
        _catalog_entry(
            "yahoo.pe_current_year",
            "P/E on current-year consensus EPS (Yahoo)",
            pe_current_year,
        ),
        _catalog_entry(
            "yahoo.margin_direction",
            "Operating margin trend (annual FY filings, not latest quarter)",
            stmt.get("margin_direction"),
        ),
        _catalog_entry(
            "yahoo.q.period_end",
            "Latest reported quarter (yfinance)",
            quarterly.get("period_end"),
        ),
        _catalog_entry(
            "yahoo.q.revenue_yoy_pct",
            "Revenue YoY % (latest quarter vs prior quarter)",
            quarterly.get("revenue_yoy_pct"),
        ),
        _catalog_entry(
            "yahoo.q.op_margin_pct",
            "Operating margin % (latest quarter)",
            quarterly.get("op_margin_pct"),
        ),
        _catalog_entry("yahoo.q.fcf", "Free cash flow (latest quarter)", quarterly.get("fcf")),
        _catalog_entry("yahoo.q.capex", "Capex (latest quarter)", quarterly.get("capex")),
        _catalog_entry(
            "yahoo.q.investment_gains",
            "Investment gains/losses (latest quarter income stmt)",
            quarterly.get("investment_gains"),
        ),
        _catalog_entry(
            "yahoo.q.net_income",
            "Net income (latest quarter)",
            quarterly.get("net_income"),
        ),
        _catalog_entry("yahoo.trailing_pe", "Trailing P/E", company_data.get("pe_ratio")),
        _catalog_entry("yahoo.trailing_eps", "Trailing EPS (GAAP TTM)", trailing_eps),
        _catalog_entry(
            "yahoo.forward_pe",
            "Forward P/E on +1y consensus EPS (Yahoo)",
            company_data.get("forward_pe"),
        ),
        _catalog_entry(
            "yahoo.forward_eps",
            "+1y consensus EPS (Yahoo; not current fiscal year)",
            forward_eps,
        ),
        _catalog_entry(
            "yahoo.forward_pe_context", "Forward P/E basis", forward_pe_ctx
        ),
        _catalog_entry("yahoo.price_to_book", "P/B", company_data.get("price_to_book")),
        _catalog_entry(
            "yahoo.dividend_yield", "Dividend yield", company_data.get("dividend_yield")
        ),
        _catalog_entry("yahoo.street_rec", "Street rec", company_data.get("recommendation")),
        _catalog_entry(
            "yahoo.target_mean", "Street target mean", company_data.get("target_mean_price")
        ),
        _catalog_entry("yahoo.beta", "Beta", raw_info.get("beta")),
        _catalog_entry("yahoo.peg", "PEG (Yahoo)", raw_info.get("pegRatio")),
        _catalog_entry("yahoo.peg_context", "PEG vs EPS growth basis", peg_ctx),
        _catalog_entry("yahoo.ps", "P/S", raw_info.get("priceToSalesTrailing12Months")),
        _catalog_entry("yahoo.ev_ebitda", "EV/EBITDA", raw_info.get("enterpriseToEbitda")),
        _catalog_entry("trend.summary", "Price trend narrative", format_trend_for_prompt(trend)),
        _catalog_entry("trend.rsi", "RSI (14)", trend.get("rsi_14")),
        _catalog_entry(
            "trend.ma_cross",
            "50/200-day moving average cross",
            humanize_trend_field("ma_cross", trend.get("ma_cross")),
        ),
        _catalog_entry(
            "trend.alignment",
            "Horizon trend alignment",
            humanize_trend_field("alignment", trend.get("alignment")),
        ),
        _catalog_entry("guidance.street", "Guidance proxy", "available" if guidance_available else "unavailable", guidance_available),
        _catalog_entry("capital.buyback", "Buyback signal", "available" if buyback_available else "unavailable", buyback_available),
        _catalog_entry("macro.feed", "Macro headline feed", macro_source),
    ]
    if macro_source in ("stub", "cache", "prior_report", "none"):
        catalog.append(
            _catalog_entry(
                "macro.not_live",
                "Macro refresh status",
                "Headlines may be cached or offline; do not state live Treasury yields or Fed odds unless in a cited headline id.",
            )
        )

    news_index: Dict[str, Dict] = {}
    for i, art in enumerate(company_news[:5]):
        eid = f"news.company.{i}"
        desc = (art.get("description") or "")[:220]
        news_index[eid] = {
            "id": eid,
            "title": art.get("title"),
            "description": desc,
            "source": art.get("source"),
            "published_at": art.get("published_at"),
            "url": art.get("url"),
        }
        catalog.append(
            _catalog_entry(
                eid,
                f"Company headline {i + 1} ({art.get('source', 'Finnhub')})",
                f"{art.get('title', '')[:100]} — {desc}".strip(" —"),
            )
        )
    for i, art in enumerate(global_news[:3]):
        eid = f"news.macro.{i}"
        desc = (art.get("description") or "")[:220]
        src = art.get("source") or "Macro"
        news_index[eid] = {
            "id": eid,
            "title": art.get("title"),
            "description": desc,
            "source": src,
            "published_at": art.get("published_at"),
            "url": art.get("url"),
        }
        catalog.append(
            _catalog_entry(
                eid,
                f"Macro headline {i + 1} ({src})",
                f"{art.get('title', '')[:100]} — {desc}".strip(" —"),
            )
        )

    for i, row in enumerate(finnhub.get("earnings_surprises") or []):
        eid = f"finnhub.earnings_surprise.{i}"
        catalog.append(
            _catalog_entry(
                eid,
                "Earnings vs consensus (Finnhub)",
                _earnings_catalog_line(row),
            )
        )

    for i, peer in enumerate(peer_snapshot):
        eid = f"peer.{i}"
        catalog.append(_catalog_entry(eid, f"Peer {peer.get('symbol')}", peer.get("summary")))

    present = sum(1 for c in catalog if c.get("available", True) and c.get("value") not in (None, "", "unavailable", "N/A"))
    expected = len(catalog)

    gaps = {
        "guidance": not guidance_available and not _headline_hits(company_news, _FIN_GUIDANCE),
        "buyback": not buyback_available and not _headline_hits(company_news, _FIN_BUYBACK),
    }

    prompt_text = format_evidence_prompt(
        company_data=company_data,
        catalog=catalog,
        trend=trend,
        peers=peer_snapshot,
        finnhub=finnhub,
        macro_brief=macro_brief_raw,
    )

    return {
        "ticker": ticker,
        "company_name": company_name,
        "catalog": catalog,
        "news_index": news_index,
        "trend": trend,
        "statement_trends": stmt,
        "finnhub": finnhub,
        "peer_snapshot": peer_snapshot,
        "gaps": gaps,
        "issuer_web_hits": [],
        "book_sources": [],
        "evidence_present": present,
        "evidence_expected": expected,
        "prompt_text": prompt_text,
        "macro_brief_raw": macro_brief_raw,
        "global_news_source": macro_source,
        "spot_price": spot,
        "target_upside_pct": upside_pct,
        "peg_ratio": peg_ratio,
        "peg_implied_growth_pct": peg_implied_growth_pct,
        "peg_context": peg_ctx,
    }


def format_evidence_prompt(
    *,
    company_data: Dict[str, Any],
    catalog: List[Dict],
    trend: Dict,
    peers: List[Dict],
    finnhub: Dict,
    macro_brief: str,
) -> str:
    lines = [
        f"EVIDENCE CATALOG for {company_data.get('name')} ({company_data.get('symbol')})",
        "Use only these facts; cite evidence_ids in claims.",
        "Price and upside must use yahoo.current_price / yahoo.target_mean / yahoo.target_upside_pct.",
        "Forward P/E: cite yahoo.forward_pe, yahoo.forward_eps (+1y), yahoo.eps_current_year, yahoo.forward_pe_context.",
        "Statement EPS YoY is GAAP filings; may differ from adjusted EPS in earnings calls.",
        "Earnings beats/misses only from finnhub.earnings_surprise.*.",
        "Margin trend is from annual filings; quarter-level margin pressure must come from news.company.* if mentioned.",
        "Macro claims must cite news.macro.* ids when naming a forecast or headline; align macro_view with those headlines.",
        "",
    ]
    for row in catalog:
        if not row.get("available", True):
            continue
        val = row.get("value")
        if val in (None, "", "N/A"):
            continue
        lines.append(f"- [{row['id']}] {row['label']}: {val}")
    if peers:
        lines.append("")
        lines.append("PEERS:")
        for p in peers:
            lines.append(f"- [{p.get('evidence_id', p.get('symbol'))}] {p.get('summary')}")
    if finnhub.get("earnings_surprises"):
        lines.append("")
        lines.append("RECENT EARNINGS VS ESTIMATE:")
        for i, row in enumerate(finnhub["earnings_surprises"][:3]):
            lines.append(
                f"- [finnhub.earnings_surprise.{i}] {_earnings_catalog_line(row)}"
            )
    lines.append("")
    lines.append("TREND (historical, not a forecast):")
    lines.append(format_trend_for_prompt(trend))
    if macro_brief:
        lines.append("")
        lines.append(f"MACRO DIGEST (Tavily): {macro_brief[:400]}")
    return "\n".join(lines)[:4800]
