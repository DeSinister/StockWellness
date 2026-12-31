"""Re-apply macro filters whenever a news bundle is loaded (live, disk, or report cache)."""

from __future__ import annotations

from typing import Any, Dict, List

from .macro_filters import filter_macro_articles, prepare_macro_display


def refresh_news_bundle(
    bundle: Dict[str, Any],
    *,
    sector: str = "N/A",
    macro_limit: int = 5,
    display_limit: int = 5,
) -> Dict[str, Any]:
    """Deterministic macro tape for evidence IDs and section IV."""
    out = dict(bundle)
    raw: List[Dict[str, Any]] = list(out.get("global_news") or [])
    filtered = filter_macro_articles(raw, limit=macro_limit)
    display = prepare_macro_display(filtered, sector=sector, limit=display_limit)
    display = [
        a
        for a in display
        if (a.get("source") or "").lower() != "offline_stub"
        and "placeholder (offline)" not in (a.get("title") or "").lower()
        and "unavailable (api limit)" not in (a.get("title") or "").lower()
    ]
    out["global_news"] = display
    src = str(out.get("global_source") or "none")
    if not display and src not in ("offline_stub", "none", ""):
        out["global_source"] = f"{src}:filtered_empty"
    return out