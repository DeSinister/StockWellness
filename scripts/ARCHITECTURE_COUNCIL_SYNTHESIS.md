# Architecture council synthesis (2026-12-30)

Seven reviewers read **StockWellness pipeline code + README** (not a single ticker report).

**Caveat:** That run used a **single model family** for all seven lenses — treat scores below as brainstorming only. Re-run with `scripts/council_personas.json` (heterogeneous models) and **fixtures** for gates.

## Consensus

- **Keep:** Evidence pack as contract, two-call LLM (memo → verdict), server `grounded_fields`, news fallback ladder, `macro_filters`, citation gate.
- **Gap:** Diagram ended at `brief_quality` → UI with **no publish certification**. BUY/HOLD/SELL can display while claims are stripped or headlines uncited.
- **Not for prod:** Multi-agent debate on every `/analyze` (use offline council in `AGENT_COUNCIL.md`).

## Council scores (design, 1–5)

| Lens | Groundedness / gate strength |
|------|------------------------------|
| Evidence catalog | 4 — dual EPS lanes; weak quarterly/FCF |
| LLM orchestration | 4 — split brain: macro server-owned, valuation prose LLM |
| News ingestion | 5 grounding of feed metadata |
| Verification | 2 soundness until `publish_gate` |
| Red team | 1–2 on adversarial “institutional sign-off” |
| UX contract | 2 client duplicates chip labels; warnings invisible |

## Debate summary

| Issue | Resolution direction |
|-------|---------------------|
| `enforce_citations` vs soundness | Add **`publish_gate`** (`ok` / `degraded` / `blocked`) |
| Leaked prompt text in macro | **Display copy** in `grounded_fields` + `brief_quality` |
| Company news hygiene | **`prepare_company_display`** (future), mirror macro |
| Quarterly FCF/capex | **Catalog fields** from yfinance quarterly, not more LLM |
| Structured outputs | Pydantic / API JSON schema for memo + verdict (future) |
| Render cache | `STOCKWELLNESS_CACHE_DIR` on persistent disk |

## Implemented from council (same day)

- `utils/brief_quality.py` — coverage + prose audits  
- `utils/publish_gate.py` — `brief_status` ok / degraded / blocked; blocked → **No rating** (not HOLD)  
- `scripts/test_user_facing_prose.py`  
- UI `#publishGateBanner` for degraded/blocked  
- `scripts/ARCHITECTURE_COUNCIL_SYNTHESIS.md` (this file)  

## Next tranche

1. Server templates for `valuation_view` / `price_action_view` from `valuation_basis`  
2. Quarterly catalog block + widen trigger whitelist after IDs exist  
3. `NewsBundle` TypedDict + company filter symmetry  
4. API exposes chip labels; strip `metric_id` from investor JSON  
5. Memo observation citation gate (optional)

---

## Heterogeneous council (2026-12-30 evening)

Seven Cursor Task reviewers (`scripts/council_reviews/*.json`). Models: **gemini-4-neon-medium**, **claude-opus-5-6-high**, **grok-4.7-high**, **claude-sonnet-5-6-max**, **gpt-6.3-astra-medium**, **claude-fable-5-2-medium**, **muse-wonder-1.0-medium**.

| Persona | Model | Scores (C/Cor/R/Gr) |
|---------|-------|---------------------|
| Growth | gemini-4-neon-medium | 3 / 2 / 4 / 4 |
| Value | claude-opus-5-6-high | 2 / 2 / 4 / 3 |
| Macro | grok-4.7-high | 3 / 2 / 3 / 3 |
| Risk | claude-sonnet-5-6-max | 2 / 2 / 3 / 3 |
| Earnings | gpt-6.3-astra-medium | 3 / 3 / 5 / 3 |
| Ops/cash | claude-fable-5-2-medium | 2 / 2 / 4 / 3 |
| Retail UX | muse-wonder-1.0-medium | 3 / 3 / 4 / 3 |

**Cross-model P0 backlog** (independent reviewers; validate with fixtures before shipping):

1. **Withhold scrub is incomplete** — `valuation_basis` / `research_memo` / target UI paths still leak targets or advice when `verdict_withheld` ([Value](d7caa4ae-d5f2-495c-b2c5-bb0311bdf844), [Retail](9b7ca800-9802-4e38-a360-b96d1810615c)).
2. **Quarterly growth/cash catalog is wrong or uncitable** — QoQ mislabeled YoY, FCF=OCF fallback, investment-gains row pick, dollar amounts fail citation gate ([Growth](363f8268-1392-4814-bd72-e88222eac0d4), [Ops/cash](170ec6ba-1e91-4007-96b8-37c66a094da9)).
3. **Gate self-sabotage** — empty-trigger fallback writes `yahoo.*` into `change_the_call` → `block:leaked_internal_text` ([Value](d7caa4ae-d5f2-495c-b2c5-bb0311bdf844), [Retail](9b7ca800-9802-4e38-a360-b96d1810615c)).
4. **`suppress_valuation_multiples` is a no-op** in UI; degraded P/E prose can still publish ([Value](d7caa4ae-d5f2-495c-b2c5-bb0311bdf844), [Ops/cash](170ec6ba-1e91-4007-96b8-37c66a094da9)).
5. **Material-news rule too weak** + company headlines truncated out of verdict prompt ([Risk](ab082e5d-0b5c-4c3c-bec9-7095172c8720)).
6. **Macro section IV vs `macro_view` diverge**; stub/cache tape treated as live ([Macro](d53f5430-e3f5-48fb-a5da-1ea98b013554)).

Re-merge: `python3 scripts/merge_council_reviews.py`