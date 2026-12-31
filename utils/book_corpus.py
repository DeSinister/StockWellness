"""Block known filler excerpts from book RAG (by corpus chunk id + text fingerprint)."""

from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, FrozenSet, Set

_ROOT = Path(__file__).resolve().parents[1]
_MANIFEST_PATH = _ROOT / "data" / "book_rag_manifest.json"

# Align with Lambda truncation in lambda_function_semantic.py (text[:500]).
_FINGERPRINT_MAX_CHARS = 480


def book_name_is_one_up_on_wall_street(book_name: str | None) -> bool:
    blob = str(book_name or "").strip().lower()
    return "one up on wall street" in blob


def normalize_excerpt_text(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip().lower())


def excerpt_fingerprint(text: str, *, max_len: int = _FINGERPRINT_MAX_CHARS) -> str:
    blob = normalize_excerpt_text(text)[:max_len]
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:32]


@lru_cache(maxsize=1)
def load_book_rag_manifest() -> Dict[str, Any]:
    if not _MANIFEST_PATH.is_file():
        return {"version": 0, "filler_excerpt_ids": [], "filler_excerpt_fingerprints": []}
    try:
        with _MANIFEST_PATH.open(encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {"version": 0, "filler_excerpt_ids": [], "filler_excerpt_fingerprints": []}
    return data if isinstance(data, dict) else {"version": 0}


@lru_cache(maxsize=1)
def _filler_id_set() -> FrozenSet[str]:
    manifest = load_book_rag_manifest()
    ids = manifest.get("filler_excerpt_ids") or manifest.get("filler_chunk_ids") or []
    return frozenset(str(x) for x in ids if x)


@lru_cache(maxsize=1)
def _filler_fingerprint_set() -> FrozenSet[str]:
    manifest = load_book_rag_manifest()
    fps = manifest.get("filler_excerpt_fingerprints") or manifest.get("filler_fingerprints") or []
    return frozenset(str(x) for x in fps if x)


def is_listed_filler_excerpt(item: Dict[str, Any]) -> bool:
    """True when this retrieval row matches a corpus excerpt classified as filler."""
    for key in ("chunk_id", "id", "corpus_id"):
        cid = item.get(key)
        if cid and str(cid) in _filler_id_set():
            return True
    text = str(item.get("text") or "")
    if not text.strip():
        return False
    if excerpt_fingerprint(text) in _filler_fingerprint_set():
        return True
    return False


def is_corpus_substantive_hit(item: Dict[str, Any]) -> bool:
    """False for known filler excerpts from the corpus blocklist."""
    return not is_listed_filler_excerpt(item)


def clear_manifest_cache() -> None:
    load_book_rag_manifest.cache_clear()
    _filler_id_set.cache_clear()
    _filler_fingerprint_set.cache_clear()