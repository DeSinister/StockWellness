#!/usr/bin/env python3
"""Merge README-only council JSON recommendations."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

DIR = Path(__file__).with_name("readme_council")


def main() -> int:
    files = sorted(DIR.glob("*.json"))
    if not files:
        print("No files in", DIR)
        return 1
    all_recs = []
    guardrails = set()
    for path in files:
        data = json.loads(path.read_text())
        model = data.get("cursor_model", "?")
        print(f"\n## {path.stem} ({model})\n")
        for rec in data.get("recommendations") or []:
            if isinstance(rec, dict):
                all_recs.append((path.stem, rec))
                print(f"- [{rec.get('priority','?')}] {rec.get('metric')}: {rec.get('change')}")
        for g in data.get("scope_guardrails") or []:
            guardrails.add(str(g))

    titles = Counter()
    for _, rec in all_recs:
        titles[str(rec.get("change", ""))[:120]] += 1
    print("\n## Repeated recommendations (2+)\n")
    for title, n in titles.most_common():
        if n >= 2:
            print(f"- ({n}x) {title}")
    if guardrails:
        print("\n## Shared guardrails\n")
        for g in sorted(guardrails):
            print(f"- {g}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())