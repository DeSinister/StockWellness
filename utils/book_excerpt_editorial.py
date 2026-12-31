"""
Editorial judgment for corpus excerpts (human criteria coded once — not runtime regex junk filters).

Used only when building data/book_rag_manifest.json, not during /analyze.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

from utils.book_corpus import book_name_is_one_up_on_wall_street

_ROOT = Path(__file__).resolve().parents[1]
_EXTRA_FILLER_PATH = _ROOT / "data" / "editorial_filler_ids.json"

Quality = Literal["filler", "substantive"]

# Hand-checked Little Book excerpts (full read of corpus_review markdown).
_LITTLE_BOOK_FILLER_IDS = frozenset(
    {
        "0a6ede026054a8c3edf273c147853d7b",
        "b37cd92eecbd96aa8df4ec7211c177e0",
        "75744855af994ed311d8c2aaaf7efa6a",
        "56a2c50678ae3cb1185a6ed43662bff5",
        "1012053ca068465ca447f1b0d78317f0",
        "6146433682eaacc3b5679d3bc64906dc",
        "44cb50c9914b95ee6a81290fa9bd168d",
        "419174c1609d84de39588dbcac02530b",
    }
)

_CONTROL_OR_PRIVATE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


@lru_cache(maxsize=1)
def _extra_filler_ids() -> frozenset[str]:
    if not _EXTRA_FILLER_PATH.is_file():
        return frozenset()
    try:
        data = json.loads(_EXTRA_FILLER_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return frozenset()
    if isinstance(data, dict):
        raw = data.get("filler_excerpt_ids") or data.get("ids") or []
    else:
        raw = data
    return frozenset(str(x).strip() for x in raw if str(x).strip())


def _letter_ratio(text: str) -> float:
    letters = sum(1 for c in text if c.isalpha())
    return letters / max(len(text), 1)


def _looks_like_garbled_scan(text: str) -> bool:
    if _CONTROL_OR_PRIVATE.search(text):
        return True
    sample = text[:500]
    if sum(1 for line in sample.splitlines() if len(line.strip()) == 1 and line.strip().isalpha()) >= 8:
        return True
    words = re.findall(r"\b[a-zA-Z]{4,}\b", sample)
    if len(words) < 8 and len(sample) > 200:
        return True
    many_caps = sum(1 for w in words if w.isupper())
    if words and many_caps / len(words) > 0.55 and _letter_ratio(sample) > 0.85:
        return True
    return False


def _looks_like_title_only(text: str) -> bool:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) < 4:
        return False
    joined = " ".join(lines[:12]).lower()
    if "fair share of stock market" in joined or "common sense" in joined and "investing" in joined:
        if not re.search(r"\b(chapter|index fund|margin|expense|dividend|earnings)\b", joined):
            vertical = sum(1 for ln in lines if len(ln) == 1)
            if vertical >= 4 or "john wiley" in joined:
                return True
    return False


def _looks_like_copyright_block(text: str) -> bool:
    lower = text.lower()
    hits = sum(
        1
        for phrase in (
            "all rights reserved",
            "copyright ©",
            "copyright (c)",
            "no part of this publication",
            "library of congress",
            "permission requests",
            "prior written permission of the publisher",
        )
        if phrase in lower
    )
    return hits >= 2 or ("copyright" in lower and "reproduced" in lower)


def _looks_like_dedication(text: str) -> bool:
    blob = text.strip()[:400]
    if re.match(r"^To\s+[A-Z]", blob):
        if re.search(r"professor|nobel|laureate|mentor|inspiration|dedication", blob, re.I):
            return True
    if "dedicated to" in blob.lower()[:120]:
        return True
    return False


def _looks_like_table_of_contents(text: str) -> bool:
    lower = text.lower()
    if "table of contents" in lower:
        return True
    if "contents" not in lower[:80]:
        return False
    chapter_hits = len(re.findall(r"\bchapter\s+(one|two|three|four|five|six|seven|eight|nine|ten|\d+)", lower))
    if chapter_hits >= 3:
        return True
    if re.search(r"chapter\s+\w+.*\n.*\d{1,3}\s*$", text, re.I | re.M):
        if chapter_hits >= 2:
            return True
    lesson_dots = text.count("…") + text.count("...")
    if "lesson" in lower and lesson_dots >= 4:
        return True
    if re.search(r"\.{5,}\s*\d+", text):
        return True
    return False


def _looks_like_series_catalog(text: str) -> bool:
    lower = text.lower()
    if "big profits series" in lower or "books in the" in lower and "little book" in lower:
        return True
    if "other books in the" in lower or "also by the author" in lower:
        return True
    return False


def _looks_like_running_header_only(text: str) -> bool:
    """Page ornaments with almost no teaching body."""
    stripped = text.strip()
    if len(stripped) > 450:
        return False
    body = re.sub(r"\[[IVXLC]+\]", "", stripped, flags=re.I)
    body = re.sub(r"\b(INTRODUCTION|CONTENTS|CHAPTER\s+\w+)\b", "", body, flags=re.I)
    body = re.sub(r"\s+", " ", body).strip()
    if len(body) < 80:
        return True
    return False


def _looks_like_index_or_ack_only(text: str) -> bool:
    lower = text.lower()[:200]
    if lower.startswith("index") or lower.startswith("acknowledgment"):
        return True
    if re.match(r"^endnotes?\b", lower):
        return True
    return False


def editorial_excerpt_quality(
    text: str,
    *,
    book_name: str = "",
    page: int | None = None,
    chunk_id: str = "",
) -> Quality:
    """
    Would a reader learn something about investing from this excerpt alone?
    """
    if chunk_id and (chunk_id in _LITTLE_BOOK_FILLER_IDS or chunk_id in _extra_filler_ids()):
        return "filler"

    if not text or len(text.strip()) < 60:
        return "filler"

    skip_garbled = book_name_is_one_up_on_wall_street(book_name)
    if not skip_garbled and _looks_like_garbled_scan(text):
        return "filler"
    if _looks_like_copyright_block(text):
        return "filler"
    if _looks_like_dedication(text):
        return "filler"
    if _looks_like_table_of_contents(text):
        return "filler"
    if _looks_like_series_catalog(text):
        return "filler"
    if _looks_like_title_only(text):
        return "filler"
    if _looks_like_index_or_ack_only(text):
        return "filler"
    if _looks_like_running_header_only(text):
        return "filler"

    return "substantive"