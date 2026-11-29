#!/usr/bin/env python3
"""Quick smoke test for Finnhub + Tavily keys and NewsAPI bundle."""

import os
import sys

import requests
from dotenv import load_dotenv

load_dotenv()

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def mask(value: str) -> str:
    if not value:
        return "(missing)"
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}...{value[-4:]} ({len(value)} chars)"


def test_finnhub(api_key: str) -> bool:
    print("\n=== Finnhub (company news for AAPL) ===")
    url = "https://finnhub.io/api/v1/company-news"
    params = {
        "symbol": "AAPL",
        "from": "2026-11-01",
        "to": "2026-11-28",
        "token": api_key,
    }
    try:
        resp = requests.get(url, params=params, timeout=20)
        print(f"HTTP {resp.status_code}")
        if resp.status_code != 200:
            print(resp.text[:400])
            return False
        data = resp.json()
        if not isinstance(data, list):
            print("Unexpected payload:", str(data)[:400])
            return False
        print(f"Articles: {len(data)}")
        for item in data[:3]:
            print(f"- {item.get('headline', '(no headline)')[:100]}")
            print(f"  source={item.get('source')} url={item.get('url', '')[:80]}")
        return True
    except Exception as exc:
        print(f"Error: {exc}")
        return False


def test_tavily(api_key: str) -> bool:
    print("\n=== Tavily (global market themes search) ===")
    url = "https://api.tavily.com/search"
    payload = {
        "api_key": api_key,
        "query": "geopolitical risk interest rates stock market impact",
        "search_depth": "basic",
        "include_answer": True,
        "max_results": 5,
    }
    try:
        resp = requests.post(url, json=payload, timeout=30)
        print(f"HTTP {resp.status_code}")
        if resp.status_code != 200:
            print(resp.text[:400])
            return False
        data = resp.json()
        answer = data.get("answer") or ""
        results = data.get("results") or []
        if answer:
            print(f"Answer: {answer[:250]}{'...' if len(answer) > 250 else ''}")
        print(f"Results: {len(results)}")
        for item in results[:3]:
            print(f"- {item.get('title', '(no title)')[:100]}")
            print(f"  url={item.get('url', '')[:90]}")
        return True
    except Exception as exc:
        print(f"Error: {exc}")
        return False


def main() -> int:
    finnhub = os.getenv("FINNHUB_API_KEY", "").strip()
    tavily = os.getenv("TAVILY_API_KEY", "").strip()

    print("Loaded keys from environment / .env")
    print(f"FINNHUB_API_KEY: {mask(finnhub)}")
    print(f"TAVILY_API_KEY:  {mask(tavily)}")

    if not finnhub and not tavily:
        print("\nNeither key is set. Add them to .env, for example:")
        print("FINNHUB_API_KEY=...")
        print("TAVILY_API_KEY=...")
        return 1

    ok = True
    if finnhub:
        ok = test_finnhub(finnhub) and ok
    else:
        print("\nSkipping Finnhub (key missing)")
        ok = False

    if tavily:
        ok = test_tavily(tavily) and ok
    else:
        print("\nSkipping Tavily (key missing)")
        ok = False

    try:
        from utils.news_api import NewsAPI

        print("\n=== NewsAPI bundle (AAPL / Technology) ===")
        bundle = NewsAPI().fetch_news_bundle("AAPL", sector="Technology")
        print(
            f"company={len(bundle.get('company_news', []))} "
            f"global={len(bundle.get('global_news', []))} "
            f"source={bundle.get('global_source')}"
        )
        if bundle.get("macro_brief"):
            print(f"macro_brief: {bundle['macro_brief'][:200]}...")
    except Exception as exc:
        print(f"Bundle test error: {exc}")
        ok = False

    print("\n=== Summary ===")
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
