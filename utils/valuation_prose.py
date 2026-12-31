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


def _format_usd_billions(val: Any) -> str:
    try:
        f = float(val)
    except (TypeError, ValueError):
        return ""
    f = abs(f)
    if f >= 1e9:
        return f"${f / 1e9:.1f}B"
    if abs(f) >= 1e6:
        return f"${f / 1e6:.0f}M"
    return f"${f:,.0f}"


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
            "may distort GAAP earnings; lean on cited quarterly cash flow and section IV news."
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

    if fcf_q is not None:
        fcf_bit = f"Latest quarter free cash flow about {_format_usd_billions(fcf_q)}"
        if fcf_yoy is not None:
            fcf_bit += f" ({fcf_yoy:+.1f}% YoY)"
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
    evidence_pack: Dict[str, Any], *, suppress_multiples: bool
) -> str:
    trend = evidence_pack.get("trend") or {}
    ret_3m = trend.get("return_3m_pct")
    ret_1y = trend.get("return_1y_pct")
    if ret_1y is None:
        ret_1y = trend.get("ret_1y_pct")
    vs_spy = trend.get("vs_spy_3m_pct")
    rsi = trend.get("rsi_14")
    rsi_label = trend.get("rsi_label")
    chunks: List[str] = []
    if ret_3m is not None:
        chunks.append(f"3-month total return about {ret_3m:+.1f}%.")
    if ret_1y is not None:
        chunks.append(f"12-month total return about {ret_1y:+.1f}%.")
    if vs_spy is not None:
        chunks.append(f"3-month move vs SPY about {vs_spy:+.1f} pp.")
    if rsi is not None:
        label = f" ({rsi_label})" if rsi_label else ""
        chunks.append(f"RSI (14) about {rsi}{label}.")
    if not chunks:
        chunks.append("Price history is in section I; moves are descriptive, not forecasts.")
    if suppress_multiples:
        chunks.append("Multiples-based cheap/rich labels were not applied to price action.")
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
    if suppress and (_PE_IN_PROSE.search(pa) or use_trend):
        pa = price_action_view_from_trend(evidence_pack, suppress_multiples=True)
    elif use_trend:
        pa = price_action_view_from_trend(evidence_pack, suppress_multiples=suppress)
    out["price_action_view"] = pa
    if suppress:
        out["suppress_valuation_multiples"] = True
    return polish_analysis_for_investors(out)