# Architecture council synthesis (2026-12-30)

Seven reviewers read **StockWellness pipeline code + README** (not a single ticker report).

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
- `utils/publish_gate.py` — `brief_status` ok / degraded / blocked; HOLD when blocked  
- `scripts/test_user_facing_prose.py`  
- UI `#publishGateBanner` for degraded/blocked  
- `scripts/ARCHITECTURE_COUNCIL_SYNTHESIS.md` (this file)  

## Next tranche

1. Server templates for `valuation_view` / `price_action_view` from `valuation_basis`  
2. Quarterly catalog block + widen trigger whitelist after IDs exist  
3. `NewsBundle` TypedDict + company filter symmetry  
4. API exposes chip labels; strip `metric_id` from investor JSON  
5. Memo observation citation gate (optional)