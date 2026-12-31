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
            out[key] = strip_embedded_evidence_ids(str(out[key]))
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
    " Prior-year filed GAAP EPS may be inflated by investment income; "
    "use consensus-year earnings for valuation, not trailing GAAP alone."
)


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