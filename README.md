# StockWellness

Flask app: one ticker → scrollable equity brief (Yahoo fundamentals, Finnhub + Tavily news, AWS book RAG, Claude **BUY / HOLD / SELL**). Educational only — not financial advice.

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp env_template.txt .env   # add API keys
PORT=5055 python app.py
```

Open `http://127.0.0.1:5055/` or `/?ticker=MSFT`.

## Production (Render)

`Dockerfile` runs Gunicorn. Set `FLASK_ENV=production`, a strong `SECRET_KEY`, and the keys in `env_template.txt` in the host environment.

## Environment variables

| Variable | Purpose |
|----------|---------|
| `ANTHROPIC_API_KEY` | Claude analysis + news themes |
| `FINNHUB_API_KEY` | Company news |
| `TAVILY_API_KEY` | Macro brief + articles |
| `NEW_NEWS_API_KEY` or `NEWS_API_KEY` | NewsData.io fallback |
| `NEWS_SKIP_NEWSDATA` | Set `1` to skip NewsData (uses cached/stub macro; use when rate-limited) |
| `NEWSDATA_COOLDOWN_HOURS` | After a rate limit, local cache skips NewsData for this many hours (default 48) |
| `STOCKWELLNESS_SEMANTIC_API_URL` | Optional book RAG API Gateway override |
| `SECRET_KEY` | Flask secret (required in production) |

## Routes

| Route | Role |
|-------|------|
| `GET /` | Home + report UI |
| `POST /analyze` | Full brief JSON |
| `GET /about` | Pipeline + sources |
| `GET /health` | Key / service checks |
| `GET /stats` | Fulfilled analysis counter |

## Layout

```
app.py
utils/           # APIs, cache, LLM, RAG filters
templates/       # Jinja
static/          # script.js, report-ui.css, book covers
lambda_deploy/   # Book search Lambda (deploy separately; corpus on S3)
```

Book RAG deploy notes: `LAMBDA_DEPLOYMENT.md`.