"""Server-owned brief fields derived from evidence — not LLM prose patches."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from .evidence_labels import evidence_chip_label
from .investor_prose import polish_investor_sentence

_TRIGGER_METRICS = frozenset(
    {
        "yahoo.eps_current_year",
        "yahoo.forward_eps",
        "yahoo.current_price",
        "yahoo.q.fcf",
        "yahoo.q.capex",
    }
)

_OP_LABEL = {
    "lt": "below",
    "lte": "at or below",
    "gt": "above",
    "gte": "at or above",
}


def _macro_feed_label(src: str) -> str:
    s = (src or "").lower()
    if s in ("offline_stub", "stub"):
        return "offline fallback"
    if "cache" in s or s in ("prior_report", "cached_report"):
        return "cached headlines"
    if s in ("none", ""):
        return "no live feed"
    return "recent headlines"


def macro_view_from_bundle(
    news_bundle: Dict[str, Any],
    evidence_pack: Optional[Dict[str, Any]] = None,
) -> str:
    """Investor-visible macro summary — no evidence IDs or prompt instructions."""
    global_news: List[Any] = []
    if evidence_pack and evidence_pack.get("macro_headlines_citable"):
        global_news = list(evidence_pack.get("macro_display_articles") or [])
    if not global_news:
        global_news = list(news_bundle.get("global_news") or [])
    src = evidence_pack.get("global_news_source") if evidence_pack else None
    if not src:
        src = (
            news_bundle.get("global_source")
            or news_bundle.get("global_news_source")
            or "none"
        )
    if not global_news:
        if src in ("offline_stub", "stub"):
            return (
                "No refreshed macro headlines this run (offline fallback). "
                "Rate and sector risks are not assessed from live tape."
            )
        return (
            f"No macro headlines were retrieved this run (feed: {src}). "
            "The recommendation rests on issuer fundamentals and valuation only."
        )
    titles: List[str] = []
    for art in global_news[:3]:
        title = (art.get("title") or "").strip()
        if title:
            titles.append(title[:140])
    headline_blob = " · ".join(titles) if titles else "see the Macro news section below"
    feed = _macro_feed_label(str(src))
    return polish_investor_sentence(f"Macro backdrop ({feed}): {headline_blob}.")


def growth_basis_from_pack(evidence_pack: Dict[str, Any]) -> Dict[str, Any]:
    def _cat(eid: str) -> Any:
        for row in evidence_pack.get("catalog") or []:
            if row.get("id") == eid:
                return row.get("value")
        return None

    return {
        "revenue_yoy_annual_pct": _cat("yahoo.revenue_yoy"),
        "revenue_yoy_quarter_pct": _cat("yahoo.q.revenue_yoy_pct"),
        "eps_yoy_gaap_annual_pct": _cat("yahoo.eps_yoy"),
        "eps_growth_consensus_0y_pct": _cat("yahoo.eps_growth_0y"),
        "eps_growth_consensus_fy_pct": _cat("yahoo.eps_growth_fy_consensus"),
        "eps_growth_consensus_1y_pct": _cat("yahoo.eps_growth_1y"),
        "quarterly_status": _cat("yahoo.q.status"),
    }


def cash_basis_from_pack(evidence_pack: Dict[str, Any]) -> Dict[str, Any]:
    def _cat(eid: str) -> Any:
        for row in evidence_pack.get("catalog") or []:
            if row.get("id") == eid:
                return row.get("value")
        return None

    qs = evidence_pack.get("quarterly_summary") or {}
    fcf = qs.get("fcf") if qs.get("fcf") is not None else _cat("yahoo.q.fcf")
    fcf_ttm = qs.get("fcf_ttm") if qs.get("fcf_ttm") is not None else _cat("yahoo.q.fcf_ttm")
    rev_yoy = _cat("yahoo.q.revenue_yoy_pct")
    op_margin = _cat("yahoo.q.op_margin_pct")
    capex = _cat("yahoo.q.capex")
    definition = qs.get("fcf_definition") or _cat("yahoo.q.fcf_definition")
    return {
        "latest_quarter_fcf": fcf,
        "fcf_source": definition or "catalog",
        "fcf_ttm": fcf_ttm,
        "latest_quarter_fcf_margin_pct": _cat("yahoo.q.fcf_margin_pct"),
        "latest_quarter_capex": capex,
        "latest_quarter_capex_to_revenue_pct": _cat("yahoo.q.capex_to_revenue_pct"),
        "latest_quarter_op_margin_pct": op_margin,
        "latest_quarter_revenue_yoy_pct": rev_yoy,
        "segment_revenue_status": _cat("sec.segment_revenue"),
        "fcf_note": "Quarterly FCF from Yahoo cash flow statement; not adjusted FCF.",
    }


def valuation_basis_from_pack(
    evidence_pack: Dict[str, Any], company_data: Dict[str, Any]
) -> Dict[str, Any]:
    """Single valuation/EPS basis object for UI and prompts."""

    def _cat(eid: str) -> Any:
        for row in evidence_pack.get("catalog") or []:
            if row.get("id") == eid:
                return row.get("value")
        return None

    return {
        "trailing_pe": company_data.get("pe_ratio"),
        "trailing_eps_gaap_ttm": _cat("yahoo.trailing_eps"),
        "eps_yoy_gaap_pct": _cat("yahoo.eps_yoy"),
        "eps_current_year_consensus": _cat("yahoo.eps_current_year"),
        "pe_on_current_year_eps": _cat("yahoo.pe_current_year"),
        "eps_forward_year_consensus": _cat("yahoo.forward_eps"),
        "eps_prior_fiscal_year_gaap": _cat("yahoo.eps_prior_fy_gaap"),
        "eps_growth_fy_consensus_pct": _cat("yahoo.eps_growth_fy_consensus"),
        "fiscal_year_timing": _cat("yahoo.fiscal_year_timing"),
        "pe_on_forward_year_eps": company_data.get("forward_pe"),
        "forward_eps_is_yahoo_plus_one_year": True,
        "street_target_mean": company_data.get("target_mean_price"),
        "spot_price": evidence_pack.get("spot_price"),
        "target_upside_pct": evidence_pack.get("target_upside_pct"),
    }


def validate_review_triggers(
    triggers: Any,
    evidence_pack: Dict[str, Any],
) -> Tuple[List[Dict[str, Any]], str]:
    """
    Keep only triggers that reference allowed metrics present in the catalog.
    Returns validated rows and a display paragraph for change_the_call.
    """
    if not isinstance(triggers, list):
        return [], ""

    catalog: Dict[str, Any] = {}
    for row in evidence_pack.get("catalog") or []:
        eid = row.get("id")
        if eid:
            catalog[str(eid)] = row.get("value")

    kept: List[Dict[str, Any]] = []
    lines: List[str] = []
    for raw in triggers[:4]:
        if not isinstance(raw, dict):
            continue
        metric_id = str(raw.get("metric_id") or "").strip()
        op = str(raw.get("operator") or "lt").strip().lower()
        stance = str(raw.get("stance") or "HOLD").strip().upper()
        if metric_id not in _TRIGGER_METRICS or metric_id not in catalog:
            continue
        try:
            threshold = float(raw.get("value"))
        except (TypeError, ValueError):
            continue
        if op not in _OP_LABEL:
            continue
        basis = catalog.get(metric_id)
        from .cash_flow_canonical import trigger_predicate_met

        if trigger_predicate_met(op, threshold, basis):
            continue
        row_out = {
            "stance": stance,
            "metric_id": metric_id,
            "operator": op,
            "value": threshold,
            "basis_at_generation": basis,
        }
        kept.append(row_out)
        op_word = _OP_LABEL[op]
        label = evidence_chip_label(metric_id)
        from .cash_flow_canonical import format_fcf_for_prose

        if metric_id in ("yahoo.q.fcf", "yahoo.q.capex"):
            basis_show = format_fcf_for_prose(basis) or f"{basis:g}"
            thresh_show = format_fcf_for_prose(threshold) or f"{threshold:g}"
        else:
            basis_show = f"{basis:g}" if basis is not None else "n/a"
            thresh_show = f"{threshold:g}"
        lines.append(
            f"Revisit toward {stance} if {label} is {op_word} {thresh_show} "
            f"(about {basis_show} when this brief was generated)."
        )

    if not lines:
        return [], ""
    intro = "Judgment-based review points, not price targets."
    return kept, intro + " " + " ".join(lines)


def apply_grounded_fields(
    analysis: Dict[str, Any],
    *,
    news_bundle: Dict[str, Any],
    evidence_pack: Dict[str, Any],
    company_data: Dict[str, Any],
) -> Dict[str, Any]:
    """Attach server-owned fields; override LLM macro; prefer validated triggers."""
    out = dict(analysis)
    out["macro_view"] = macro_view_from_bundle(news_bundle, evidence_pack)
    out["valuation_basis"] = valuation_basis_from_pack(evidence_pack, company_data)
    out["growth_basis"] = growth_basis_from_pack(evidence_pack)
    out["cash_basis"] = cash_basis_from_pack(evidence_pack)
    from .coverage_copy import coverage_limitations_for

    out["coverage_limitations"] = coverage_limitations_for(
        company_data, evidence_pack
    )
    triggers, prose = validate_review_triggers(
        out.pop("review_triggers", None), evidence_pack
    )
    if triggers:
        out["review_triggers"] = triggers
        out["change_the_call"] = prose
    elif not (out.get("change_the_call") or "").strip():
        out["change_the_call"] = (
            "No review trigger passed validation for this run. "
            "Re-check after the next earnings update or consensus refresh."
        )
    return out