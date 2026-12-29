"""Filter low-quality book RAG chunks before they reach the brief."""

from __future__ import annotations

import re
from typing import Any, Dict, List

_JUNK_PATTERNS = (
    re.compile(r"^\s*contents\b", re.I),
    re.compile(r"commentary on chapter", re.I),
    re.compile(r"^\s*v\s+contents\b", re.I),
    re.compile(r"copyright\s*©|©\s*\d{4}", re.I),
    re.compile(r"\ball rights reserved\b", re.I),
    re.compile(r"no part of this (publication|book)", re.I),
    re.compile(r"may be reproduced, distributed, or transmitted", re.I),
    re.compile(r"about the (publisher|authors)\b", re.I),
    re.compile(r"front cover copyright", re.I),
    re.compile(r"young investors society", re.I),
    re.compile(r"^\s*endnotes\b", re.I),
    re.compile(r"^\s*acknowledgments\b", re.I),
    re.compile(r"^\s*index\s+\d+", re.I),
)

_BOILERPLATE_SUBSTRINGS = (
    "transmitted in any form or by any means",
    "without the prior written permission",
    "library of congress",
    "isbn",
    "printed in the united states",
    "publisher's note",
)


def is_junk_book_chunk(text: str | None) -> bool:
    if not text or len(text.strip()) < 80:
        return True
    sample = text.strip()[:700]
    lower = sample.lower()
    for pat in _JUNK_PATTERNS:
        if pat.search(sample):
            return True
    hits = sum(1 for phrase in _BOILERPLATE_SUBSTRINGS if phrase in lower)
    if hits >= 2:
        return True
    if hits >= 1 and len(sample) < 400:
        return True
    # TOC / index dumps
    if lower.count("chapter") >= 4 and len(sample) < 500:
        return True
    # Title page: mostly caps + legal line
    letters = [c for c in sample if c.isalpha()]
    if letters:
        upper_ratio = sum(1 for c in letters if c.isupper()) / len(letters)
        if upper_ratio > 0.55 and ("copyright" in lower or "rights reserved" in lower):
            return True
    return False


def filter_rag_results(results: List[Dict[str, Any]], *, limit: int = 3) -> List[Dict[str, Any]]:
    """Return up to `limit` non-junk hits, preserving rank order."""
    kept: List[Dict[str, Any]] = []
    for item in results or []:
        if is_junk_book_chunk(item.get("text")):
            continue
        kept.append(item)
        if len(kept) >= limit:
            break
    return kept