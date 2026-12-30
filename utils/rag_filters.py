"""Filter low-quality book RAG chunks before they reach the brief."""

from __future__ import annotations

import re
from typing import Any, Dict, List

_JUNK_PATTERNS = (
    re.compile(r"^\s*contents\b", re.I),
    re.compile(r"\btable of contents\b", re.I),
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
    re.compile(r"^\s*acknowledgments?\b", re.I),
    re.compile(r"^\s*index\s+\d+", re.I),
    re.compile(r"^\s*dedication\b", re.I),
    re.compile(r"^\s*foreword\b", re.I),
    re.compile(r"^\s*preface\b", re.I),
    re.compile(r"^\s*introduction\b.{0,40}$", re.I | re.M),
    re.compile(r"^\s*part\s+(one|i|ii|iii|iv)\b", re.I | re.M),
)

_BOILERPLATE_SUBSTRINGS = (
    "transmitted in any form or by any means",
    "without the prior written permission",
    "library of congress",
    "isbn",
    "printed in the united states",
    "publisher's note",
    "all rights reserved",
    "dedicated to",
)

_TOC_LINE = re.compile(r"\.{4,}\s*\d+\s*$", re.M)
_EXERCISE_HEADING = re.compile(r"\bExercise\s+\d+:", re.I)
_TITLE_RUN = re.compile(
    r"(?:[A-Z][a-z]+(?:'[a-z]+)?)(?:\s+(?:[A-Z][a-z]+(?:'[a-z]+)?|[&][a-z]+|[A-Z]{2,})){2,}"
)


def _looks_like_heading_stitch(text: str) -> bool:
    """Chapter-title chains (common in bad RAG hits) vs real paragraphs."""
    sample = text.strip()[:900]
    if _EXERCISE_HEADING.search(sample):
        return True
    periods = sample.count(".")
    title_runs = _TITLE_RUN.findall(sample)
    if len(title_runs) >= 4:
        return True
    if len(title_runs) >= 3 and periods <= 1 and len(sample) > 160:
        return True
    words = re.findall(r"\b[\w']+\b", sample)
    if len(words) >= 22:
        cap_starts = sum(1 for w in words if w[0].isupper())
        if cap_starts / len(words) > 0.52 and periods <= 1:
            return True
    return False


def is_junk_book_chunk(text: str | None) -> bool:
    if not text or len(text.strip()) < 80:
        return True
    sample = text.strip()[:800]
    lower = sample.lower()
    for pat in _JUNK_PATTERNS:
        if pat.search(sample):
            return True
    hits = sum(1 for phrase in _BOILERPLATE_SUBSTRINGS if phrase in lower)
    if hits >= 2:
        return True
    if hits >= 1 and len(sample) < 450:
        return True
    if lower.count("chapter") >= 4 and len(sample) < 550:
        return True
    if _TOC_LINE.search(sample) or len(_TOC_LINE.findall(sample)) >= 2:
        return True
    letters = [c for c in sample if c.isalpha()]
    if letters:
        upper_ratio = sum(1 for c in letters if c.isupper()) / len(letters)
        if upper_ratio > 0.55 and ("copyright" in lower or "rights reserved" in lower):
            return True
    words = re.findall(r"[a-zA-Z]{3,}", lower)
    if len(words) < 12:
        return True
    if _looks_like_heading_stitch(sample):
        return True
    return False


def _substantive_score(text: str) -> float:
    """0–1 score for investable prose vs front matter."""
    lower = text.lower()
    score = 0.45
    invest_words = (
        "invest",
        "valuation",
        "margin",
        "earnings",
        "dividend",
        "market",
        "risk",
        "return",
        "growth",
        "price",
        "stock",
        "portfolio",
    )
    hits = sum(1 for w in invest_words if w in lower)
    score += min(0.35, hits * 0.05)
    if len(text) >= 200:
        score += 0.1
    if len(text) >= 400:
        score += 0.05
    digit_ratio = sum(c.isdigit() for c in text) / max(len(text), 1)
    if digit_ratio > 0.15:
        score -= 0.25
    return max(0.0, min(1.0, score))


def substantive_chunk_score(text: str) -> float:
    """Public helper for eval: investable prose vs front matter (0–1)."""
    return _substantive_score(text or "")


def filter_rag_results(
    results: List[Dict[str, Any]], *, limit: int = 3, min_similarity: float = 0.34
) -> List[Dict[str, Any]]:
    """Return up to `limit` substantive hits, reranked by similarity × quality."""
    ranked: List[tuple[float, Dict[str, Any]]] = []
    for item in results or []:
        text = item.get("text") or ""
        if is_junk_book_chunk(text):
            continue
        sim = float(item.get("similarity") or 0.0)
        if sim < min_similarity:
            continue
        quality = _substantive_score(text)
        if quality < 0.42:
            continue
        ranked.append((sim * 0.65 + quality * 0.35, item))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in ranked[:limit]]