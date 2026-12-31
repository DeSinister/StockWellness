#!/usr/bin/env python3
"""Fail if server-owned brief fields leak catalog tokens into user-visible copy."""

from __future__ import annotations

import sys

sys.path.insert(0, ".")

from utils.brief_quality import user_facing_violations
from utils.grounded_fields import macro_view_from_bundle


def test_macro_display_clean():
    bundle = {
        "global_source": "tavily",
        "global_news": [{"title": "Fed keeps hiking rates", "description": ""}],
    }
    text = macro_view_from_bundle(bundle)
    bad = user_facing_violations(text)
    assert not bad, (text, bad)


def test_detects_leak():
    bad = user_facing_violations("Cite news.macro.0 in risks")
    assert bad


def test_audit_flags_block_prefix():
    from utils.brief_quality import audit_user_facing_analysis

    warnings = audit_user_facing_analysis({"macro_view": "Cite news.macro.0"})
    assert any(w.startswith("block:leaked_internal_text") for w in warnings)


if __name__ == "__main__":
    test_macro_display_clean()
    test_detects_leak()
    print("OK user-facing prose checks")