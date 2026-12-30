"""Trim payloads for instrumented eval traces."""

from __future__ import annotations

from typing import Any, Dict, List


def slim_articles(articles: List[Dict], limit: int = 8) -> List[Dict[str, Any]]:
    out = []
    for a in (articles or [])[:limit]:
        out.append(
            {
                "title": a.get("title"),
                "published_at": a.get("published_at"),
                "source": a.get("source"),
                "url": a.get("url"),
            }
        )
    return out


def slim_rag_raw(results: List[Dict], limit: int = 5) -> List[Dict[str, Any]]:
    rows = []
    for r in (results or [])[:limit]:
        text = (r.get("text") or "")[:220]
        rows.append(
            {
                "book_name": r.get("book_name"),
                "page": r.get("page"),
                "similarity": r.get("similarity"),
                "text_preview": text + ("…" if len(r.get("text") or "") > 220 else ""),
            }
        )
    return rows