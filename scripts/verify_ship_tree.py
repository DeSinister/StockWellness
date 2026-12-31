#!/usr/bin/env python3
"""Fail if git-tracked ship paths are empty (iCloud copy mistakes)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRACKED_SUFFIXES = {".py", ".html", ".js", ".css", ".json", ".md", ".txt", ".yml", ".yaml"}
TRACKED_NAMES = {"Dockerfile", "env_template.txt"}
ALLOW_EMPTY = {
    "utils/price_context.py",
    "lambda_deploy/buildspec.yml",
}


def main() -> int:
    out = subprocess.check_output(
        ["git", "ls-files"],
        cwd=ROOT,
        text=True,
    )
    empty: list[str] = []
    for rel in out.splitlines():
        rel = rel.strip()
        if not rel or rel in ALLOW_EMPTY:
            continue
        path = ROOT / rel
        if "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        if path.suffix not in TRACKED_SUFFIXES and path.name not in TRACKED_NAMES:
            continue
        if not path.is_file():
            continue
        if path.stat().st_size == 0:
            empty.append(rel)
    if empty:
        print("Empty tracked ship files (restore before push):", file=sys.stderr)
        for rel in sorted(empty):
            print(f"  {rel}", file=sys.stderr)
        return 1
    print(f"OK: no empty tracked files under {ROOT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())