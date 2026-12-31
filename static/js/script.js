// Modern StockWellness Interactive JavaScript

document.addEventListener('DOMContentLoaded', function() {
    initializeApp();
});

// Application State
const appState = {
    isLoading: false,
    currentAnalysis: null,
    loadingSteps: [
        'Fetching market data and price history…',
        'Loading company news (Finnhub) and macro context (Tavily)…',
        'Building evidence pack and book search…',
        'Matching books and synthesizing verdict…'
    ],
    currentStep: 0,
    currentNewsIndex: 0, // For news carousel
    loadingElapsedInterval: null,
    pipelineProgressInterval: null,
    loadingStartMs: null,
    lastTicker: ''
};

const TICKER_PATTERN = /^[A-Z][A-Z0-9.\-]{0,9}$/;

function isValidTickerInput(ticker) {
    return TICKER_PATTERN.test(String(ticker || '').toUpperCase().trim());
}

function normalizeTickerInput(raw) {
    return String(raw || '').toUpperCase().replace(/[^A-Z0-9.\-]/g, '');
}

function macroSourceLabel(sourceKey) {
    const key = (sourceKey || 'none').toLowerCase();
    if (key === 'tavily') return 'Tavily · macro brief & articles';
    if (key === 'newsdata') return 'NewsData · macro headlines';
    return 'Macro context unavailable for this run';
}

// Initialize Application
async function initializeApp() {
    const cfg = window.SW_CONFIG || {};
    const params = new URLSearchParams(window.location.search);
    setupFormHandlers();
    setupTickerChips();
    setupInteractiveElements();
    setupScrollAnimations();
    if (document.body.classList.contains('sw-page-about')) {
        setupAboutPage();
    }

    const previewRaw = normalizeTickerInput(
        cfg.previewTicker || params.get('preview') || params.get('ticker') || ''
    );
    const preview = isValidTickerInput(previewRaw) ? previewRaw : '';
    if (preview) {
        const input = document.getElementById('tickerInput');
        if (input) input.value = preview;
        requestAnimationFrame(() => {
            startAnalysis(preview);
        });
    }
}

// Setup Form Handlers
function setupFormHandlers() {
    const form = document.getElementById('analysisForm');
    if (!form) return;
    const tickerInput = document.getElementById('tickerInput');
    const analyzeBtn = form.querySelector('.btn-analyze');
    
    form.addEventListener('submit', function(e) {
        e.preventDefault();
        
        const ticker = normalizeTickerInput(tickerInput.value);
        tickerInput.value = ticker;
        if (!ticker) {
            showDeskError('Enter a ticker symbol to run the report.');
            return;
        }

        if (!isValidTickerInput(ticker)) {
            showDeskError('Use a valid ticker (letters, numbers, . or -, up to 10 characters).');
            return;
        }
        
        startAnalysis(ticker);
    });
    
    // Real-time validation
    tickerInput.addEventListener('input', function(e) {
        let value = normalizeTickerInput(e.target.value);
        e.target.value = value;
        clearAnalysisError();

        // Add visual feedback
        if (value.length > 0) {
            e.target.classList.add('has-value');
        } else {
            e.target.classList.remove('has-value');
        }
    });
    
    // Focus animations
    tickerInput.addEventListener('focus', function() {
        this.parentElement.classList.add('focused');
    });
    
    tickerInput.addEventListener('blur', function() {
        this.parentElement.classList.remove('focused');
    });
}

// Setup Ticker Chips
function setupTickerChips() {
    const tickerChips = document.querySelectorAll('.ticker-chip');
    const tickerInput = document.getElementById('tickerInput');
    
    tickerChips.forEach(chip => {
        chip.addEventListener('click', function() {
            const ticker = this.dataset.ticker;
            tickerInput.value = ticker;
            
            // Add selected animation
            this.classList.add('selected');
            setTimeout(() => this.classList.remove('selected'), 300);
            
            // Start analysis
            startAnalysis(ticker);
        });
    });
}

// Setup Interactive Elements
function setupInteractiveElements() {
    // Floating elements animation
    animateFloatingElements();
    
    // Hero stats counter animation
    animateStatsCounters();
    
    // Parallax effect for hero background
    setupParallaxEffect();
    
    // Interactive hover effects
    setupHoverEffects();
}

// Start Stock Analysis
function startAnalysis(ticker) {
    if (appState.isLoading) return;
    
    appState.isLoading = true;
    appState.currentStep = 0;
    
    clearAnalysisError();
    appState.lastTicker = ticker;
    hideResultsSections();
    
    // Update UI to loading state
    showLoadingState();
    scrollToResults();
    
    // Start loading animation
    startLoadingAnimation();
    
    // Make API request
    performAnalysis(ticker);
}

function setReportChromeActive(active) {
    document.body.classList.toggle('sw-report-active', Boolean(active));
}

// Show Loading State
function showLoadingState() {
    setReportChromeActive(true);
    const resultsSection = document.getElementById('resultsSection');
    const loadingState = document.getElementById('loadingState');
    const resultsContent = document.getElementById('resultsContent');
    const analyzeBtn = document.querySelector('.btn-analyze');
    
    // Show results section
    const reportDocument = document.getElementById('reportDocument');
    if (resultsSection) resultsSection.style.display = 'block';
    if (loadingState) loadingState.style.display = 'flex';
    if (reportDocument) reportDocument.style.display = 'none';
    if (resultsContent) resultsContent.style.display = 'none';
    
    // Update button state
    if (analyzeBtn) {
        analyzeBtn.classList.add('loading');
        analyzeBtn.disabled = true;
    }
    
}

function stopLoadingElapsedTimer() {
    if (appState.loadingElapsedInterval) {
        clearInterval(appState.loadingElapsedInterval);
        appState.loadingElapsedInterval = null;
    }
    if (appState.pipelineProgressInterval) {
        clearInterval(appState.pipelineProgressInterval);
        appState.pipelineProgressInterval = null;
    }
}

function setPipelineProgress(percent) {
    const bar = document.getElementById('pipelineProgressBar');
    const wrap = document.getElementById('pipelineProgressWrap');
    const clamped = Math.min(100, Math.max(0, percent));
    if (bar) bar.style.width = `${clamped}%`;
    if (wrap) wrap.setAttribute('aria-valuenow', String(Math.round(clamped)));
}

function renderPipelineSteps(activeIndex) {
    const list = document.getElementById('pipelineStepsList');
    if (!list) return;
    list.innerHTML = '';
    appState.loadingSteps.forEach((label, i) => {
        const li = document.createElement('li');
        li.className = 'sw-pipeline-step';
        if (i < activeIndex) li.classList.add('done');
        if (i === activeIndex) li.classList.add('active');
        li.textContent = label;
        list.appendChild(li);
    });
}

function startLoadingAnimation() {
    const loadingSteps = document.getElementById('loadingSteps');
    const loadingElapsed = document.getElementById('loadingElapsed');
    stopLoadingElapsedTimer();
    appState.currentStep = 0;
    setPipelineProgress(4);
    renderPipelineSteps(0);
    if (loadingSteps) loadingSteps.textContent = appState.loadingSteps[0];

    appState.loadingStartMs = Date.now();
    if (loadingElapsed) {
        loadingElapsed.textContent = '0s elapsed';
        appState.loadingElapsedInterval = setInterval(() => {
            const sec = Math.floor((Date.now() - appState.loadingStartMs) / 1000);
            loadingElapsed.textContent = `${sec}s elapsed`;
        }, 1000);
    }

    // Advance stages while waiting; cap at 88% until the API returns
    appState.pipelineProgressInterval = setInterval(() => {
        const sec = Math.floor((Date.now() - appState.loadingStartMs) / 1000);
        const stage = Math.min(appState.loadingSteps.length - 1, Math.floor(sec / 18));
        if (stage !== appState.currentStep) {
            appState.currentStep = stage;
            renderPipelineSteps(stage);
            if (loadingSteps) loadingSteps.textContent = appState.loadingSteps[stage];
        }
        const estProgress = Math.min(88, 8 + sec * 1.1);
        setPipelineProgress(estProgress);
    }, 1000);
}

function completePipelineProgress() {
    setPipelineProgress(100);
    renderPipelineSteps(appState.loadingSteps.length);
    const loadingSteps = document.getElementById('loadingSteps');
    if (loadingSteps) loadingSteps.textContent = 'Report ready.';
}

// Perform Analysis API Call
async function performAnalysis(ticker) {
    try {
        // Make API call
        const formData = new FormData();
        formData.append('ticker', ticker);
        
        const response = await fetch('/analyze', {
            method: 'POST',
            body: formData
        });
        
        if (!response.ok) {
            throw new Error(`HTTP error! status: ${response.status}`);
        }
        
        const data = await response.json();
        
        if (data.error) {
            throw new Error(data.error);
        }
        
        // Simulate minimum loading time for better UX
        await new Promise(resolve => setTimeout(resolve, 400));
        
        completePipelineProgress();
        displayResults(data);
        
    } catch (error) {
        console.error('Analysis error:', error);
        showError(friendlyAnalysisError(error));
    } finally {
        appState.isLoading = false;
        resetLoadingState();
    }
}

// Display Results
function displayResults(data) {
    console.log('Displaying results:', data);
    
    try {
        setReportChromeActive(true);
        clearAnalysisError();
        const resultsSection = document.getElementById('resultsSection');
        const resultsContent = document.getElementById('resultsContent');
        const reportDocument = document.getElementById('reportDocument');
        
        resultsSection.style.display = 'block';
        const loadingStateEl = document.getElementById('loadingState');
        if (loadingStateEl) loadingStateEl.style.display = 'none';
        if (reportDocument) reportDocument.style.display = 'block';
        resultsContent.style.display = 'block';
        
        // Show individual sections
        const priceSection = document.querySelector('.price-performance-section');
        const literatureSection = document.querySelector('.literature-insights-section');
        const referencesSection = document.querySelector('.sources-references-section');
        
        const companySection = document.querySelector('.company-context-section');
        if (priceSection) priceSection.classList.add('show');
        if (companySection) companySection.classList.add('show');
        document.querySelectorAll('.global-context-section').forEach((el) => el.classList.add('show'));
        if (referencesSection) referencesSection.classList.add('show');

        
        // Display each component
        try { displayStoryHeader(data); } catch (e) { console.error('Error in displayStoryHeader:', e); }
        try { displayRecommendation(data); } catch (e) { console.error('Error in displayRecommendation:', e); }
        try { displayDetailedAnalysis(data); } catch (e) { console.error('Error in displayDetailedAnalysis:', e); }
        try { 
            console.log('Chart data being passed:', data.chart_data); 
            displayPriceChart(data.chart_data); 
        } catch (e) { console.error('Error in displayPriceChart:', e); }
        try { displayCompanyNews(data.analysis.rag_context); } catch (e) { console.error('Error in displayCompanyNews:', e); }
        try { displayGlobalContext(data.analysis.rag_context); } catch (e) { console.error('Error in displayGlobalContext:', e); }
        let showLiterature = false;
        try {
            showLiterature = displayLiteratureContext(data.analysis.rag_context);
            if (literatureSection) {
                if (showLiterature) {
                    literatureSection.style.display = '';
                    literatureSection.classList.add('show');
                } else {
                    literatureSection.classList.remove('show');
                    literatureSection.style.display = 'none';
                }
            }
        } catch (e) { console.error('Error in displayLiteratureContext:', e); }
        updateReportSectionNumerals(showLiterature);
        try { displayReferences(data); } catch (e) { console.error('Error in displayReferences:', e); }
        
        
        console.log('Results display completed successfully');
        
    } catch (error) {
        console.error('Error in displayResults:', error);
        showError('Failed to display analysis results. Please try again.');
    } finally {
        resetLoadingState();
    }
}

// Display Story Header
function displayStoryHeader(data) {
    const tickerEl = document.getElementById('reportTicker');
    const nameEl = document.getElementById('companyName');
    const priceEl = document.getElementById('reportPrice');
    const tsEl = document.getElementById('analysisTimestamp');
    const cd = data.company_data || {};
    if (tickerEl) tickerEl.textContent = appState.lastTicker || cd.symbol || 'N/A';
    if (nameEl) nameEl.textContent = cd.name || 'N/A';
    if (priceEl) {
        let price = '';
        if (cd.current_price_display) {
            const raw = String(cd.current_price_display).trim();
            price = raw.startsWith('$') ? raw : `$${raw}`;
        } else if (cd.current_price != null && cd.current_price !== '') {
            const num = Number(cd.current_price);
            if (!Number.isNaN(num)) price = `$${num.toFixed(2)}`;
        } else if (data.evidence_snapshot && data.evidence_snapshot.spot_price != null) {
            price = `$${Number(data.evidence_snapshot.spot_price).toFixed(2)}`;
        }
        priceEl.textContent = price;
        priceEl.hidden = !price;
    }
    if (tsEl) tsEl.textContent = formatTimestamp(data.generated_at);
    const companySrc = document.getElementById('companyNewsSourceLabel');
    if (companySrc) {
        const sym = (appState.lastTicker || cd.symbol || '').toUpperCase();
        companySrc.textContent = sym ? `Finnhub · ${sym}` : 'Finnhub · company news';
    }
}



function formatStreetPrice(value) {
    if (value === null || value === undefined || value === '' || value === 'N/A') return null;
    const num = typeof value === 'number' ? value : parseFloat(String(value).replace(/[$,]/g, ''));
    if (Number.isNaN(num)) return null;
    return `$${num.toFixed(2)}`;
}

function formatStreetTargetMean(companyData) {
    if (!companyData) return 'N/A';
    return formatStreetPrice(companyData.target_mean_price) || 'N/A';
}

function formatStreetTargetRange(companyData) {
    if (!companyData) return '';
    const low = formatStreetPrice(companyData.target_low_price);
    const high = formatStreetPrice(companyData.target_high_price);
    if (low && high) return `${low} - ${high}`;
    return '';
}

// Display Recommendation
function displayRecommendation(payload) {
    const analysis = payload && payload.analysis ? payload.analysis : payload;
    const companyData = payload && payload.company_data ? payload.company_data : null;
    console.log('Displaying recommendation:', analysis);
    
    try {
        // Get DOM elements
        const recommendationText = document.getElementById('recommendationText');
        const priceTarget = document.getElementById('priceTarget');
        const recommendationBadge = document.querySelector('.recommendation-badge');
        
        if (!recommendationText || !priceTarget || !recommendationBadge) {
            throw new Error('Required DOM elements not found');
        }
        
        // If analysis is a string (raw JSON), try to parse it
        if (typeof analysis === 'string') {
            console.log('Analysis is string, attempting to parse:', analysis);
            try {
                analysis = JSON.parse(analysis);
            } catch (e) {
                console.error('Failed to parse analysis JSON:', e);
                throw new Error('Invalid JSON in analysis');
            }
        }
        
        // Populate elements
        const withheld = analysis.verdict_withheld === true;
        const displayRec = withheld
            ? (analysis.rating_display || 'No rating')
            : (analysis.recommendation || 'N/A');
        recommendationText.textContent = displayRec;
        priceTarget.textContent = formatStreetTargetMean(companyData);
        renderVerdictBlocks(analysis);
        const streetRec = document.getElementById('streetRecommendation');
        const streetTargetDl = document.getElementById('streetTargetDl');
        if (streetTargetDl) {
            streetTargetDl.hidden = false;
        }
        const citeNote = document.getElementById('verdictCiteNote');
        const hasClaims = (analysis.claims || []).length > 0;
        if (citeNote) {
            citeNote.hidden = withheld || !hasClaims;
        }
        if (streetRec) {
            const label =
                companyData.recommendation_display
                || (companyData.recommendation
                    ? String(companyData.recommendation).replace(/_/g, ' ')
                    : 'N/A');
            streetRec.textContent = label;
        }
        const priceTargetRange = document.getElementById('priceTargetRange');
        const rangeLabel = document.querySelector('.sw-target-range-label');
        const rangeText = formatStreetTargetRange(companyData);
        if (priceTargetRange) {
            priceTargetRange.textContent = rangeText;
            priceTargetRange.hidden = !rangeText;
        }
        if (rangeLabel) {
            rangeLabel.hidden = !rangeText;
        }
        
        const rec = withheld
            ? 'NONE'
            : (analysis.recommendation || 'HOLD').toUpperCase();
        recommendationBadge.setAttribute('data-recommendation', rec);
        recommendationBadge.classList.remove('buy', 'hold', 'sell', 'none');
        if (withheld) {
            recommendationBadge.classList.add('none');
        } else {
            recommendationBadge.classList.add(
                rec === 'BUY' ? 'buy' : rec === 'SELL' ? 'sell' : 'hold'
            );
        }
        recommendationBadge.style.background = '';

        const gateBanner = document.getElementById('publishGateBanner');
        if (gateBanner) {
            const status = (analysis.brief_status || 'ok').toLowerCase();
            const custom = analysis.publish_gate_banner;
            let text = '';
            if (status === 'blocked' || analysis.verdict_withheld) {
                const nr = analysis.no_rating || {};
                text =
                    nr.user_summary
                    || nr.plain_english_reason
                    || analysis.publish_gate_banner
                    || 'We could not publish our BUY/HOLD/SELL on this brief. Yahoo consensus below is separate.';
                const flagged = analysis.flagged_events || [];
                if (flagged.length && !nr.user_summary) {
                    const heads = flagged
                        .map((e) => (e && e.title) || '')
                        .filter(Boolean)
                        .slice(0, 3)
                        .join(' · ');
                    if (heads) {
                        text += ` Headlines we expected in risks: ${heads}.`;
                    }
                }
            } else if (custom) {
                text = custom;
            } else if (status === 'degraded') {
                text =
                    'Brief completeness warning: compare section II cited claims with sections III–IV headlines.';
            }
            if (
                status !== 'blocked'
                && !analysis.verdict_withheld
                && analysis.citation_drop_summary
                && !custom
            ) {
                text = [text, analysis.citation_drop_summary].filter(Boolean).join(' ');
            }
            const dataLimitsEl = document.getElementById('dataCoverageNote');
            const dataLimitsText = document.getElementById('dataCoverageText');
            const covLim = analysis.coverage_limitations
                ? String(analysis.coverage_limitations).trim()
                : '';
            if (dataLimitsEl && dataLimitsText) {
                if (covLim && status !== 'blocked' && !analysis.verdict_withheld) {
                    dataLimitsText.textContent = noEmDash(covLim);
                    dataLimitsEl.hidden = false;
                } else {
                    dataLimitsEl.hidden = true;
                    dataLimitsText.textContent = '';
                }
            }
            if (text) {
                gateBanner.textContent = noEmDash(text);
                gateBanner.hidden = false;
                gateBanner.dataset.briefStatus = status;
            } else {
                gateBanner.hidden = true;
                gateBanner.textContent = '';
                delete gateBanner.dataset.briefStatus;
            }
        }
        
        console.log('Recommendation display completed successfully');
        
    } catch (error) {
        console.error('Error in displayRecommendation:', error);
        
        // Show fallback content
        const recommendationText = document.getElementById('recommendationText');
        const verdictBlocks = document.getElementById('verdictBlocks');
        if (recommendationText) recommendationText.textContent = 'Error';
        if (verdictBlocks) verdictBlocks.innerHTML = '<p class="sw-empty">Failed to load recommendation data. Please try again.</p>';
    }
}

function noEmDash(text) {
    return String(text || '')
        .replace(/\s*\u2014\s*/g, ', ')
        .replace(/\u2014/g, ', ')
        .replace(/,\s*,/g, ',');
}

/** Plain-language defs for dotted labels (About + report grids). Keys: lowercase label text. */
const FINANCIAL_TERM_DEFINITIONS = {
    'market cap': 'Share price times shares outstanding. A rough size label, not what it would cost to buy the whole company.',
    'p/e ratio': 'Share price divided by trailing earnings per share (last twelve months of reported EPS).',
    'forward p/e': 'Share price divided by consensus EPS for a future fiscal year (Yahoo +1 year estimate, not necessarily the next earnings date).',
    'price to book': 'Share price divided by book value per share from the balance sheet.',
    'dividend yield': 'Annual dividend per share divided by share price.',
    'p/e / peg': 'P/E and PEG are hidden when other income may distort trailing earnings; see the note under the grid.',
    'share price': 'Latest Yahoo quote when the brief was generated.',
    'upside to street target': 'Percent gap from spot price to the mean 12-month analyst target on Yahoo. Consensus only, not our target.',
    'revenue yoy (latest quarter)': 'Percent change in revenue versus the same fiscal quarter one year ago.',
    'operating margin (latest quarter)': 'Operating income divided by revenue in the latest quarter we could read from statements.',
    'revenue yoy (annual filing)': 'Percent change in annual revenue using the last two fiscal years in filings.',
    'eps yoy (statements)': 'Percent change in GAAP diluted EPS across the last two fiscal years in filings.',
    'margin trend': 'Direction of operating margin across recent annual filing columns.',
    'rsi (14)': '14-day Relative Strength Index from price history. Context only, not a forecast.',
    'ma cross': 'Whether the 50-day average price is above or below the 200-day average.',
    '1y return': 'Total return over the last twelve months of daily prices in our history window.',
    'trend alignment': 'Whether short and long price trends point the same way.',
    'peg (yahoo)': "Yahoo's PEG ratio (P/E divided by an expected long-term growth rate).",
    'implied eps growth (peg)': 'Rough growth rate implied by trailing P/E and Yahoo PEG; not the same basis as statement EPS YoY.',
};

function glossLabelHtml(label) {
    const raw = String(label || '');
    const def = FINANCIAL_TERM_DEFINITIONS[raw.trim().toLowerCase()];
    if (!def) {
        return escapeHtml(raw);
    }
    return (
        `<span class="sw-gloss" tabindex="0">` +
        `<span class="sw-gloss-term">${escapeHtml(raw)}</span>` +
        `<span class="sw-gloss-tip" role="tooltip">${escapeHtml(def)}</span>` +
        `</span>`
    );
}

function initGlossaryTooltips() {
    const glossNodes = document.querySelectorAll('.sw-gloss');
    if (!glossNodes.length) return;

    let floater = document.getElementById('swGlossFloater');
    if (!floater) {
        floater = document.createElement('div');
        floater.id = 'swGlossFloater';
        floater.className = 'sw-gloss-floating';
        floater.setAttribute('role', 'tooltip');
        floater.hidden = true;
        document.body.appendChild(floater);
    }

    let openGloss = null;

    const hide = () => {
        floater.hidden = true;
        if (openGloss) {
            openGloss.classList.remove('is-open');
            openGloss = null;
        }
    };

    const place = (gloss) => {
        const tip = gloss.querySelector('.sw-gloss-tip');
        if (!tip) return;
        const text = (tip.textContent || '').trim();
        if (!text) return;

        if (openGloss && openGloss !== gloss) {
            openGloss.classList.remove('is-open');
        }
        openGloss = gloss;
        gloss.classList.add('is-open');

        floater.textContent = text;
        floater.hidden = false;

        const rect = gloss.getBoundingClientRect();
        const margin = 10;
        const floaterRect = floater.getBoundingClientRect();
        let top = rect.bottom + margin;
        let left = rect.left + rect.width / 2 - floaterRect.width / 2;

        left = Math.max(margin, Math.min(left, window.innerWidth - floaterRect.width - margin));
        if (top + floaterRect.height > window.innerHeight - margin) {
            top = rect.top - floaterRect.height - margin;
        }
        if (top < margin) {
            top = margin;
        }

        floater.style.top = `${Math.round(top)}px`;
        floater.style.left = `${Math.round(left)}px`;
    };

    glossNodes.forEach((gloss) => {
        if (gloss.dataset.glossBound === '1') return;
        gloss.dataset.glossBound = '1';
        gloss.addEventListener('mouseenter', () => place(gloss));
        gloss.addEventListener('mouseleave', hide);
        gloss.addEventListener('focus', () => place(gloss));
        gloss.addEventListener('blur', hide);
        gloss.addEventListener('click', (event) => {
            event.preventDefault();
            if (openGloss === gloss && !floater.hidden) {
                hide();
            } else {
                place(gloss);
            }
        });
    });

    if (!document.body.dataset.glossDismissBound) {
        document.body.dataset.glossDismissBound = '1';
        document.addEventListener('click', (event) => {
            if (event.target.closest('.sw-gloss') || event.target === floater) return;
            hide();
        });
        window.addEventListener(
            'scroll',
            () => {
                if (!openGloss || floater.hidden) return;
                place(openGloss);
            },
            { passive: true }
        );
    }
}

const EVIDENCE_CHIP_LABELS = {
    'yahoo.revenue_yoy': 'Yahoo · revenue YoY',
    'yahoo.eps_yoy': 'Yahoo · EPS YoY',
    'yahoo.peg': 'Yahoo · PEG',
    'yahoo.peg_context': 'Yahoo · PEG growth basis',
    'yahoo.current_price': 'Yahoo · share price',
    'yahoo.target_upside_pct': 'Yahoo · upside to target',
    'yahoo.target_mean': 'Yahoo · Street target',
    'yahoo.trailing_pe': 'Yahoo · trailing P/E',
    'yahoo.forward_pe': 'Yahoo · forward P/E',
    'yahoo.forward_eps': 'Yahoo · +1y EPS',
    'yahoo.eps_current_year': 'Yahoo · current-year EPS',
    'yahoo.eps_prior_fy_gaap': 'Yahoo · prior FY GAAP EPS',
    'yahoo.eps_growth_fy_consensus': 'Yahoo · FY EPS growth (consensus)',
    'yahoo.eps_growth_1y': 'Yahoo · +1y EPS growth',
    'yahoo.q.revenue_yoy_pct': 'Yahoo · quarter revenue YoY',
    'yahoo.q.op_margin_pct': 'Yahoo · quarter op margin',
    'yahoo.q.fcf': 'Yahoo · quarter free cash flow',
    'yahoo.q.capex': 'Yahoo · quarter capex',
    'yahoo.q.fcf_ttm': 'Yahoo · trailing four-quarter FCF',
    'yahoo.q.other_income_ttm': 'Yahoo · other income (TTM)',
    'yahoo.q.investment_gains_ttm': 'Yahoo · investment gains (TTM)',
    'yahoo.q.investment_gains': 'Yahoo · investment gains (quarter)',
    'yahoo.eps_growth_0y': 'Yahoo · EPS growth (trailing basis)',
    'yahoo.eps_bridge': 'Yahoo · EPS trailing vs consensus',
    'yahoo.pe_current_year': 'Yahoo · P/E (current year)',
    'yahoo.forward_pe_context': 'Yahoo · forward P/E basis',
    'yahoo.margin_direction': 'Yahoo · margin trend (annual)',
    'yahoo.ev_ebitda': 'Yahoo · EV/EBITDA',
    'yahoo.price_to_book': 'Yahoo · P/B',
    'trend.summary': 'Computed · price trend',
    'trend.ma_cross': 'Computed · MA cross',
    'trend.alignment': 'Computed · trend alignment',
    'trend.rsi': 'Computed · RSI',
    'sec.revenue_fy_usd': 'SEC filing · FY revenue',
    'sec.revenue_latest_q_usd': 'SEC filing · quarter revenue',
    'sec.revenue_latest_q_yoy_pct': 'SEC filing · quarter revenue YoY',
    'sec.eps_diluted_fy': 'SEC filing · diluted EPS (FY)',
    'sec.capex_latest_q_usd': 'SEC filing · quarter capex',
    'sec.ocf_latest_q_usd': 'SEC filing · quarter operating cash flow',
};

function humanizeTrendToken(kind, value) {
    if (value == null || value === '') return 'N/A';
    const s = String(value);
    if (kind === 'ma_cross') {
        return ({
            golden_cross: '50-day above 200-day (golden cross)',
            death_cross: '50-day below 200-day (death cross)',
            neither: 'No clear 50/200 cross',
        })[s] || s.replace(/_/g, ' ');
    }
    if (kind === 'alignment') {
        return ({
            short_vs_long_divergence: 'Short vs long trend diverge',
            aligned_up: 'Horizons aligned up',
            aligned_down: 'Horizons aligned down',
            mixed: 'Mixed horizon signals',
        })[s] || s.replace(/_/g, ' ');
    }
    return s;
}

function formatEvidenceChips(ids) {
    return (ids || []).map((id) => {
        if (EVIDENCE_CHIP_LABELS[id]) return EVIDENCE_CHIP_LABELS[id];
        if (id.startsWith('news.company.')) return `Finnhub headline ${id.split('.').pop()}`;
        if (id.startsWith('news.macro.')) return `Macro headline ${id.split('.').pop()}`;
        if (id.startsWith('finnhub.')) return 'Finnhub · earnings';
        if (id.startsWith('book.')) return 'Book excerpt';
        if (id.startsWith('yahoo.')) return 'Yahoo · filing or quote';
        if (id.startsWith('sec.')) return 'SEC filing';
        return 'Cited source';
    });
}

function renderVerdictBlocks(analysis) {
    const root = document.getElementById('verdictBlocks');
    const legacy = document.getElementById('recommendationRationale');
    if (!root) return;
    root.innerHTML = '';

    const withheld = analysis.verdict_withheld === true;
    const rationale =
        !withheld && analysis.recommendation_rationale
            ? String(analysis.recommendation_rationale).trim()
            : '';
    if (rationale) {
        const section = document.createElement('div');
        section.className = 'sw-verdict-block sw-verdict-rationale';
        const h = document.createElement('h3');
        h.textContent = 'Why this rating';
        const p = document.createElement('p');
        p.textContent = noEmDash(rationale);
        section.append(h, p);
        root.appendChild(section);
    }

    const summary = analysis.executive_summary;
    if (Array.isArray(summary) && summary.length) {
        const ul = document.createElement('ul');
        ul.className = 'sw-verdict-summary';
        if (rationale) {
            const cap = document.createElement('p');
            cap.className = 'sw-verdict-summary-label';
            cap.textContent = 'Additional context';
            root.appendChild(cap);
        }
        summary.slice(0, 3).forEach((line) => {
            const li = document.createElement('li');
            li.textContent = noEmDash(line);
            ul.appendChild(li);
        });
        root.appendChild(ul);
    }

    const blocks = [
        ['Valuation', analysis.valuation_view],
        ['Price action', analysis.price_action_view],
        ['Macro', analysis.macro_view],
        ['What would change the call', analysis.change_the_call],
    ];
    blocks.forEach(([title, body]) => {
        if (!body || !String(body).trim()) return;
        const section = document.createElement('div');
        section.className = 'sw-verdict-block';
        const h = document.createElement('h3');
        h.textContent = title;
        const p = document.createElement('p');
        p.textContent = noEmDash(String(body).trim());
        section.append(h, p);
        root.appendChild(section);
    });

    const booksMatched = analysis.literature_matched === true;
    const litNote = analysis.literature_note && String(analysis.literature_note).trim();
    if (booksMatched && litNote) {
        const section = document.createElement('div');
        section.className = 'sw-verdict-block';
        const h = document.createElement('h3');
        h.textContent = 'Books';
        const p = document.createElement('p');
        p.textContent = noEmDash(litNote);
        section.append(h, p);
        root.appendChild(section);
    }

    const thesisClaims = (analysis.claims || []).filter((c) => c.text && c.evidence_ids && c.evidence_ids.length);
    if (thesisClaims.length) {
        const section = document.createElement('div');
        section.className = 'sw-verdict-block';
        const h = document.createElement('h3');
        h.textContent = 'Cited thesis claims';
        const ul = document.createElement('ul');
        ul.className = 'sw-verdict-summary';
        thesisClaims.slice(0, 6).forEach((c) => {
            const li = document.createElement('li');
            li.textContent = noEmDash(c.text);
            const chip = document.createElement('span');
            chip.className = 'sw-evidence-chip';
            chip.textContent = formatEvidenceChips(c.evidence_ids).join(' · ');
            li.appendChild(chip);
            ul.appendChild(li);
        });
        section.append(h, ul);
        root.appendChild(section);
    }

    if (root.childElementCount === 0 && analysis.rationale && legacy) {
        legacy.hidden = false;
        legacy.textContent = noEmDash(analysis.rationale);
    } else if (legacy) {
        legacy.hidden = true;
    }
}

// Display Detailed Analysis
function displayDetailedAnalysis(data) {
    console.log('Displaying detailed analysis:', data);
    
    try {
        const keyFactorsList = document.getElementById('keyFactorsList');
        const riskFactorsList = document.getElementById('riskFactorsList');
        const fundamentalsGrid = document.getElementById('fundamentalsGrid');
        
        if (!keyFactorsList || !riskFactorsList || !fundamentalsGrid) {
            throw new Error('Required analysis elements not found');
        }
        
        // Clear existing content
        keyFactorsList.innerHTML = '';
        riskFactorsList.innerHTML = '';
        fundamentalsGrid.innerHTML = '';
        
        const analysisPayload = data.analysis || {};
        const withheld = analysisPayload.verdict_withheld === true;
        const claims = analysisPayload.claims || [];
        const fallbackFacts = analysisPayload.fallback_facts || [];
        const driverClaims = claims.filter((c) => c.role === 'driver');
        const riskClaims = claims.filter((c) => c.role === 'risk');

        const fallbackBlock = document.getElementById('fallbackFactsBlock');
        const fallbackList = document.getElementById('fallbackFactsList');
        const bullRow = document.getElementById('bullBearRow');
        const bullBlock = document.getElementById('bullCaseBlock');
        const bearBlock = document.getElementById('bearCaseBlock');
        if (fallbackList) fallbackList.innerHTML = '';
        const fbDrivers = fallbackFacts.filter((f) => f.role === 'driver');
        const fbRisks = fallbackFacts.filter((f) => f.role === 'risk');
        if (fallbackBlock) fallbackBlock.hidden = true;
        if (fallbackList) fallbackList.innerHTML = '';
        const showBullBear =
            !withheld
            || driverClaims.length
            || riskClaims.length
            || fbDrivers.length
            || fbRisks.length;
        if (bullRow) bullRow.hidden = !showBullBear;
        if (bullBlock && !driverClaims.length && !(analysisPayload.key_factors || []).length) {
            bullBlock.hidden = withheld;
        } else if (bullBlock) bullBlock.hidden = false;
        if (bearBlock && !riskClaims.length && !(analysisPayload.risks || []).length) {
            bearBlock.hidden = withheld;
        } else if (bearBlock) bearBlock.hidden = false;

        function appendClaimLine(listEl, text, evidenceIds, index) {
            const li = document.createElement('li');
            const span = document.createElement('span');
            span.textContent = noEmDash(text);
            li.appendChild(span);
            if (evidenceIds && evidenceIds.length) {
                const chip = document.createElement('span');
                chip.className = 'sw-evidence-chip';
                chip.textContent = formatEvidenceChips(evidenceIds).join(' · ');
                li.appendChild(chip);
            }
            li.style.animationDelay = `${index * 0.1}s`;
            li.classList.add('fade-in-up');
            listEl.appendChild(li);
        }

        if (driverClaims.length) {
            driverClaims.forEach((c, index) => {
                appendClaimLine(keyFactorsList, c.text, c.evidence_ids, index);
            });
        } else if (withheld && fbDrivers.length) {
            fbDrivers.forEach((f, index) => {
                appendClaimLine(keyFactorsList, f.text, f.evidence_ids, index);
            });
        } else if (data.analysis && data.analysis.key_factors && Array.isArray(data.analysis.key_factors)) {
            data.analysis.key_factors.forEach((factor, index) => {
                appendClaimLine(keyFactorsList, factor, [], index);
            });
        } else if (!withheld) {
            keyFactorsList.innerHTML = '<li>No key factors data available</li>';
        }

        if (riskClaims.length) {
            riskClaims.forEach((c, index) => {
                appendClaimLine(riskFactorsList, c.text, c.evidence_ids, index);
            });
        } else if (withheld && fbRisks.length) {
            fbRisks.forEach((f, index) => {
                appendClaimLine(riskFactorsList, f.text, f.evidence_ids, index);
            });
        } else if (data.analysis && data.analysis.risks && Array.isArray(data.analysis.risks)) {
            data.analysis.risks.forEach((risk, index) => {
                appendClaimLine(riskFactorsList, risk, [], index);
            });
        } else if (!withheld) {
            riskFactorsList.innerHTML = '<li>No risk factors data available</li>';
        }
        
        const suppressMultiples =
            data.analysis && data.analysis.suppress_valuation_multiples === true;

        // Populate fundamentals
        if (data.company_data) {
            const cd = data.company_data;
            const fundamentals = [
                { label: 'Market Cap', value: formatMarketCap(cd.market_cap) },
            ];
            if (!suppressMultiples) {
                fundamentals.push(
                    { label: 'P/E Ratio', value: cd.pe_ratio_display || cd.pe_ratio || 'N/A' },
                    { label: 'Forward P/E', value: cd.forward_pe_display || cd.forward_pe || 'N/A' }
                );
            } else {
                fundamentals.push({
                    label: 'P/E / PEG',
                    value: 'Not shown (earnings distortion check)',
                });
            }
            fundamentals.push(
                { label: 'Price to Book', value: cd.price_to_book_display || cd.price_to_book || 'N/A' },
                {
                    label: 'Dividend Yield',
                    value: cd.dividend_yield_display
                        || (cd.dividend_yield === 0 || cd.dividend_yield === '0'
                            ? 'No dividend'
                            : cd.dividend_yield)
                        || 'No dividend',
                },
            );
            
            fundamentals.forEach((fundamental, index) => {
                const item = document.createElement('div');
                item.className = 'fundamental-item';
                item.innerHTML = `
                    <div class="fundamental-value">${fundamental.value}</div>
                    <div class="fundamental-label">${glossLabelHtml(fundamental.label)}</div>
                `;
                item.style.animationDelay = `${index * 0.1}s`;
                fundamentalsGrid.appendChild(item);
            });
        } else {
            fundamentalsGrid.innerHTML = '<div class="text-center">No company data available</div>';
        }

        const evidenceGrid = document.getElementById('evidenceGrid');
        if (evidenceGrid) {
            evidenceGrid.innerHTML = '';
            const snap = data.evidence_snapshot || {};
            const trend = snap.trend || {};
            const stmt = snap.statement_trends || {};
            const snapExtra = data.evidence_snapshot || {};
            const q = snapExtra.quarterly_summary || {};
            const qRev =
                q.revenue_yoy_pct != null
                    ? `${q.revenue_yoy_pct}%`
                    : null;
            const qMargin =
                q.op_margin_pct != null ? `${q.op_margin_pct}%` : null;
            let upsidePct = snapExtra.target_upside_pct;
            if (
                upsidePct == null
                && snapExtra.spot_price != null
                && data.company_data
                && data.company_data.target_mean_price != null
            ) {
                const spot = Number(snapExtra.spot_price);
                const tgt = Number(data.company_data.target_mean_price);
                if (spot > 0 && Number.isFinite(tgt)) {
                    upsidePct = Math.round((tgt / spot - 1) * 1000) / 10;
                }
            }
            const evidenceRows = [
                { label: 'Share price', value: snapExtra.spot_price != null ? `$${snapExtra.spot_price}` : 'N/A' },
                {
                    label: 'Upside to Street target',
                    value: upsidePct != null ? `${upsidePct}%` : 'N/A',
                },
                {
                    label: 'Revenue YoY (latest quarter)',
                    value: qRev != null ? qRev : 'N/A',
                },
                {
                    label: 'Operating margin (latest quarter)',
                    value: qMargin != null ? qMargin : 'N/A',
                },
                { label: 'Revenue YoY (annual filing)', value: stmt.revenue_yoy_pct != null ? `${stmt.revenue_yoy_pct}%` : 'N/A' },
                {
                    label: 'EPS YoY (statements)',
                    value: (() => {
                        if (stmt.eps_yoy_pct == null) return 'N/A';
                        let v = `${stmt.eps_yoy_pct}%`;
                        if (suppressMultiples) {
                            v += ' (GAAP filing; may include investment gains, not operating growth alone)';
                        }
                        return v;
                    })(),
                },
                {
                    label: 'Free cash flow (TTM)',
                    value: q.fcf_ttm != null ? formatUsdBillions(q.fcf_ttm) : 'N/A',
                },
                {
                    label: 'Free cash flow (latest quarter)',
                    value: q.fcf != null ? formatUsdBillions(q.fcf) : 'N/A',
                },
                {
                    label: 'Capex (latest quarter)',
                    value: q.capex != null ? formatUsdBillions(q.capex) : 'N/A',
                },
                { label: 'Margin trend', value: stmt.margin_direction || 'N/A' },
                { label: 'RSI (14)', value: trend.rsi_14 != null ? `${trend.rsi_14} (${trend.rsi_label || ''})` : 'N/A' },
                { label: 'MA cross', value: humanizeTrendToken('ma_cross', trend.ma_cross) },
                { label: '1Y return', value: trend.ret_1y_pct != null ? `${trend.ret_1y_pct}%` : 'N/A' },
                { label: 'Trend alignment', value: humanizeTrendToken('alignment', trend.alignment) },
            ];
            if (!suppressMultiples && snapExtra.peg_ratio != null) {
                evidenceRows.push({ label: 'PEG (Yahoo)', value: snapExtra.peg_ratio });
            }
            if (!suppressMultiples && snapExtra.peg_implied_growth_pct != null) {
                evidenceRows.push({
                    label: 'Implied EPS growth (PEG)',
                    value: `~${snapExtra.peg_implied_growth_pct}%`,
                });
            }
            evidenceRows.forEach((row, index) => {
                const item = document.createElement('div');
                item.className = 'fundamental-item';
                item.innerHTML = `
                    <div class="fundamental-value">${escapeHtml(String(row.value))}</div>
                    <div class="fundamental-label">${glossLabelHtml(row.label)}</div>
                `;
                item.style.animationDelay = `${index * 0.05}s`;
                evidenceGrid.appendChild(item);
            });
            const pegNote = document.getElementById('pegContextNote');
            if (pegNote) {
                const multiplesNote = analysisPayload.valuation_multiples_note;
                if (suppressMultiples) {
                    const note =
                        multiplesNote ||
                        'Trailing P/E and PEG are hidden when other income is a large share of pre-tax earnings.';
                    pegNote.textContent = note;
                    pegNote.hidden = false;
                } else if (multiplesNote) {
                    pegNote.textContent = multiplesNote;
                    pegNote.hidden = false;
                } else {
                const peg = snapExtra.peg_ratio;
                const implied = snapExtra.peg_implied_growth_pct;
                const epsYoy = stmt.eps_yoy_pct;
                if (peg != null && implied != null && epsYoy != null) {
                    pegNote.textContent =
                        `Yahoo PEG ${peg} with trailing P/E implies ~${implied}% long-term EPS growth. ` +
                        `Statement EPS YoY (${epsYoy}%) uses the latest two fiscal years, a different basis than PEG.`;
                    pegNote.hidden = false;
                } else {
                    pegNote.hidden = true;
                    pegNote.textContent = '';
                }
                }
            }
        }
        
        initGlossaryTooltips();

        console.log('Detailed analysis display completed successfully');
        
    } catch (error) {
        console.error('Error in displayDetailedAnalysis:', error);
        
        // Show error message in the sections
        const keyFactorsList = document.getElementById('keyFactorsList');
        const riskFactorsList = document.getElementById('riskFactorsList');
        
        if (keyFactorsList) keyFactorsList.innerHTML = '<li>Error loading key factors</li>';
        if (riskFactorsList) riskFactorsList.innerHTML = '<li>Error loading risk factors</li>';
    }
}

// Display Price Chart
function displayPriceChart(chartData) {
    console.log('Attempting to display chart with data:', chartData);
    
    const chartContainer = document.getElementById('priceChart');
    if (!chartContainer) {
        console.error('Chart container not found');
        return;
    }
    
    if (!chartData) {
        console.warn('No chart data provided');
        chartContainer.innerHTML = '<div style="text-align: center; padding: 2rem; color: #666;">Chart data not available</div>';
        return;
    }
    
    if (typeof Plotly === 'undefined') {
        console.error('Plotly.js not loaded');
        chartContainer.innerHTML = '<div style="text-align: center; padding: 2rem; color: #666;">Chart library not loaded</div>';
        return;
    }
    
    try {
        const plotData = typeof chartData === 'string' ? JSON.parse(chartData) : chartData;
        
        // Enhance chart with modern styling
        plotData.layout = {
            ...plotData.layout,
            font: {
                family: "'Source Sans 3', sans-serif",
                size: 12,
                color: '#374151'
            },
            plot_bgcolor: 'rgba(0,0,0,0)',
            paper_bgcolor: 'rgba(0,0,0,0)',
            margin: { l: 40, r: 40, t: 40, b: 40 }
        };
        
        Plotly.newPlot(chartContainer, plotData.data, plotData.layout, {
            responsive: true,
            displayModeBar: false
        });
        
        console.log('Chart rendered successfully');
        
    } catch (error) {
        console.error('Error rendering chart:', error);
        chartContainer.innerHTML = '<div style="text-align: center; padding: 2rem; color: #666;">Error loading chart data</div>';
    }
}

// Display company-specific news (Finnhub)
function displayCompanyNews(ragContext) {
    const container = document.getElementById('companyNewsContainer');
    if (!container) return;
    container.innerHTML = '';

    const articles = (ragContext && ragContext.company_news) ? ragContext.company_news : [];
    if (!articles.length) {
        container.innerHTML = '<p class="text-center">No company-specific news available for this ticker.</p>';
        return;
    }

    articles.forEach((article) => {
        container.appendChild(createGlobalNewsCard(article));
    });
}

function updateReportSectionNumerals(showLiterature) {
    const root = document.getElementById('reportDocument');
    if (!root) return;
    const numerals = ['I', 'II', 'III', 'IV', 'V', 'VI'];
    const chips = [];
    root.querySelectorAll('.sw-section-num').forEach((chip) => {
        const section = chip.closest('section');
        if (!section || section.style.display === 'none') return;
        if (section.classList.contains('literature-insights-section') && !showLiterature) {
            return;
        }
        chips.push(chip);
    });
    chips.forEach((chip, idx) => {
        chip.textContent = numerals[idx] || String(idx + 1);
    });
}

function displayGlobalContext(ragContext) {
    const container = document.getElementById('globalNewsContainer');
    if (!container) return;
    container.innerHTML = '';

    const macroSourceEl = document.getElementById('macroSourceLabel');
    if (macroSourceEl && ragContext) {
        macroSourceEl.textContent = macroSourceLabel(ragContext.global_news_source);
    }

    const articles = ragContext && ragContext.global_news ? ragContext.global_news : [];
    if (ragContext && ragContext.macro_brief && articles.length) {
        const briefEl = document.createElement('p');
        briefEl.className = 'macro-brief';
        briefEl.textContent = noEmDash(ragContext.macro_brief);
        container.appendChild(briefEl);
    }

    if (articles.length) {
        articles.forEach((article) => {
            container.appendChild(createGlobalNewsCard(article));
        });
    } else {
        container.innerHTML = '<p class="sw-empty">No relevant macro coverage.</p>';
    }
}

function createGlobalNewsCard(article) {
    const card = document.createElement('article');
    card.className = 'sw-news-entry';

    const titleElement = document.createElement('h5');
    titleElement.textContent = article.title || 'Untitled';

    const descriptionElement = document.createElement('p');
    descriptionElement.textContent = article.description || '';

    const metaElement = document.createElement('div');
    metaElement.className = 'sw-news-meta';
    const metaText = document.createElement('span');
    metaText.textContent = `${article.source || 'Source'} · ${formatDate(article.published_at)}`;
    const link = document.createElement('a');
    link.href = article.url || '#';
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    link.className = 'sw-news-link';
    link.textContent = 'Read';
    metaElement.append(metaText, link);

    card.append(titleElement, descriptionElement, metaElement);
    return card;
}

function isJunkBookExcerpt(text) {
    if (!text || String(text).trim().length < 80) return true;
    const sample = String(text).trim().slice(0, 700);
    const lower = sample.toLowerCase();
    const patterns = [
        /^\s*contents\b/i,
        /\btable of contents\b/i,
        /^\s*dedication\b/i,
        /^\s*foreword\b/i,
        /^\s*preface\b/i,
        /commentary on chapter/i,
        /copyright\s*©|©\s*\d{4}/i,
        /\ball rights reserved\b/i,
        /may be reproduced, distributed, or transmitted/i,
        /young investors society/i,
        /no part of this publication/i,
    ];
    if (patterns.some((re) => re.test(sample))) return true;
    if (lower.includes('copyright') && lower.includes('rights reserved')) return true;
    if ((sample.match(/chapter/gi) || []).length >= 4 && sample.length < 500) return true;
    const letters = sample.replace(/[^a-zA-Z]/g, '');
    if (letters.length) {
        const upper = letters.replace(/[^A-Z]/g, '').length;
        if (upper / letters.length > 0.55 && lower.includes('copyright')) return true;
    }
    return false;
}

// Display Literature Context
function displayLiteratureContext(ragContext) {
    const container = document.getElementById('literatureContainer');
    container.innerHTML = '';

    if (ragContext && ragContext.literature_visible === false) {
        return false;
    }
    
    const raw = ragContext && Array.isArray(ragContext.sources) ? ragContext.sources : [];
    const sources = raw.filter(
        (s) => !isJunkBookExcerpt(s.text_preview || s.text || '')
    );
    if (sources.length) {
        const gridContainer = document.createElement('div');
        gridContainer.className = 'literature-grid';

        sources.forEach((source, index) => {
            const card = createLiteratureCard(source, index);
            gridContainer.appendChild(card);
        });

        container.appendChild(gridContainer);
        return true;
    }
    container.innerHTML = '';
    return false;
}

// Display References
function displayReferences(data) {
    const container = document.getElementById('referencesContainer');
    container.innerHTML = '';
    
    const ragContext = data.analysis && data.analysis.rag_context ? data.analysis.rag_context : {};
    const combined = [
        ...(ragContext.company_news || []),
        ...(ragContext.global_news || []),
        ...(ragContext.issuer_web_hits || []),
    ];
    const seen = new Set();
    const allSources = [];
    combined.forEach((article) => {
        const key = (article.url || '') + '|' + (article.title || '');
        if (!key || seen.has(key)) return;
        seen.add(key);
        allSources.push(article);
    });

    if (allSources.length > 0) {
        // Create APA style reference list
        const referenceList = document.createElement('div');
        referenceList.className = 'apa-references';
        
        allSources.forEach((source, index) => {
            const referenceItem = createAPAReference(source, index);
            referenceList.appendChild(referenceItem);
        });
        
        container.appendChild(referenceList);
    } else {
        container.innerHTML = '<p class="text-center">No reference sources available.</p>';
    }
}

function escapeHtml(text) {
    if (text == null) return '';
    return String(text)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
}

// Create Literature Card (DOM only; avoids broken inline onerror HTML)
function createLiteratureCard(source, index) {
    const card = document.createElement('article');
    card.className = 'literature-feature-card';

    const formattedBookName = formatBookName(source.book);
    const bookImage = getBookImage(source.book);
    const maxTextLength = 200;
    const truncatedText =
        source.text_preview && source.text_preview.length > maxTextLength
            ? `${source.text_preview.substring(0, maxTextLength)}…`
            : source.text_preview || '';

    const iconWrap = document.createElement('div');
    iconWrap.className = 'literature-icon';

    if (bookImage) {
        const img = document.createElement('img');
        img.className = 'book-feature-image';
        img.src = bookImage;
        img.alt = '';
        img.loading = 'lazy';
        img.decoding = 'async';
        img.addEventListener('error', () => {
            img.remove();
            const fallback = document.createElement('i');
            fallback.className = 'fas fa-book';
            fallback.setAttribute('aria-hidden', 'true');
            iconWrap.appendChild(fallback);
        });
        iconWrap.appendChild(img);
    } else {
        const fallback = document.createElement('i');
        fallback.className = 'fas fa-book';
        fallback.setAttribute('aria-hidden', 'true');
        iconWrap.appendChild(fallback);
    }

    const body = document.createElement('div');
    body.className = 'literature-card-body';

    const title = document.createElement('h4');
    title.className = 'book-title';
    title.textContent = formattedBookName;

    const ref = document.createElement('div');
    ref.className = 'book-reference';
    const chapterLabel = (source.chapter || '').trim();
    const showChapter =
        chapterLabel &&
        !/^investment principles$/i.test(chapterLabel);
    const pageNum = source.page;
    const showPage = pageNum != null && pageNum !== '' && pageNum !== 'N/A';
    if (showChapter || showPage) {
        if (showChapter) {
            const ch = document.createElement('span');
            ch.className = 'chapter-info';
            ch.textContent = `Chapter: ${chapterLabel}`;
            ref.appendChild(ch);
        }
        if (showPage) {
            const pg = document.createElement('span');
            pg.className = 'page-info';
            pg.textContent = `Page: ${pageNum}`;
            ref.appendChild(pg);
        }
    }

    const excerpt = document.createElement('p');
    excerpt.className = 'book-excerpt';
    excerpt.textContent = truncatedText;

    const rel = document.createElement('div');
    rel.className = 'relevance-indicator';
    const score = document.createElement('span');
    score.className = 'relevance-score';
    score.textContent = `${Math.round((source.relevance_score || 0) * 100)}% match`;
    rel.appendChild(score);

    body.append(title, ref, excerpt, rel);
    card.append(iconWrap, body);
    return card;
}

// Create APA Reference
function createAPAReference(source, index) {
    const referenceItem = document.createElement('div');
    referenceItem.className = 'apa-reference-item';
    referenceItem.style.animationDelay = `${index * 0.1}s`;
    
    let datePart = 'n.d.';
    if (source.published_at) {
        const publishDate = new Date(source.published_at);
        if (!Number.isNaN(publishDate.getTime())) {
            datePart = publishDate.toLocaleDateString('en-US', {
                year: 'numeric',
                month: 'long',
                day: 'numeric',
                timeZone: 'UTC',
            });
        }
    }

    const citation = `${source.source || 'Unknown Source'}. (${datePart}). ${source.title}. Retrieved from <a href="${source.url}" target="_blank" class="reference-link">${source.url}</a>`;
    
    referenceItem.innerHTML = `
        <div class="apa-citation">
            <span class="reference-number">${index + 1}.</span>
            <span class="citation-text">${citation}</span>
        </div>
    `;
    
    return referenceItem;
}

// Format book name - now books have proper spacing already
function formatBookName(bookName) {
    // Book names now come properly formatted from the PDF filenames
    return bookName || '';
}

// Get Book Image
function getBookImage(bookName) {
    if (!bookName) return null;
    
    // Mapping to actual book cover images (URL-friendly names)
    const bookImages = {
        'The Intelligent Investor': '/static/images/books/the-intelligent-investor.png',
        'A Random Walk Down Wall Street': '/static/images/books/a-random-walk-down-wall-street.png',
        'Common Stocks and Uncommon Profits': '/static/images/books/common-stocks-and-uncommon-profits.png',
        'One Up On Wall Street': '/static/images/books/one-up-on-wall-street.png',
        'Stock Investing 101': '/static/images/books/stock-investing-101.png',
        'The Little Book of Common Sense Investing': '/static/images/books/the-little-book-of-common-sense-investing.png'
    };
    
    console.log(`Getting image for book: "${bookName}" -> ${bookImages[bookName] ? 'Found' : 'Not found'}`);
    return bookImages[bookName] || null;
}

// Animate Confidence Circle
function animateConfidenceCircle(score) {
    const circle = document.querySelector('.confidence-circle');
    const angle = (score / 100) * 360;
    
    circle.style.setProperty('--confidence-angle', `${angle}deg`);
    
    // Add animation class
    circle.classList.add('animating');
    setTimeout(() => circle.classList.remove('animating'), 1000);
}

// Animate Stats Counters
function animateStatsCounters() {
    const statNumbers = document.querySelectorAll('.stat-number');
    
    statNumbers.forEach(stat => {
        const finalValue = stat.textContent;
        let currentValue = 0;
        const increment = finalValue.includes('%') ? 1 : 
                          finalValue.includes('$') ? 100000000 : 
                          finalValue.includes('ms') ? 1 : 1;
        
        const timer = setInterval(() => {
            currentValue += increment;
            
            if (finalValue.includes('%')) {
                stat.textContent = `${Math.min(currentValue, parseFloat(finalValue))}%`;
                if (currentValue >= parseFloat(finalValue)) clearInterval(timer);
            } else if (finalValue.includes('$')) {
                const value = Math.min(currentValue, parseFloat(finalValue.replace(/[$B+]/g, '')) * 1000000000);
                stat.textContent = `$${(value / 1000000000).toFixed(1)}B+`;
                if (currentValue >= parseFloat(finalValue.replace(/[$B+]/g, '')) * 1000000000) clearInterval(timer);
            } else if (finalValue.includes('ms')) {
                stat.textContent = `${Math.min(currentValue, parseFloat(finalValue))}ms`;
                if (currentValue >= parseFloat(finalValue)) clearInterval(timer);
            }
        }, 50);
    });
}

// Setup Scroll Animations
function setupScrollAnimations() {
    const observer = new IntersectionObserver((entries) => {
        entries.forEach(entry => {
            if (entry.isIntersecting) {
                entry.target.classList.add('animate');
            }
        });
    });
    
    document.querySelectorAll('[data-animate]').forEach(el => {
        observer.observe(el);
    });
}

// Setup Parallax Effect
function setupParallaxEffect() {
    window.addEventListener('scroll', () => {
        const scrolled = window.pageYOffset;
        const parallax = document.querySelector('.hero-background');
        
        if (parallax) {
            const speed = scrolled * 0.5;
            parallax.style.transform = `translateY(${speed}px)`;
        }
    });
}

// Setup Hover Effects
function setupHoverEffects() {
    // Feature cards tilt effect
    const featureCards = document.querySelectorAll('.feature-card');
    
    featureCards.forEach(card => {
        card.addEventListener('mousemove', (e) => {
            const rect = card.getBoundingClientRect();
            const x = e.clientX - rect.left;
            const y = e.clientY - rect.top;
            
            const centerX = rect.width / 2;
            const centerY = rect.height / 2;
            
            const rotateX = (y - centerY) / 10;
            const rotateY = (centerX - x) / 10;
            
            card.style.transform = `perspective(1000px) rotateX(${rotateX}deg) rotateY(${rotateY}deg) translateZ(10px)`;
        });
        
        card.addEventListener('mouseleave', () => {
            card.style.transform = 'perspective(1000px) rotateX(0deg) rotateY(0deg) translateZ(0px)';
        });
    });
}

// Animate Floating Elements
function animateFloatingElements() {
    const floatingElements = document.querySelectorAll('.float-element');
    
    floatingElements.forEach((element, index) => {
        // Random movement animation
        setInterval(() => {
            const randomX = Math.random() * 20 - 10;
            const randomY = Math.random() * 20 - 10;
            
            element.style.transform = `translate(${randomX}px, ${randomY}px)`;
        }, 3000 + index * 1000);
    });
}

// Utility Functions
function scrollToResults() {
    const resultsSection = document.getElementById('resultsSection');
    if (!resultsSection) return;
  resultsSection.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

// Reset Loading State
function resetLoadingState() {
    const analyzeBtn = document.querySelector('.btn-analyze');
    const loadingState = document.getElementById('loadingState');
    
    if (analyzeBtn) {
        analyzeBtn.classList.remove('loading');
        analyzeBtn.disabled = false;
    }
    
    if (loadingState) {
        loadingState.style.display = 'none';
    }
    
    stopLoadingElapsedTimer();
    appState.isLoading = false;
    appState.currentStep = 0;
}

// Hide Results Sections
function hideResultsSections() {
    // Reset carousel index
    appState.currentNewsIndex = 0;
    
    // Hide individual sections
    const sections = [
        '.price-performance-section',
        '.company-context-section',
        '.global-context-section',
        '.literature-insights-section',
        '.sources-references-section'
    ];
    
    sections.forEach(selector => {
        document.querySelectorAll(selector).forEach((section) => {
            section.classList.remove('show');
        });
    });

    
    // Hide main results content
    const resultsContent = document.getElementById('resultsContent');
    if (resultsContent) resultsContent.style.display = 'none';
    const reportDocument = document.getElementById('reportDocument');
    if (reportDocument) reportDocument.style.display = 'none';
}

function clearAnalysisError() {
    const el = document.getElementById('analysisError');
    if (!el) return;
    el.hidden = true;
    el.textContent = '';
}

function friendlyAnalysisError(error) {
    const raw = (error && error.message) ? String(error.message) : '';
    if (raw.includes('HTTP error')) {
        return 'The analysis request failed. Check your connection and try again. If this persists, the server or RAG API may be down.';
    }
    if (raw.toLowerCase().includes('timeout') || raw.includes('504')) {
        return 'The request timed out, often because book search was cold. Wait a moment and run the report again.';
    }
    if (raw.length > 0 && raw.length < 200 && !raw.startsWith('Failed to fetch')) {
        return raw;
    }
    return 'Something went wrong while building the report. Check the ticker and try again.';
}

function showDeskError(message, { exitResults = false } = {}) {
    const resultsSection = document.getElementById('resultsSection');
    const loadingState = document.getElementById('loadingState');
    const errorEl = document.getElementById('analysisError');

    if (exitResults) {
        if (loadingState) loadingState.style.display = 'none';
        if (resultsSection) resultsSection.style.display = 'none';
        setReportChromeActive(false);
    }

    if (errorEl) {
        errorEl.textContent = message;
        errorEl.hidden = false;
    }

    const masthead = document.getElementById('masthead');
    if (masthead) {
        masthead.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
    const input = document.getElementById('tickerInput');
    if (input) {
        setTimeout(() => input.focus({ preventScroll: true }), 350);
    }
}

function showError(message) {
    showDeskError(message, { exitResults: true });
}

function showNotification(message, type = 'info') {
    // Create notification element
    const notification = document.createElement('div');
    notification.className = `notification notification-${type}`;
    notification.innerHTML = `
        <i class="fas fa-${type === 'success' ? 'check-circle' : type === 'warning' ? 'exclamation-triangle' : type === 'error' ? 'times-circle' : 'info-circle'}"></i>
        <span>${message}</span>
        <button class="notification-close">&times;</button>
    `;
    
    // Add to page
    document.body.appendChild(notification);
    
    // Auto remove after 5 seconds
    setTimeout(() => {
        if (notification.parentNode) {
            notification.remove();
        }
    }, 5000);
    
    // Manual close
    notification.querySelector('.notification-close').addEventListener('click', () => {
        notification.remove();
    });
}

function formatTimestamp(timestamp) {
    const date = new Date(timestamp);
    if (Number.isNaN(date.getTime())) return 'N/A';
    return date.toLocaleString('en-US', {
        year: 'numeric',
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
        timeZoneName: 'short',
    });
}

function formatDate(dateString) {
    if (!dateString) return 'Date not listed';
    const raw = String(dateString).trim();
    const date = /^\d{4}-\d{2}-\d{2}$/.test(raw)
        ? new Date(`${raw}T12:00:00Z`)
        : new Date(raw);
    if (Number.isNaN(date.getTime())) return 'Date not listed';
    return date.toLocaleDateString('en-US', {
        month: 'short',
        day: 'numeric',
        year: 'numeric',
        timeZone: 'UTC',
    });
}

function formatUsdBillions(val) {
    const n = Number(val);
    if (!Number.isFinite(n)) return 'N/A';
    const sign = n < 0 ? '-' : '';
    const mag = Math.abs(n);
    if (mag >= 1e9) return `${sign}$${(mag / 1e9).toFixed(1)}B`;
    if (mag >= 1e6) return `${sign}$${(mag / 1e6).toFixed(0)}M`;
    return `${sign}$${mag.toLocaleString()}`;
}

function formatMarketCap(marketCap) {
    if (!marketCap || marketCap === 'N/A') return 'N/A';
    
    const num = parseFloat(marketCap);
    if (num >= 1e12) return `$${(num / 1e12).toFixed(1)}T`;
    if (num >= 1e9) return `$${(num / 1e9).toFixed(1)}B`;
    if (num >= 1e6) return `$${(num / 1e6).toFixed(1)}M`;
    return `$${num.toLocaleString()}`;
}

// Add notification styles
const notificationStyles = `
.notification {
    position: fixed;
    top: 20px;
    right: 20px;
    background: white;
    border-radius: 8px;
    padding: 16px 20px;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15);
    display: flex;
    align-items: center;
    gap: 12px;
    z-index: 1000;
    animation: slideInRight 0.3s ease-out;
    max-width: 400px;
}

.notification-success { border-left: 4px solid #00b894; }
.notification-warning { border-left: 4px solid #fdcb6e; }
.notification-error { border-left: 4px solid #e17055; }
.notification-info { border-left: 4px solid #74b9ff; }

.notification i {
    font-size: 18px;
}

.notification-success i { color: #00b894; }
.notification-warning i { color: #fdcb6e; }
.notification-error i { color: #e17055; }
.notification-info i { color: #74b9ff; }

.notification-close {
    background: none;
    border: none;
    font-size: 18px;
    cursor: pointer;
    color: #666;
    margin-left: auto;
}

@keyframes slideInRight {
    from { transform: translateX(100%); opacity: 0; }
    to { transform: translateX(0); opacity: 1; }
}

.fade-in-up {
    animation: fadeInUp 0.6s ease-out forwards;
}

@keyframes fadeInUp {
    from { opacity: 0; transform: translateY(20px); }
    to { opacity: 1; transform: translateY(0); }
}

`;

// Inject notification styles
const styleElement = document.createElement('style');
styleElement.textContent = notificationStyles;
document.head.appendChild(styleElement);

function setupAboutPage() {
    setupAboutScrollSpy();
    initGlossaryTooltips();
}

function setupAboutScrollSpy() {
    const tocLinks = document.querySelectorAll('.sw-aside-list--jump a[href^="#"], .sw-about-toc a[href^="#"]');
    if (!tocLinks.length) return;

    const sectionIds = Array.from(tocLinks)
        .map((a) => a.getAttribute('href').slice(1))
        .filter(Boolean);
    const sections = sectionIds
        .map((id) => document.getElementById(id))
        .filter(Boolean);
    if (!sections.length) return;

  const setActive = (id) => {
        tocLinks.forEach((link) => {
            const match = link.getAttribute('href') === `#${id}`;
            link.classList.toggle('is-active', match);
            if (match) link.setAttribute('aria-current', 'location');
            else link.removeAttribute('aria-current');
        });
    };

    const observer = new IntersectionObserver(
        (entries) => {
            const visible = entries
                .filter((e) => e.isIntersecting)
                .sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0];
            if (visible && visible.target.id) setActive(visible.target.id);
        },
        { rootMargin: '-20% 0px -55% 0px', threshold: [0.12, 0.35, 0.6] }
    );

    sections.forEach((s) => observer.observe(s));
    setActive(sections[0].id);
}

// Developer convenience functions (available in console)
window.StockWellness = {
    preview: (ticker = 'MSFT') => startAnalysis(normalizeTickerInput(ticker)),
    currentState: () => appState
}; 