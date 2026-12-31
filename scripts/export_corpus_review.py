#!/usr/bin/env python3
"""Export one markdown file per book for hand editorial review."""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.build_book_rag_manifest import chunk_book, chunk_page, resolve_chunks_path  # noqa: E402


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return s[:80] or "book"


def main() -> None:
    chunks_path = resolve_chunks_path()
    chunks = json.loads(chunks_path.read_text(encoding="utf-8"))
    by_book: dict[str, list[dict]] = defaultdict(list)
    for row in chunks:
        if isinstance(row, dict):
            by_book[chunk_book(row) or "unknown"].append(row)

    out_dir = ROOT / "data" / "corpus_review"
    out_dir.mkdir(parents=True, exist_ok=True)
    for book, rows in sorted(by_book.items()):
        rows.sort(key=lambda r: (chunk_page(r) or 0, str(r.get("id") or "")))
        path = out_dir / f"{slugify(book)}.md"
        lines = [f"# {book} ({len(rows)} excerpts)\n"]
        for row in rows:
            cid = str(row.get("id") or "")
            page = chunk_page(row)
            text = str(row.get("text") or "").strip()
            if len(text) > 700:
                text = text[:700] + "…"
            lines.append(f"## {cid}")
            lines.append(f"page {page if page is not None else 'n/a'}\n")
            lines.append(text)
            lines.append("")
        path.write_text("\n".join(lines), encoding="utf-8")
        print(f"Wrote {path} ({len(rows)} excerpts)")


if __name__ == "__main__":
    main()