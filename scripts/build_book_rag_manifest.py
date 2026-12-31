#!/usr/bin/env python3
"""
Read rag/chunks.json, classify every excerpt, and build a filler blocklist for retrieval.

Outputs:
  data/book_rag_manifest.json
    - filler_excerpt_ids: corpus chunk ids classified as filler
    - filler_excerpt_fingerprints: sha256 prefixes of filler text (matches Lambda truncation)
  cache/rag/chunks_annotated.json  (quality=substantive|filler on each row)

Usage:
  STOCKWELLNESS_CHUNKS_PATH=~/Desktop/Portfolio/StockWellness/cache/rag/chunks.json \\
    python scripts/build_book_rag_manifest.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.book_corpus import excerpt_fingerprint
from utils.book_excerpt_editorial import editorial_excerpt_quality


def chunk_book(row: dict) -> str:
    return str(row.get("book_name") or row.get("book") or "").strip()


def chunk_page(row: dict) -> int | None:
    raw = row.get("page_number")
    if raw is None:
        raw = row.get("page")
    try:
        return int(float(raw))
    except (TypeError, ValueError):
        return None


def resolve_chunks_path() -> Path:
    env = os.environ.get("STOCKWELLNESS_CHUNKS_PATH", "").strip()
    if env:
        return Path(env).expanduser()
    candidates = [
        ROOT / "cache" / "rag" / "chunks.json",
        Path.home() / "Desktop" / "Portfolio" / "StockWellness" / "cache" / "rag" / "chunks.json",
    ]
    for path in candidates:
        if path.is_file() and path.stat().st_size > 0:
            return path
    raise FileNotFoundError(
        "chunks.json not found. Set STOCKWELLNESS_CHUNKS_PATH or copy Portfolio "
        "StockWellness/cache/rag/chunks.json into cache/rag/."
    )


def main() -> None:
    chunks_path = resolve_chunks_path()
    with chunks_path.open(encoding="utf-8") as f:
        chunks = json.load(f)
    if not isinstance(chunks, list):
        raise SystemExit("chunks.json must be a JSON array")

    if chunks and not any(chunk_book(r) for r in chunks[: min(100, len(chunks))]):
        raise SystemExit(
            "chunks missing book_name/book fields — expected Portfolio rag/chunks.json schema"
        )

    annotated = []
    filler_ids: list[str] = []
    filler_fps: set[str] = set()
    substantive = 0
    filler = 0

    for row in chunks:
        if not isinstance(row, dict):
            continue
        text = str(row.get("text") or "")
        book_name = chunk_book(row)
        page = chunk_page(row)
        quality = editorial_excerpt_quality(
            text,
            book_name=book_name,
            page=page,
            chunk_id=str(row.get("id") or ""),
        )
        if quality == "filler":
            filler += 1
            cid = row.get("id")
            if cid:
                filler_ids.append(str(cid))
            filler_fps.add(excerpt_fingerprint(text))
        else:
            substantive += 1
        annotated.append({**row, "quality": quality})

    manifest = {
        "version": 2,
        "source_chunks": str(chunks_path),
        "chunk_count": len(annotated),
        "substantive_chunks": substantive,
        "filler_chunks": filler,
        "filler_excerpt_ids": sorted(set(filler_ids)),
        "filler_excerpt_fingerprints": sorted(filler_fps),
    }

    out_manifest = ROOT / "data" / "book_rag_manifest.json"
    out_manifest.parent.mkdir(parents=True, exist_ok=True)
    out_manifest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    out_chunks = ROOT / "cache" / "rag" / "chunks_annotated.json"
    out_chunks.parent.mkdir(parents=True, exist_ok=True)
    out_chunks.write_text(json.dumps(annotated, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"Read {len(annotated)} chunks from {chunks_path}")
    print(
        f"Filler blocklist: {len(manifest['filler_excerpt_ids'])} ids, "
        f"{len(manifest['filler_excerpt_fingerprints'])} fingerprints"
    )
    print(f"Wrote {out_manifest}")
    print(f"Wrote {out_chunks} (optional S3 upload as rag/chunks.json)")


if __name__ == "__main__":
    main()