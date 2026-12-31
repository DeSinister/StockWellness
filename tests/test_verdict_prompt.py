#!/usr/bin/env python3

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.llm_client_lambda_api import (  # noqa: E402
    build_verdict_user_prompt,
    verdict_evidence_catalog_text,
)


def test_verdict_uses_full_catalog_not_research_memo():
    unique = "CATALOG_MARKER_" + ("x" * 4000)
    pack = {"prompt_text": unique, "trend": {"available": True, "last_close": 100}}
    text = verdict_evidence_catalog_text(pack)
    assert unique in text
    assert len(text) == len(unique)

    prompt = build_verdict_user_prompt(
        company_data={"name": "Test Inc", "symbol": "TST"},
        evidence_pack=pack,
        book_queries=["margin of safety valuation"],
        book_context="No matched book excerpts.",
        web_lines="",
        company_headline_block="COMPANY HEADLINES:\n(none)\n",
        macro_headline_block="MACRO HEADLINES:\n(none)\n",
        obligations_block="PUBLISH OBLIGATIONS:\n- example",
        anchor_block="ANCHOR FACTS:\n- Price tape: ok",
    )
    assert "RESEARCH MEMO" not in prompt
    assert unique in prompt
    assert "EVIDENCE CATALOG" in prompt
    assert "margin of safety valuation" in prompt