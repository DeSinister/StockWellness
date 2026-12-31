"""Server-owned valuation / price-action prose (no trailing P/E when multiples suppressed)."""

from __future__ import annotations

import re
from typing import Any, Dict, List

from .brief_quality import audit_valuation_multiples_unreliable

_PE_IN_PROSE = re.compile(r"\b(p/?e|peg|price[- ]to[- ]earnings)\b", re.I)


def _multiples_unreliable(
    analysis: Dict[str, Any], evidence_pack: Dict[str, Any]
) -> bool:
    if analysis.get("suppress_valuation_multiples"):
        return True
    return bool(audit_valuation_multiples_unreliable(evidence_pack))


def _format_price(val: Any) -> str:
    try:
        f = float(val)
    except (TypeError, ValueError):
        return "n/a"
    return f"${f:,.2f}" if f < 10000 else f"${f:,.0f}"


def valuation_view_from_basis(
    *,
    basis: Dict[str, Any],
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

    parts: List[str] = []
    if spot is not None:
        parts.append(f"Spot about {_format_price(spot)} (catalog at generation time).")

    if suppress_multiples:
        parts.append(
            "Trailing P/E and PEG are not used in this brief because investment gains "
            "may distort GAAP earnings; rely on cited claims, quarterly FCF, and section IV news."
        )
    else:
        if pe_cy is not None and eps_cy is not None:
            parts.append(
                f"Consensus current-year EPS near {eps_cy:g} implies about {pe_cy:g}x "
                "on that year (Yahoo 0y lane)."
            )
        if fwd_pe is not None and eps_fwd is not None:
            parts.append(
                f"Forward-year consensus EPS near {eps_fwd:g} and forward P/E near {fwd_pe:g} "
                "(+1y Yahoo lane; compare to GAAP trailing EPS in the catalog)."
            )
        if not parts or len(parts) == 1:
            parts.append(
                "Valuation lanes are in the evidence grid; thesis claims must cite matching IDs."
            )

    if street is not None and upside is not None and brief_status != "blocked":
        parts.append(
            f"Street mean target {_format_price(street)} (about {upside:+.1f}% vs spot at generation); "
            "not a product price target."
        )
    elif brief_status == "blocked":
        parts.append("Street targets are hidden because the rating was withheld.")

    return " ".join(parts)


def price_action_view_from_trend(
    evidence_pack: Dict[str, Any], *, suppress_multiples: bool
) -> str:
    trend = evidence_pack.get("trend") or {}
    ret_3m = trend.get("return_3m_pct")
    ret_1y = trend.get("return_1y_pct")
    vs_spy = trend.get("vs_spy_3m_pct")
    chunks: List[str] = []
    if ret_3m is not None:
        chunks.append(f"3-month total return about {ret_3m:+.1f}%.")
    if ret_1y is not None:
        chunks.append(f"12-month total return about {ret_1y:+.1f}%.")
    if vs_spy is not None:
        chunks.append(f"3-month move vs SPY about {vs_spy:+.1f} pp.")
    if not chunks:
        chunks.append("Price history is in section I; moves are descriptive, not forecasts.")
    if suppress_multiples:
        chunks.append("Multiples-based ‘cheap/rich’ labels were not applied to price action.")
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
        from .grounded_fields import valuation_basis_from_pack

        basis = valuation_basis_from_pack(evidence_pack, company_data)
        out["valuation_basis"] = basis

    status = (out.get("brief_status") or "ok").lower()
    out["valuation_view"] = valuation_view_from_basis(
        basis=basis,
        suppress_multiples=suppress,
        brief_status=status,
    )
    pa = str(out.get("price_action_view") or "")
    if suppress and _PE_IN_PROSE.search(pa):
        pa = price_action_view_from_trend(evidence_pack, suppress_multiples=True)
    elif not pa.strip():
        pa = price_action_view_from_trend(evidence_pack, suppress_multiples=suppress)
    out["price_action_view"] = pa
    if suppress:
        out["suppress_valuation_multiples"] = True
    return out