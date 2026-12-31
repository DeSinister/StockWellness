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


def polish_visible_investor_copy(
    analysis: Dict[str, Any],
    evidence_pack: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """Strip catalog tokens from all investor-visible analysis fields before quality gates."""
    from .data_consistency import scrub_false_missing_data_narrative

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
            blob = format_raw_large_numbers(blob)
            if evidence_pack is not None:
                blob = scrub_false_missing_data_narrative(blob, evidence_pack)
            out[key] = blob
    for list_key in ("executive_summary", "key_factors", "risks"):
        items = out.get(list_key)
        if isinstance(items, list):
            polished_items = []
            for x in items:
                blob = strip_embedded_evidence_ids(str(x))
                if evidence_pack is not None:
                    blob = scrub_false_missing_data_narrative(blob, evidence_pack)
                if blob.strip():
                    polished_items.append(blob)
            out[list_key] = polished_items
    claims = out.get("claims")
    if isinstance(claims, list):
        scrubbed: List[Dict[str, Any]] = []
        for row in claims:
            if not isinstance(row, dict):
                continue
            c = dict(row)
            if c.get("text"):
                blob = strip_embedded_evidence_ids(str(c["text"]))
                if evidence_pack is not None:
                    blob = scrub_false_missing_data_narrative(blob, evidence_pack)
                c["text"] = blob
            scrubbed.append(c)
        out["claims"] = scrubbed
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


def _cat_float(evidence_pack: Dict[str, Any], eid: str):
    for row in evidence_pack.get("catalog") or []:
        if row.get("id") == eid:
            try:
                return float(row.get("value"))
            except (TypeError, ValueError):
                return None
    return None


def _format_usd_billions(val: float) -> str:
    from .valuation_prose import _format_usd_billions

    return _format_usd_billions(val)


def ensure_fcf_capex_risk_claim(
    analysis: Dict[str, Any],
    evidence_pack: Dict[str, Any],
) -> Dict[str, Any]:
    """Bear claim with cited capex and latest FCF when both exist but no risk line covers cash."""
    from .cash_flow_canonical import catalog_fcf_values, format_fcf_for_prose

    fcf_q, fcf_ttm = catalog_fcf_values(evidence_pack)
    capex = _cat_float(evidence_pack, "yahoo.q.capex")
    if capex is None or (fcf_q is None and fcf_ttm is None):
        return analysis
    cap_s = _format_usd_billions(capex)
    fcf_val = fcf_q if fcf_q is not None else fcf_ttm
    fcf_s = format_fcf_for_prose(fcf_val)
    eids = ["yahoo.q.capex"]
    if fcf_q is not None:
        eids.append("yahoo.q.fcf")
    else:
        eids.append("yahoo.q.fcf_ttm")

    for row in analysis.get("claims") or []:
        if str(row.get("role") or "").lower() != "risk":
            continue
        ids = {str(x) for x in (row.get("evidence_ids") or [])}
        text = str(row.get("text") or "")
        if ids & {"yahoo.q.fcf", "yahoo.q.fcf_ttm", "yahoo.q.capex"} and cap_s in text and fcf_s in text:
            return analysis

    out = dict(analysis)
    claims = list(out.get("claims") or [])
    flow = "outflow" if float(fcf_val) < 0 else "inflow"
    claims.append(
        {
            "role": "risk",
            "text": (
                f"Heavy capital spending (about {cap_s} in the latest quarter) can pressure "
                f"free cash flow; latest quarter FCF is already about {fcf_s} (net cash {flow})."
            ),
            "evidence_ids": eids,
        }
    )
    out["claims"] = claims
    return out


def scrub_incompatible_growth_momentum(
    analysis: Dict[str, Any],
    evidence_pack: Dict[str, Any],
) -> Dict[str, Any]:
    """Do not describe GAAP YoY and consensus forward growth as accelerating or slowing."""
    g_next = _cat_float(evidence_pack, "yahoo.eps_growth_1y")
    if g_next is None:
        return analysis
    out = dict(analysis)
    claims_out: List[Dict[str, Any]] = []
    for row in out.get("claims") or []:
        if not isinstance(row, dict):
            continue
        c = dict(row)
        text = str(c.get("text") or "")
        if not _GROWTH_MOMENTUM.search(text):
            claims_out.append(c)
            continue
        ids = {str(x) for x in (c.get("evidence_ids") or [])}
        mixed_basis = bool(
            ids & {"yahoo.eps_yoy", "yahoo.eps_growth_0y", "yahoo.eps_prior_fy_gaap"}
            and ids & {"yahoo.eps_growth_1y", "yahoo.forward_eps", "yahoo.eps_current_year"}
        )
        if not mixed_basis and not (
            ids & {"yahoo.eps_yoy", "yahoo.eps_growth_0y"} and _GROWTH_MOMENTUM.search(text)
        ):
            claims_out.append(c)
            continue
        c["text"] = (
            f"Next-year consensus implies about {g_next:.1f}% EPS growth versus "
            f"the current-year consensus (not GAAP statement year-over-year growth)."
        )
        c["evidence_ids"] = ["yahoo.eps_growth_1y", "yahoo.eps_current_year", "yahoo.forward_eps"]
        claims_out.append(c)
    out["claims"] = claims_out
    fields = ("valuation_view", "price_action_view", "recommendation_rationale")
    for key in fields:
        blob = str(out.get(key) or "")
        if _GROWTH_MOMENTUM.search(blob):
            out[key] = re.sub(
                r"[^.!?]*\baccelerat[^.!?]*[.!?]",
                "",
                blob,
                flags=re.I,
            ).strip()
    return out


_GROWTH_MOMENTUM = re.compile(
    r"\baccelerat(?:e|ed|ing)|\bdecelerat(?:e|ed|ing)|\bslow(?:ing|ed)\b", re.I
)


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
        capex = _cat_float(evidence_pack, "yahoo.q.capex")
        if capex is not None and _format_usd_billions(capex) not in text:
            parts.append(
                f"Latest quarter capital spending is about {_format_usd_billions(capex)}."
            )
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