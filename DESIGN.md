# StockWellness design system

**Status:** Canonical UI **v3** (landing desk + scrollable brief) — locked 2026-11-29.  
**World:** Institutional light + editorial serif for recruiters reviewing an ML portfolio demo.

## Typography

| Role | Face | Weight |
|------|------|--------|
| Display / report titles | Source Serif 4 | 600–700 |
| UI / body | Source Sans 3 | 400–600 |

Avoid Inter, purple gradients, and generic “AI SaaS” hero patterns.

## Color

| Token | Value | Use |
|-------|-------|-----|
| Canvas | `#f0f1f4` | Page background |
| Paper | `#ffffff` | Desk sheet, brief body |
| Ink | `#1c1917` | Body text |
| Ink bar | `#0f172a` | Command bar, aside, verdict band, footer |
| Muted | `#57534e` | Secondary text |
| Rule | `#d6d3d1` | Borders, rules |
| Accent | `#1e40af` | Links, CTA, ticker highlight |
| Verdict | green / amber / red tints | `.recommendation-badge` only |

## Surfaces

### Home — landing desk (`sw-desk`)

- Full-viewport **desk**: ruled canvas, gradient accent bar, white **sheet** (form + headline).
- **Command row**: ink bar with `$` + ticker + Run analysis.
- **Aside**: navy checklist with **bullets only** (no Roman numerals — those exist only in the report).
- **Ticker chips**: pill buttons (max 6 on home).
- **Demo** (local only): banner + fixtures for MSFT/AAPL UI work.

### Report — brief document (`sw-brief`)

After analyze: one paper column, sections **I–VI**:

| # | Section |
|---|---------|
| I | Recommendation & thesis (navy verdict band) |
| II | Fundamentals & market data |
| III | Issuer headlines (Finnhub) |
| IV | Macro & sector tape (Tavily) |
| V | Classic texts (RAG) |
| VI | Source list |

### Shared chrome

- Fixed nav + page shell with footer pinned to bottom.
- About (`/about`): navy rail + reading column; hero architecture diagram (zoom dialog), pipeline map links to demo, scrollable book shelf.

## Motion

- One focus lift on command row (`focus-within`).
- Progress bar eases on load; respect `prefers-reduced-motion`.
- No AOS, carousel, or card tilt.

## Source of truth

| Asset | Role |
|-------|------|
| `static/css/report-ui.css` | **All** app styles |
| `templates/base.html` | Shell, nav, footer |
| `templates/index.html` | Desk + brief markup |
| `static/js/script.js` | Analyze flow + report render |
| `static/fixtures/demo-reports.json` | MSFT/AAPL UI fixtures |

`static/css/style.css` is **archived** — not linked anywhere; do not restore for home or report.