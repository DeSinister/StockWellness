"""Clean LLM claim text before it reaches investors."""

from __future__ import annotations

import re
from typing import Any, Dict, List

# Catalog ids sometimes pasted into claim prose (with or without spaces).
_EMBEDDED_EID = re.compile(
    r"(?<![A-Za-z0-9])"
    r"(?:yahoo|sec|news|finnhub|trend|peer|book|web|guidance|capital)"
    r"\.[a-z0-9_.]+",
    re.I,
)


def strip_embedded_evidence_ids(text: str) -> str:
    if not text:
        return text
    out = _EMBEDDED_EID.sub("", str(text))
    out = re.sub(r"\s{2,}", " ", out)
    return out.strip(" .,;")


def polish_visible_investor_copy(analysis: Dict[str, Any]) -> Dict[str, Any]:
    """Strip catalog tokens from all investor-visible analysis fields before quality gates."""
    out = dict(analysis)
    for key in (
        "macro_view",
        "valuation_view",
        "price_action_view",
        "change_the_call",
        "recommendation_rationale",
        "literature_note",
        "publish_gate_banner",
    ):
        if out.get(key):
            blob = strip_embedded_evidence_ids(str(out[key]))
            out[key] = format_raw_large_numbers(blob)
    for list_key in ("executive_summary", "key_factors", "risks"):
        items = out.get(list_key)
        if isinstance(items, list):
            out[list_key] = [
                strip_embedded_evidence_ids(str(x)) for x in items if str(x).strip()
            ]
    claims = out.get("claims")
    if isinstance(claims, list):
        out["claims"] = sanitize_claims_for_display(claims)
    return out


_DISTORTION_NOTE = (
    " Consensus and filed GAAP EPS are not like-for-like; this is not operating "
    "earnings growth. Prior-year filed GAAP may be inflated by investment income."
)


def _format_large_currency(val: float) -> str:
    from .valuation_prose import _format_usd_billions

    return _format_usd_billions(val)


_RAW_BIG_NUM = re.compile(r"(?<![\d.])(-?\d{7,}(?:\.\d+)?)(?![\d.])")


def format_raw_large_numbers(text: str) -> str:
    def repl(match: re.Match) -> str:
        try:
            return _format_large_currency(float(match.group(1)))
        except (TypeError, ValueError):
            return match.group(1)

    return _RAW_BIG_NUM.sub(repl, str(text or ""))


def strengthen_fcf_risk_claims(
    analysis: Dict[str, Any],
    evidence_pack: Dict[str, Any],
) -> Dict[str, Any]:
    from .cash_flow_canonical import catalog_fcf_values, format_fcf_for_prose

    fcf_q, fcf_ttm = catalog_fcf_values(evidence_pack)
    if fcf_q is None and fcf_ttm is None:
        return analysis
    out = dict(analysis)
    claims_out: List[Dict[str, Any]] = []
    for row in out.get("claims") or []:
        if not isinstance(row, dict):
            continue
        c = dict(row)
        if str(c.get("role") or "").lower() != "risk":
            claims_out.append(c)
            continue
        text = str(c.get("text") or "")
        topical = re.search(r"\b(capex|capital spend|free cash flow|fcf|cash generation)\b", text, re.I)
        if not topical:
            claims_out.append(c)
            continue
        parts = [text.rstrip(" .")]
        if fcf_q is not None and format_fcf_for_prose(fcf_q) not in text:
            flow = "outflow" if float(fcf_q) < 0 else "inflow"
            parts.append(
                f"Latest quarter free cash flow is already about {format_fcf_for_prose(fcf_q)} "
                f"(net cash {flow}, operating cash flow minus gross capex)."
            )
        elif fcf_ttm is not None and format_fcf_for_prose(fcf_ttm) not in text:
            flow = "outflow" if float(fcf_ttm) < 0 else "inflow"
            parts.append(
                f"Trailing four-quarter free cash flow is about {format_fcf_for_prose(fcf_ttm)} "
                f"(net cash {flow})."
            )
        c["text"] = ". ".join(parts) + "."
        claims_out.append(c)
    out["claims"] = claims_out
    return out


def apply_eps_distortion_framing(
    analysis: Dict[str, Any],
    evidence_pack: Dict[str, Any],
) -> Dict[str, Any]:
    """Append server-owned distortion caveat so publish gate does not block fixable copy."""
    from .earnings_distortion import should_suppress_valuation_multiples

    if not should_suppress_valuation_multiples(evidence_pack):
        return analysis
    out = dict(analysis)
    claims_out: List[Dict[str, Any]] = []
    for row in out.get("claims") or []:
        if not isinstance(row, dict):
            continue
        c = dict(row)
        ids = {str(x) for x in (c.get("evidence_ids") or [])}
        text = str(c.get("text") or "").strip()
        if (
            "yahoo.eps_prior_fy_gaap" in ids
            and re.search(r"\d+(?:\.\d+)?\s*%", text)
            and not re.search(r"investment|distort|non-operat", text, re.I)
        ):
            text = text.rstrip(" .") + "." + _DISTORTION_NOTE
            c["text"] = text
        claims_out.append(c)
    out["claims"] = claims_out
    return out


def sanitize_claims_for_display(claims: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    cleaned: List[Dict[str, Any]] = []
    for row in claims or []:
        if not isinstance(row, dict):
            continue
        c = dict(row)
        if c.get("text"):
            c["text"] = strip_embedded_evidence_ids(str(c["text"]))
        cleaned.append(c)
    return cleaned