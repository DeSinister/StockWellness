from flask import Flask, render_template, request, jsonify
import os
import json
import plotly
import plotly.graph_objs as go
from datetime import datetime
import logging
from dotenv import load_dotenv

from utils.stock_api import StockAPI
from utils.news_api import NewsAPI
from utils.cache import SimpleCache
from utils.request_stats import get_request_stats, increment_analyze_fulfilled
from utils.llm_client_lambda_api import LambdaAPILLMClient as LLMClient
from utils.claude_model import AnalysisUnavailableError
from utils.ticker import is_valid_ticker_symbol, normalize_ticker
from utils.json_safe import sanitize_for_json

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

os.environ.setdefault("FLASK_SKIP_DOTENV", "1")
try:
    load_dotenv()
except OSError as dotenv_err:
    logger.warning("Could not read .env file (skipping): %s", dotenv_err)

_DEFAULT_SECRET = 'dev-secret-key-change-in-production'


def _validate_production_config():
    if os.getenv('FLASK_ENV', '').strip().lower() != 'production':
        return
    secret = os.getenv('SECRET_KEY', '')
    if not secret or secret == _DEFAULT_SECRET:
        raise RuntimeError(
            'SECRET_KEY must be set to a non-default value when FLASK_ENV=production'
        )


_validate_production_config()

app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY', _DEFAULT_SECRET)

stock_api = StockAPI()
news_api = NewsAPI()
cache = SimpleCache()

CACHE_SCHEMA = 'v4-json-safe'


def _jsonify_fulfilled_analysis(payload):
    try:
        increment_analyze_fulfilled()
    except Exception as stat_err:
        logger.warning("Could not update analyze request counter: %s", stat_err)
    return jsonify(sanitize_for_json(payload))


def _normalize_env(val: str) -> str:
    val = (val or '').strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
        val = val[1:-1].strip()
    return val


def _env_key_ok(name: str, *, placeholder: str | None = None) -> bool:
    val = _normalize_env(os.getenv(name) or '')
    if not val:
        return False
    if placeholder and val == placeholder:
        return False
    return True


def _rag_url_configured() -> bool:
    return bool((os.getenv('STOCKWELLNESS_SEMANTIC_API_URL') or '').strip()) or True


POPULAR_TICKERS = [
    ('AAPL', 'Apple Inc.'),
    ('MSFT', 'Microsoft Corporation'),
    ('GOOGL', 'Alphabet Inc.'),
    ('AMZN', 'Amazon.com Inc.'),
    ('TSLA', 'Tesla Inc.'),
    ('META', 'Meta Platforms Inc.'),
    ('NVDA', 'NVIDIA Corporation'),
    ('NFLX', 'Netflix Inc.'),
    ('SPY', 'SPDR S&P 500 ETF Trust'),
    ('QQQ', 'Invesco QQQ Trust')
]


@app.route('/')
def index():
    try:
        preview = normalize_ticker(
            request.args.get('preview') or request.args.get('ticker') or ''
        )
        if preview and not is_valid_ticker_symbol(preview):
            preview = ''
        return render_template(
            'index.html',
            popular_tickers=POPULAR_TICKERS,
            preview_ticker=preview,
        )
    except Exception as e:
        logger.error(f"Error rendering index page: {str(e)}")
        return f"Error rendering page: {str(e)}", 500


@app.route('/analyze', methods=['POST'])
def analyze_stock():
    try:
        ticker = normalize_ticker(request.form.get('ticker', ''))

        if not ticker:
            return jsonify({'error': 'Please provide a stock ticker symbol.'}), 400

        if not is_valid_ticker_symbol(ticker):
            return jsonify({'error': f'Invalid ticker symbol: {ticker}'}), 400

        if not stock_api.validate_ticker(ticker):
            return jsonify({'error': f'Invalid ticker symbol: {ticker}'}), 400

        cache_key = {
            'ticker': ticker,
            'date': datetime.now().strftime('%Y-%m-%d'),
            'type': 'full_analysis',
            'schema': CACHE_SCHEMA,
        }

        cached_result = cache.get(cache_key)
        if cached_result:
            logger.info(f"Returning cached analysis for {ticker}")
            return _jsonify_fulfilled_analysis(cached_result)

        logger.info(f"Fetching stock data for {ticker}")
        company_data = stock_api.get_company_info(ticker)
        if not company_data:
            return jsonify({'error': f'Failed to fetch company data for {ticker}'}), 500

        price_data = stock_api.get_historical_data(ticker, months=6)
        if not price_data:
            return jsonify({'error': f'Failed to fetch price data for {ticker}'}), 500

        price_chart = create_price_chart(price_data, company_data['name'])

        news_bundle = news_api.fetch_news_bundle(
            ticker,
            sector=company_data.get('sector', 'N/A'),
            company_name=company_data.get('name', ''),
        )

        logger.info(f"Getting enhanced RAG analysis for {ticker}")
        try:
            llm_client = LLMClient()
            analysis = llm_client.get_stock_analysis(company_data, price_data, news_bundle)
        except AnalysisUnavailableError as e:
            logger.error("LLM analysis unavailable: %s", e)
            return jsonify({'error': str(e)}), 503

        result = {
            'success': True,
            'ticker': ticker,
            'company_data': company_data,
            'price_data': price_data,
            'analysis': analysis,
            'chart_data': price_chart,
            'generated_at': datetime.now().isoformat()
        }

        rag_ok = (
            not analysis.get('rag_api_failed')
            and analysis.get('rag_had_usable_sources')
        )
        if rag_ok:
            cache.set(cache_key, result, expiry_hours=1)

        logger.info(f"Successfully completed analysis for {ticker}")
        return _jsonify_fulfilled_analysis(result)

    except Exception as e:
        logger.error(f"Error in analyze_stock: {str(e)}")
        return jsonify({'error': f'An unexpected error occurred: {str(e)}'}), 500


def create_price_chart(price_data, company_name):
    try:
        if not price_data or len(price_data) == 0:
            logger.warning("No price data available for chart")
            return None

        import math

        dates = []
        closes = []
        for entry in price_data:
            close = entry.get('close')
            try:
                c = float(close)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(c):
                continue
            dates.append(entry['date'])
            closes.append(c)
        if not dates:
            return None

        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=dates,
            y=closes,
            mode='lines',
            name='Close Price',
            line=dict(color='#1f77b4', width=2),
            hovertemplate='<b>Date:</b> %{x}<br><b>Price:</b> $%{y:.2f}<extra></extra>'
        ))

        fig.update_layout(
            title=f'{company_name} - 6 Month Price History',
            xaxis_title='Date',
            yaxis_title='Price ($)',
            template='plotly_white',
            height=400,
            showlegend=True,
            hovermode='x unified'
        )

        return json.dumps(fig, cls=plotly.utils.PlotlyJSONEncoder)

    except Exception as e:
        logger.error(f"Error creating price chart: {str(e)}")
        return None


@app.route('/stats')
def request_stats():
    try:
        return jsonify(get_request_stats())
    except Exception as e:
        logger.error(f"Error reading request stats: {str(e)}")
        return jsonify({'error': str(e)}), 500


@app.route('/about')
def about():
    try:
        return render_template('about.html')
    except Exception as e:
        logger.error(f"Error rendering about page: {str(e)}")
        return f"Error rendering about page: {str(e)}", 500


@app.route('/health')
def health_check():
    try:
        newsdata_ok = _env_key_ok('NEW_NEWS_API_KEY') or _env_key_ok('NEWS_API_KEY')
        services_status = {
            'stock_api': True,
            'anthropic': _env_key_ok('ANTHROPIC_API_KEY', placeholder='your_anthropic_api_key_here'),
            'finnhub': _env_key_ok('FINNHUB_API_KEY'),
            'tavily': _env_key_ok('TAVILY_API_KEY'),
            'newsdata_fallback': newsdata_ok,
            'book_rag': _rag_url_configured(),
            'cache': True,
        }
        all_critical = all([
            services_status['anthropic'],
            services_status['finnhub'],
            services_status['tavily'],
            services_status['book_rag'],
        ])
        cache_stats = cache.get_cache_stats()

        return jsonify({
            'status': 'healthy' if all_critical else 'degraded',
            'services': services_status,
            'cache_stats': cache_stats,
            'request_stats': get_request_stats(),
            'timestamp': datetime.now().isoformat()
        })

    except Exception as e:
        logger.error(f"Health check failed: {str(e)}")
        return jsonify({'status': 'unhealthy', 'error': str(e)}), 500


@app.route('/favicon.ico')
def favicon():
    return '', 204


if __name__ == '__main__':
    required_env_vars = [
        'ANTHROPIC_API_KEY',
        'FINNHUB_API_KEY',
        'TAVILY_API_KEY',
    ]
    missing_vars = [var for var in required_env_vars if not os.getenv(var)]

    if missing_vars:
        logger.warning(f"Missing environment variables: {missing_vars}")
        logger.warning("Some features may not work properly. Please check your .env file.")

    port = int(os.getenv('PORT', 8080))
    host = os.getenv('FLASK_RUN_HOST', '0.0.0.0')
    debug = os.getenv('FLASK_DEBUG', 'False').lower() == 'true'

    app.run(debug=debug, host=host, port=port)