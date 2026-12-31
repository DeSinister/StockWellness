#!/usr/bin/env python3
"""
Briefing + Task manifest for the offline architecture council (Cursor only).

Does not call external APIs. Spawn one Cursor Task per persona; pass model=cursor_model.

  python3 scripts/run_architecture_council.py --manifest
  python3 scripts/run_architecture_council.py --briefing-only > /tmp/council-briefing.md
  python3 scripts/merge_council_reviews.py   # after saving JSON under scripts/council_reviews/
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PERSONAS_PATH = Path(__file__).with_name("council_personas.json")
BRIEFING_PATHS = (
    ROOT / "README.md",
    ROOT / "scripts" / "AGENT_COUNCIL.md",
    ROOT / "utils" / "publish_gate.py",
    ROOT / "utils" / "brief_quality.py",
    ROOT / "utils" / "evidence_pack.py",
)

MAX_CHARS_PER_FILE = 28_000


def load_briefing() -> str:
    parts: list[str] = []
    for path in BRIEFING_PATHS:
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if len(text) > MAX_CHARS_PER_FILE:
            text = text[:MAX_CHARS_PER_FILE] + "\n\n[truncated]\n"
        parts.append(f"## File: {path.relative_to(ROOT)}\n\n{text}")
    return "\n\n---\n\n".join(parts)


def persona_task_prompt(persona: dict) -> str:
    return f"""Architecture council — persona: **{persona['label']}** (`{persona['id']}`).

Review StockWellness **pipeline architecture and publish gates** from the briefing in the parent chat (or attached file). Do not run `/analyze` unless asked.

Return **only** a JSON object:
{{
  "persona_id": "{persona['id']}",
  "cursor_model": "{persona['cursor_model']}",
  "completeness": 1-5,
  "correctness": 1-5,
  "relevance": 1-5,
  "groundedness": 1-5,
  "gaps": ["short actionable items — catalog, gates, filters; not more agents on every request"]
}}

Scores are design opinions. Name what `brief_quality` / `publish_gate` would still miss.
"""


def print_manifest(roster: dict) -> None:
    sub = roster.get("subagent_type", "generalPurpose")
    print("# Cursor Task manifest (one task per row)\n")
    print("| persona_id | cursor_model | subagent_type |")
    print("|------------|--------------|---------------|")
    for p in roster["personas"]:
        print(f"| {p['id']} | `{p['cursor_model']}` | {sub} |")
    print("\n## Task description (prepend briefing via --briefing-only)\n")
    for p in roster["personas"]:
        print(f"### {p['id']} — model `{p['cursor_model']}`\n")
        print(persona_task_prompt(p))
        print(f"\nSave output to: `scripts/council_reviews/{p['id']}.json`\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Cursor-only architecture council helpers")
    parser.add_argument("--briefing-only", action="store_true")
    parser.add_argument("--manifest", action="store_true", help="Print per-persona Task models and prompts")
    args = parser.parse_args()

    roster = json.loads(PERSONAS_PATH.read_text())

    if args.briefing_only:
        print(load_briefing())
        return 0

    if args.manifest:
        print_manifest(roster)
        return 0

    parser.print_help()
    print("\nTypical flow:", file=sys.stderr)
    print("  1. python3 scripts/run_architecture_council.py --manifest", file=sys.stderr)
    print("  2. python3 scripts/run_architecture_council.py --briefing-only  # attach to each Task", file=sys.stderr)
    print("  3. Spawn 7 Tasks in Cursor with model = cursor_model from council_personas.json", file=sys.stderr)
    print("  4. python3 scripts/merge_council_reviews.py", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())