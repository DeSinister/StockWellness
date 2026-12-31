"""Single definition of quarterly / TTM free cash flow for catalog, UI, and triggers."""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from .valuation_prose import _format_usd_billions


def _f(x: Any) -> Optional[float]:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def reconcile_quarterly_fcf(out: Dict[str, Any]) -> Dict[str, Any]:
    """
    Prefer operating cash flow minus gross capex when Yahoo's 'Free Cash Flow'
  line disagrees in sign with that definition.
    """
    q = dict(out)
    fcf_direct = _f(q.get("fcf"))
    ocf = _f(q.get("operating_cash_flow"))
    capex = _f(q.get("capex"))
    computed_q: Optional[float] = None
    if ocf is not None and capex is not None:
        computed_q = round(ocf - abs(capex), 2)

    if computed_q is not None:
        if fcf_direct is None or fcf_direct * computed_q < 0:
            q["fcf"] = computed_q
            q["fcf_definition"] = "operating_cash_flow_minus_gross_capex"
        elif abs(fcf_direct - computed_q) > max(abs(computed_q) * 0.05, 1e6):
            q["fcf"] = computed_q
            q["fcf_definition"] = "operating_cash_flow_minus_gross_capex"
        else:
            q["fcf"] = fcf_direct
            q["fcf_definition"] = "yahoo_free_cash_flow_line"
    elif fcf_direct is not None:
        q["fcf"] = fcf_direct
        q["fcf_definition"] = "yahoo_free_cash_flow_line"

    ttm_computed = _f(q.get("fcf_ttm_computed"))
    ttm_direct = _f(q.get("fcf_ttm"))
    if ttm_computed is not None:
        if ttm_direct is None or ttm_direct * ttm_computed < 0:
            q["fcf_ttm"] = ttm_computed
        elif abs(ttm_direct - ttm_computed) > max(abs(ttm_computed) * 0.05, 1e6):
            q["fcf_ttm"] = ttm_computed
        else:
            q["fcf_ttm"] = ttm_direct
    q.pop("fcf_ttm_computed", None)
    return q


def catalog_fcf_values(evidence_pack: Dict[str, Any]) -> Tuple[Optional[float], Optional[float]]:
    def cat(eid: str) -> Optional[float]:
        for row in evidence_pack.get("catalog") or []:
            if row.get("id") == eid:
                return _f(row.get("value"))
        return None

    q = evidence_pack.get("quarterly_summary") or {}
    fcf_q = _f(q.get("fcf")) if q.get("fcf") is not None else cat("yahoo.q.fcf")
    fcf_ttm = _f(q.get("fcf_ttm")) if q.get("fcf_ttm") is not None else cat("yahoo.q.fcf_ttm")
    return fcf_q, fcf_ttm


def fcf_matches(a: Optional[float], b: Optional[float], *, rtol: float = 0.02) -> bool:
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    if a == b:
        return True
    denom = max(abs(a), abs(b), 1.0)
    return abs(a - b) / denom <= rtol


def format_fcf_for_prose(val: Any) -> str:
    return _format_usd_billions(val)


def trigger_predicate_met(operator: str, threshold: float, actual: Any) -> bool:
    a = _f(actual)
    if a is None:
        return False
    op = (operator or "lt").lower()
    if op == "lt":
        return a < threshold
    if op == "lte":
        return a <= threshold
    if op == "gt":
        return a > threshold
    if op == "gte":
        return a >= threshold
    return False