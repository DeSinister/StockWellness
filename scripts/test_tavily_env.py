#!/usr/bin/env python3
"""Load TAVILY_API_KEY from a .env file and probe Tavily search API."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import requests

TAVILY_URL = "https://api.tavily.com/search"


def clean_env(value: str) -> str:
    val = (value or "").strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
        val = val[1:-1].strip()
    return val


def parse_env_file(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, _, val = line.partition("=")
        out[key.strip()] = clean_env(val)
    return out


def mask_key(key: str) -> str:
    if not key:
        return "<empty>"
    if len(key) <= 8:
        return "*" * len(key)
    return f"{key[:4]}...{key[-4:]} (len={len(key)})"


def probe_tavily(api_key: str, *, use_bearer: bool) -> tuple[int, str]:
    payload = {
        "query": "US stock market news today",
        "search_depth": "basic",
        "max_results": 1,
    }
    if use_bearer:
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }
        body = payload
    else:
        headers = {"Content-Type": "application/json"}
        body = {**payload, "api_key": api_key}

    resp = requests.post(TAVILY_URL, json=body, headers=headers, timeout=20)
    return resp.status_code, resp.text[:500]


def main() -> int:
    parser = argparse.ArgumentParser(description="Test Tavily API key from a .env file")
    parser.add_argument("env_path", type=Path, help="Path to .env file")
    parser.add_argument(
        "--var",
        default="TAVILY_API_KEY",
        help="Env variable name (default: TAVILY_API_KEY)",
    )
    args = parser.parse_args()

    if not args.env_path.is_file():
        print(f"ERROR: not a file: {args.env_path}", file=sys.stderr)
        return 1

    env = parse_env_file(args.env_path)
    key = clean_env(env.get(args.var, ""))
    print(f"File: {args.env_path}")
    print(f"Variable: {args.var}")
    print(f"Key: {mask_key(key)}")
    if key and not key.startswith("tvly-"):
        print("WARN: Tavily keys usually start with 'tvly-'")

    if not key or "your_" in key.lower() or key.endswith("_here"):
        print("ERROR: key missing or still a placeholder")
        return 2

    print("\n--- Bearer header (current app behavior) ---")
    code_b, body_b = probe_tavily(key, use_bearer=True)
    print(f"HTTP {code_b}")
    print(body_b)
    if code_b == 200:
        try:
            data = json.loads(body_b) if body_b.startswith("{") else {}
        except json.JSONDecodeError:
            pass
        else:
            print(f"OK: {len(data.get('results') or [])} results")
        return 0

    print("\n--- Legacy api_key in JSON body (comparison) ---")
    code_l, body_l = probe_tavily(key, use_bearer=False)
    print(f"HTTP {code_l}")
    print(body_l)

    return 1 if code_b != 200 else 0


if __name__ == "__main__":
    sys.exit(main())
