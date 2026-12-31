#!/usr/bin/env python3
"""Merge scripts/council_reviews/*.json into one backlog-friendly summary."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

REVIEWS = Path(__file__).with_name("council_reviews")


def main() -> int:
    files = sorted(REVIEWS.glob("*.json"))
    if not files:
        print("No reviews in", REVIEWS)
        return 1

    reviews = [json.loads(p.read_text()) for p in files]
    models = [
        r.get("cursor_model") or r.get("model_used") or "unknown" for r in reviews
    ]
    gap_counts: Counter[str] = Counter()
    for r in reviews:
        for g in r.get("gaps") or []:
            if isinstance(g, str) and g.strip():
                gap_counts[g.strip()] += 1

    print("# Council merge\n")
    print("Models:", ", ".join(f"{f.stem}={m}" for f, m in zip(files, models)))
    print("\n## Per-persona scores\n")
    for path, r in zip(files, reviews):
        print(
            f"- **{path.stem}** ({r.get('cursor_model') or r.get('model_used')}): "
            f"comp={r.get('completeness')} corr={r.get('correctness')} "
            f"rel={r.get('relevance')} grd={r.get('groundedness')}"
        )

    print("\n## Gaps mentioned more than once\n")
    for gap, n in gap_counts.most_common():
        if n > 1:
            print(f"- ({n}x) {gap}")

    print("\n## All gaps\n")
    for gap, n in gap_counts.most_common():
        print(f"- ({n}x) {gap}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())