"""Server-owned valuation / price-action prose (no trailing P/E when multiples suppressed)."""

from __future__ import annotations

import re
from typing import Any, Dict, List

from .earnings_distortion import should_suppress_valuation_multiples
from .investor_prose import polish_analysis_for_investors

_PE_IN_PROSE = re.compile(r"\b(p/?e|peg|price[- ]to[- ]earnings)\b", re.I)
_NO_TREND_LLM = re.compile(
    r"no price history|no technical|not supplied|nothing in the supplied",
    re.I,
)


def _trend_fields_present(evidence_pack: Dict[str, Any]) -> bool:
    trend = evidence_pack.get("trend") or {}
    keys = (
        "return_3m_pct",
        "return_1y_pct",
        "vs_spy_3m_pct",
        "rsi_14",
        "ret_1y_pct",
    )
    return any(trend.get(k) is not None for k in keys)


def _multiples_unreliable(
    analysis: Dict[str, Any], evidence_pack: Dict[str, Any]
) -> bool:
    if analysis.get("suppress_valuation_multiples"):
        return True
    return should_suppress_valuation_multiples(evidence_pack)


def _format_price(val: Any) -> str:
    try:
        f = float(val)
    except (TypeError, ValueError):
        return "n/a"
    return f"${f:,.2f}" if f < 10000 else f"${f:,.0f}"


def _catalog_growth_1y(evidence_pack: Dict[str, Any]) -> Any:
    for row in evidence_pack.get("catalog") or []:
        if row.get("id") == "yahoo.eps_growth_1y":
            return row.get("value")
    return None


def _format_usd_billions(val: Any) -> str:
    try:
        f = float(val)
    except (TypeError, ValueError):
        return ""
    sign = "-" if f < 0 else ""
    mag = abs(f)
    if mag >= 1e9:
        return f"{sign}${mag / 1e9:.1f}B"
    if mag >= 1e6:
        return f"{sign}${mag / 1e6:.0f}M"
    return f"{sign}${mag:,.0f}"


def valuation_view_from_basis(
    *,
    basis: Dict[str, Any],
    evidence_pack: Dict[str, Any],
    suppress_multiples: bool,
    brief_status: str = "ok",
) -> str:
    spot = basis.get("spot_price")
    upside = basis.get("target_upside_pct")
    street = basis.get("street_target_mean")
    fwd_pe = basis.get("pe_on_forward_year_eps")
    pe_cy = basis.get("pe_on_current_year_eps")
    eps_fwd = basis.get("eps_forward_year_consensus")
    eps_cy = basis.get("eps_current_year_consensus")
    eps_prior = basis.get("eps_prior_fiscal_year_gaap")
    eps_growth_fy = basis.get("eps_growth_fy_consensus_pct")
    q_rev = basis.get("latest_quarter_revenue_yoy_pct")
    q_margin = basis.get("latest_quarter_op_margin_pct")

    cash_basis = basis.get("cash_basis_snapshot") or {}
    fcf_q = cash_basis.get("latest_quarter_fcf")
    capex_q = cash_basis.get("latest_quarter_capex")
    fcf_yoy = cash_basis.get("latest_quarter_fcf_yoy_pct")

    parts: List[str] = []
    if spot is not None:
        parts.append(f"Share price about {_format_price(spot)} when this brief was generated.")

    if suppress_multiples:
        parts.append(
            "Trailing P/E and PEG are omitted here because investment gains "
            "may distort GAAP earnings; use consensus-year multiples and cash flow below."
        )
        if pe_cy is not None and eps_cy is not None:
            parts.append(
                f"About {pe_cy:g}× on current-year consensus EPS near {eps_cy:g} "
                f"(forward-looking, not filed GAAP TTM)."
            )
        if fwd_pe is not None and eps_fwd is not None:
            g1 = basis.get("eps_growth_fy_consensus_pct")
            g1y = _catalog_growth_1y(evidence_pack)
            growth_bit = ""
            if g1y is not None:
                growth_bit = f", vs ~{g1y:+.1f}% implied +1y EPS growth"
            parts.append(
                f"About {fwd_pe:g}× on +1y consensus EPS near {eps_fwd:g}{growth_bit}."
            )
        elif eps_growth_fy is not None:
            parts.append(
                f"Consensus implies about {eps_growth_fy:+.1f}% EPS growth vs the latest filed fiscal year "
                "(compare consensus to filed GAAP; bases differ when gains are large)."
            )
    else:
        if (
            eps_growth_fy is not None
            and eps_cy is not None
            and eps_prior is not None
        ):
            parts.append(
                f"Consensus for the current fiscal year is about {eps_cy:g} EPS vs "
                f"{eps_prior:g} GAAP in the latest filed fiscal year "
                f"(~{eps_growth_fy:+.1f}%; bases may differ; consensus is not GAAP "
                f"and is not like-for-like with filed EPS)."
            )
        elif pe_cy is not None and eps_cy is not None:
            parts.append(
                f"Consensus current fiscal-year EPS near {eps_cy:g} vs price implies "
                f"about {pe_cy:g}× on that year."
            )
        if fwd_pe is not None and eps_fwd is not None:
            parts.append(
                f"Next-year consensus EPS near {eps_fwd:g} with forward P/E near {fwd_pe:g}."
            )

    if q_rev is not None:
        margin_bit = f", operating margin about {q_margin:g}%" if q_margin is not None else ""
        parts.append(
            f"Latest reported quarter revenue grew about {q_rev:+.1f}% year over year{margin_bit}."
        )
    elif q_margin is not None:
        parts.append(f"Latest quarter operating margin about {q_margin:g}%.")

    fcf_ttm = cash_basis.get("fcf_ttm")
    if fcf_ttm is not None:
        try:
            ttm_neg = float(fcf_ttm) < 0
        except (TypeError, ValueError):
            ttm_neg = False
        ttm_bit = f"Trailing four-quarter free cash flow about {_format_usd_billions(fcf_ttm)}"
        if ttm_neg:
            ttm_bit += " (net cash outflow; OCF minus gross capex by quarter)"
        parts.append(ttm_bit + ".")
    if fcf_q is not None:
        try:
            fcf_neg = float(fcf_q) < 0
        except (TypeError, ValueError):
            fcf_neg = False
        fcf_bit = f"Latest quarter free cash flow about {_format_usd_billions(fcf_q)}"
        if fcf_neg:
            fcf_bit += " (net cash outflow in the quarter)"
        if fcf_yoy is not None:
            fcf_bit += f" ({fcf_yoy:+.1f}% YoY)"
        defn = cash_basis.get("fcf_source")
        if defn and "operating_cash_flow" in str(defn):
            fcf_bit += " (operating cash flow minus gross capex)"
        parts.append(fcf_bit + ".")
    if capex_q is not None:
        parts.append(f"Latest quarter capex about {_format_usd_billions(capex_q)}.")

    if street is not None and upside is not None and brief_status != "blocked":
        parts.append(
            f"Street mean target {_format_price(street)} (about {upside:+.1f}% vs spot); "
            "not a product price target."
        )
    elif brief_status == "blocked":
        parts.append("Street targets are hidden because the rating was withheld.")

    if not parts:
        parts.append(
            "Valuation drivers are in the executive summary claims with citations."
        )

    return " ".join(parts)


def price_action_view_from_trend(
    evidence_pack: Dict[str, Any],
    *,
    suppress_multiples: bool,
    recommendation: str = "",
) -> str:
    trend = evidence_pack.get("trend") or {}
    ret_3m = trend.get("return_3m_pct")
    ret_1y = trend.get("return_1y_pct")
    if ret_1y is None:
        ret_1y = trend.get("ret_1y_pct")
    vs_spy = trend.get("vs_spy_3m_pct")
    rsi = trend.get("rsi_14")
    rsi_label = trend.get("rsi_label")
    rec = (recommendation or "").upper().strip()
    chunks: List[str] = []
    last_close = trend.get("last_close")
    if last_close is not None:
        chunks.append(f"Last session close about {_format_price(last_close)}.")
    if ret_3m is not None:
        chunks.append(f"3-month total return about {ret_3m:+.1f}%.")
    if ret_1y is not None:
        chunks.append(f"12-month total return about {ret_1y:+.1f}%.")
    if vs_spy is not None:
        chunks.append(f"3-month move vs SPY about {vs_spy:+.1f} pp.")
    if rsi is not None:
        label = f" ({rsi_label})" if rsi_label else ""
        chunks.append(f"RSI (14) about {rsi}{label}.")
    if rsi_label == "overbought" and rec == "BUY":
        chunks.append(
            "Momentum looks stretched; a BUY here assumes fundamentals matter more than entry timing."
        )
    elif rsi_label == "oversold" and rec == "SELL":
        chunks.append(
            "Momentum looks washed out; a SELL here assumes risks dominate any bounce."
        )
    if not chunks:
        chunks.append("Price history is in section I; moves are descriptive, not forecasts.")
    return " ".join(chunks)


def apply_server_valuation_prose(
    analysis: Dict[str, Any],
    *,
    evidence_pack: Dict[str, Any],
    company_data: Dict[str, Any],
) -> Dict[str, Any]:
    """Replace LLM valuation_view (and sanitize price_action_view) with server templates."""
    out = dict(analysis)
    suppress = _multiples_unreliable(out, evidence_pack)
    basis = out.get("valuation_basis") or {}
    if not basis:
        from .grounded_fields import cash_basis_from_pack, valuation_basis_from_pack

        basis = valuation_basis_from_pack(evidence_pack, company_data)
        out["valuation_basis"] = basis
    from .grounded_fields import cash_basis_from_pack

    basis = dict(basis)
    cash_snap = cash_basis_from_pack(evidence_pack)
    basis["cash_basis_snapshot"] = cash_snap
    basis["latest_quarter_revenue_yoy_pct"] = cash_snap.get(
        "latest_quarter_revenue_yoy_pct"
    )
    basis["latest_quarter_op_margin_pct"] = cash_snap.get(
        "latest_quarter_op_margin_pct"
    )
    qy = basis["cash_basis_snapshot"].get("latest_quarter_fcf_yoy_pct")
    if qy is None:
        for row in evidence_pack.get("catalog") or []:
            if row.get("id") == "yahoo.q.fcf_yoy_pct":
                basis["cash_basis_snapshot"]["latest_quarter_fcf_yoy_pct"] = row.get(
                    "value"
                )
                break

    status = (out.get("brief_status") or "ok").lower()
    out["valuation_view"] = valuation_view_from_basis(
        basis=basis,
        evidence_pack=evidence_pack,
        suppress_multiples=suppress,
        brief_status=status,
    )
    pa = str(out.get("price_action_view") or "")
    use_trend = (
        _trend_fields_present(evidence_pack)
        or _NO_TREND_LLM.search(pa)
        or not pa.strip()
        or _PE_IN_PROSE.search(pa)
    )
    rec = str(out.get("recommendation") or "")
    if suppress and (_PE_IN_PROSE.search(pa) or use_trend):
        pa = price_action_view_from_trend(
            evidence_pack, suppress_multiples=True, recommendation=rec
        )
    elif use_trend:
        pa = price_action_view_from_trend(
            evidence_pack, suppress_multiples=suppress, recommendation=rec
        )
    out["price_action_view"] = pa
    if suppress:
        out["suppress_valuation_multiples"] = True
    return polish_analysis_for_investors(out)