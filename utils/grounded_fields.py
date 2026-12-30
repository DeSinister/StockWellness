"""Server-owned brief fields derived from evidence — not LLM prose patches."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from .evidence_labels import evidence_chip_label

_TRIGGER_METRICS = frozenset(
    {
        "yahoo.eps_current_year",
        "yahoo.forward_eps",
        "yahoo.current_price",
    }
)

_OP_LABEL = {
    "lt": "below",
    "lte": "at or below",
    "gt": "above",
    "gte": "at or above",
}


def macro_view_from_bundle(news_bundle: Dict[str, Any]) -> str:
    """Investor-visible macro summary — no evidence IDs or prompt instructions."""
    global_news = list(news_bundle.get("global_news") or [])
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
    headline_blob = " · ".join(titles) if titles else "see section IV for articles"
    return (
        f"Macro tape ({src}): {headline_blob}. "
        "Full articles are in section IV; material rate or sector themes should appear in the bear case with source chips."
    )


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
        lines.append(
            f"Revisit toward {stance} if {label} is {op_word} {threshold:g} "
            f"(about {basis} at generation time)."
        )

    if not lines:
        return [], ""
    intro = "Judgment-based review points (validated against the evidence catalog), not price targets."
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
    out["macro_view"] = macro_view_from_bundle(news_bundle)
    out["valuation_basis"] = valuation_basis_from_pack(evidence_pack, company_data)
    triggers, prose = validate_review_triggers(
        out.pop("review_triggers", None), evidence_pack
    )
    if triggers:
        out["review_triggers"] = triggers
        out["change_the_call"] = prose
    elif not (out.get("change_the_call") or "").strip():
        out["change_the_call"] = (
            "No validated review triggers. Re-run after refreshing estimates or "
            "supply review_triggers with metric_id in "
            "yahoo.eps_current_year, yahoo.forward_eps, or yahoo.current_price."
        )
    return out