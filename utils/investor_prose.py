"""Strip pipeline jargon from text shown to investors (not the LLM prompt)."""

from __future__ import annotations

import re
from typing import Any, Dict, List

# Phrases that must never reach the UI (regex, case-insensitive)
_JARGON_PATTERNS: List[re.Pattern] = [
    re.compile(r"source chips", re.I),
    re.compile(r"\b0y\s+lane\b", re.I),
    re.compile(r"\b\+1y\s+Yahoo\s+lane\b", re.I),
    re.compile(r"catalog at generation", re.I),
    re.compile(r"evidence grid", re.I),
    re.compile(r"thesis claims must", re.I),
    re.compile(r"bear case with", re.I),
    re.compile(r"\bcite\s+news\.", re.I),
    re.compile(r"\bmetric_id\b", re.I),
    re.compile(r"multiples-based cheap/rich", re.I),
    re.compile(r"not just the latest tick", re.I),
    re.compile(r"\bevidence_id\b", re.I),
]

# Feed keys → plain labels (never show tavily/newsdata/cached_report:* raw)
_FEED_JARGON = re.compile(
    r"\b(tavily|newsdata|cached_report|offline_stub|global_source)[:\w]*\b",
    re.I,
)


def jargon_violations(text: str) -> List[str]:
    if not text or not str(text).strip():
        return []
    blob = str(text)
    hits: List[str] = []
    for rx in _JARGON_PATTERNS:
        if rx.search(blob):
            hits.append(rx.pattern[:40])
    return hits


def polish_investor_sentence(text: str) -> str:
    """Best-effort cleanup when templates slip through; gate still blocks residual jargon."""
    if not text:
        return text
    out = str(text)
    out = _FEED_JARGON.sub("headlines", out)
    out = re.sub(
        r"material rate or sector themes should appear in the bear case with source chips\.?",
        "",
        out,
        flags=re.I,
    )
    out = re.sub(
        r"Rate and sector risks tied to those stories belong in the risk section when relevant\.?",
        "",
        out,
        flags=re.I,
    )
    out = re.sub(
        r"\s*Full articles are in section IV[^.]*\.",
        " See the Macro news section below for article links.",
        out,
        flags=re.I,
    )
    out = re.sub(r"\(catalog at generation time\)", "at the time of this brief", out, flags=re.I)
    out = re.sub(r"\bYahoo 0y lane\b", "current-year consensus EPS (Yahoo)", out, flags=re.I)
    out = re.sub(r"\b\+1y Yahoo lane\b", "next-year consensus EPS (Yahoo)", out, flags=re.I)
    out = re.sub(
        r"\(Yahoo \+1y lane; compare",
        "(next-year consensus; compare",
        out,
        flags=re.I,
    )
    return re.sub(r"\s+", " ", out).strip()


def polish_analysis_for_investors(analysis: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(analysis)
    for key in (
        "macro_view",
        "valuation_view",
        "price_action_view",
        "change_the_call",
        "publish_gate_banner",
        "literature_note",
        "recommendation_rationale",
    ):
        if out.get(key):
            out[key] = polish_investor_sentence(str(out[key]))
    for list_key in ("executive_summary", "key_factors", "risks"):
        items = out.get(list_key)
        if isinstance(items, list):
            out[list_key] = [polish_investor_sentence(str(x)) for x in items if x]
    claims = out.get("claims")
    if isinstance(claims, list):
        from .claim_sanitize import strip_embedded_evidence_ids

        polished = []
        for c in claims:
            if isinstance(c, dict) and c.get("text"):
                nc = dict(c)
                nc["text"] = polish_investor_sentence(
                    strip_embedded_evidence_ids(str(nc["text"]))
                )
                polished.append(nc)
            else:
                polished.append(c)
        out["claims"] = polished
    return out