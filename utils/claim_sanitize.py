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