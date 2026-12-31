#!/usr/bin/env python3

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.llm_client_lambda_api import BOOK_QUERY_MAX, expand_book_queries
from utils.book_corpus import (
    clear_manifest_cache,
    excerpt_fingerprint,
    is_corpus_substantive_hit,
    is_listed_filler_excerpt,
)
from utils.rag_filters import dedupe_book_hits, is_junk_book_chunk, select_book_excerpts


def _chunk(book: str, page: str, sim: float, text: str) -> dict:
    return {
        "book_name": book,
        "page": page,
        "similarity": sim,
        "text": text,
    }


_GOOD_TEXT = (
    "Investors should demand a margin of safety between price and intrinsic value. "
    "The market often misprices stocks in the short term while business earnings "
    "and competitive advantages matter over long horizons. Risk management and "
    "diversification protect against permanent capital loss when valuations stretch."
)


def test_filler_blocklist_matches_id_and_fingerprint(monkeypatch, tmp_path):
    dedic = (
        "To Paul A. Samuelson, professor of economics at Massachusetts Institute of "
        "Technology, Nobel Laureate, investment sage."
    )
    fp = excerpt_fingerprint(dedic)
    manifest = {
        "version": 2,
        "filler_excerpt_ids": ["abc123"],
        "filler_excerpt_fingerprints": [fp],
    }
    path = tmp_path / "book_rag_manifest.json"
    path.write_text(__import__("json").dumps(manifest), encoding="utf-8")
    import utils.book_corpus as bc

    monkeypatch.setattr(bc, "_MANIFEST_PATH", path)
    clear_manifest_cache()
    assert is_listed_filler_excerpt({"chunk_id": "abc123", "text": "other"})
    assert is_listed_filler_excerpt({"text": dedic})
    assert is_corpus_substantive_hit({"text": "Index funds beat stock picking over decades."})
    clear_manifest_cache()


def test_dedication_opener_is_junk():
    text = (
        "To Paul A. Samuelson, professor of economics at Massachusetts Institute of "
        "Technology, Nobel Laureate, investment sage. In 1948 when I was a student at "
        "Princeton University, his classic textbook introduced generations to markets."
    )
    assert is_junk_book_chunk(text)


def test_expand_book_queries_fills_to_max_with_fallbacks():
    got = expand_book_queries(["quality moat earnings"])
    assert len(got) == BOOK_QUERY_MAX
    assert got[0] == "quality moat earnings"


def test_dedupe_book_hits_keeps_distinct_pages():
    rows = [
        _chunk("Intelligent Investor", "42", 0.5, _GOOD_TEXT),
        _chunk("Intelligent Investor", "42", 0.4, _GOOD_TEXT),
        _chunk("One Up On Wall Street", "88", 0.45, _GOOD_TEXT),
    ]
    out = dedupe_book_hits(rows)
    assert len(out) == 2


def test_one_up_garbled_text_not_junk_at_runtime():
    garbled = (
        "1FUFS -ZODI JT BNFSJDBT OVNCFSPOF POOFZ NBOBHFS )JT NBOUSB \"WFSBHF "
        "JOWFTUPST DBO CFDPNF FYQFSUT JO UIFJS PXO GJFME BOE DBO QJDL XJOOJOH TUPDLT"
    )
    assert not is_junk_book_chunk(garbled, book_name="One Up On Wall Street")
    picked = select_book_excerpts(
        [_chunk("One Up On Wall Street", "88", 0.45, garbled)],
        excerpt_limit=1,
        pool_limit=4,
    )
    assert len(picked) == 1


def test_select_book_excerpts_returns_multiple_from_pool():
    merged = []
    for i in range(5):
        merged.append(
            _chunk(
                f"Book{i}",
                str(10 + i),
                0.4 + i * 0.02,
                _GOOD_TEXT + f" Segment {i} valuation growth risk.",
            )
        )
    picked = select_book_excerpts(merged, excerpt_limit=3, pool_limit=12)
    assert len(picked) == 3
    books = {r["book_name"] for r in picked}
    assert len(books) == 3