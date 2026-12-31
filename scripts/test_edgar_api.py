#!/usr/bin/env python3
"""Smoke test SEC EDGAR data.sec.gov APIs (no API key; User-Agent required)."""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

from typing import Any, Dict, List, Optional, Tuple

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.sec_edgar import resolve_cik as resolve_cik_cached, sec_headers  # noqa: E402

SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
COMPANYFACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"


def latest_10k_accession(submissions: Dict[str, Any]) -> Optional[Dict[str, str]]:
    recent = submissions.get("filings", {}).get("recent") or {}
    forms = recent.get("form") or []
    accessions = recent.get("accessionNumber") or []
    filing_dates = recent.get("filingDate") or []
    for i, form in enumerate(forms):
        if form in ("10-K", "10-K/A"):
            return {
                "form": form,
                "accessionNumber": accessions[i] if i < len(accessions) else "",
                "filingDate": filing_dates[i] if i < len(filing_dates) else "",
            }
    return None


_SEGMENT_TAG_HINTS = re.compile(
    r"(segment|operating.?segment|revenue.*segment|entitywide)", re.I
)


def find_segment_like_facts(companyfacts: Dict[str, Any], limit: int = 12) -> List[Dict[str, Any]]:
    """XBRL companyfacts is entity-wide US-GAAP; segment tables often use custom/ext tags."""
    out: List[Dict[str, Any]] = []
    facts = companyfacts.get("facts") or {}
    for taxonomy, tags in facts.items():
        if not isinstance(tags, dict):
            continue
        for tag, meta in tags.items():
            if not _SEGMENT_TAG_HINTS.search(tag):
                continue
            units = (meta or {}).get("units") or {}
            usd = units.get("USD") or units.get("usd") or []
            latest = usd[-1] if usd else None
            out.append(
                {
                    "taxonomy": taxonomy,
                    "tag": tag,
                    "label": (meta or {}).get("label"),
                    "latest_usd": latest,
                }
            )
            if len(out) >= limit:
                return out
    return out


def revenue_facts_sample(companyfacts: Dict[str, Any]) -> List[Dict[str, Any]]:
    usgaap = (companyfacts.get("facts") or {}).get("us-gaap") or {}
    keys = [
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "SalesRevenueNet",
    ]
    rows: List[Dict[str, Any]] = []
    for key in keys:
        if key not in usgaap:
            continue
        units = usgaap[key].get("units") or {}
        usd = units.get("USD") or []
        if usd:
            rows.append({"tag": key, "latest": usd[-1]})
    return rows


def run_ticker(ticker: str, session: requests.Session) -> Dict[str, Any]:
    resolved = resolve_cik_cached(ticker)
    if not resolved:
        raise ValueError(f"ticker not in SEC company_tickers.json: {ticker}")
    cik, title = resolved
    print(f"\n=== {ticker} — {title} (CIK {cik}) ===")

    sub_url = SUBMISSIONS_URL.format(cik=cik)
    sub = session.get(sub_url, headers=sec_headers(), timeout=30)
    sub.raise_for_status()
    submissions = sub.json()
    latest_10k = latest_10k_accession(submissions)
    print(f"Submissions: {sub_url}")
    print(f"Latest 10-K: {latest_10k}")

    facts_url = COMPANYFACTS_URL.format(cik=cik)
    cf = session.get(facts_url, headers=sec_headers(), timeout=60)
    cf.raise_for_status()
    companyfacts = cf.json()
    print(f"Companyfacts: {facts_url}")

    revenue = revenue_facts_sample(companyfacts)
    print("Entity-wide revenue facts (latest USD point each):")
    for row in revenue:
        latest = row["latest"]
        print(
            f"  - {row['tag']}: val={latest.get('val')} "
            f"fy={latest.get('fy')} fp={latest.get('fp')} filed={latest.get('filed')}"
        )

    segmentish = find_segment_like_facts(companyfacts)
    print(f"Segment-ish tags in companyfacts (showing {len(segmentish)}):")
    for row in segmentish[:8]:
        lat = row.get("latest_usd") or {}
        print(f"  - {row['taxonomy']}/{row['tag']}: val={lat.get('val')} fp={lat.get('fp')}")

    if not segmentish:
        print(
            "  (none matched heuristics — segment revenue is often in filing HTML/note "
            "tables, not consolidated companyfacts tags)"
        )

    return {
        "ticker": ticker,
        "cik": cik,
        "title": title,
        "latest_10k": latest_10k,
        "revenue_facts": revenue,
        "segment_like_count": len(segmentish),
    }


def main() -> int:
    ua = (os.getenv("STOCKWELLNESS_SEC_USER_AGENT") or "").strip()
    if "@" not in ua:
        print(
            "Warning: SEC expects User-Agent with a contact email. "
            "Set STOCKWELLNESS_SEC_USER_AGENT in .env or the environment.",
            file=sys.stderr,
        )
    else:
        print(f"SEC User-Agent loaded (contact present): {ua[:72]}…")

    tickers = [a.upper() for a in sys.argv[1:]] or ["GOOGL", "MSFT", "AAPL"]
    session = requests.Session()
    results: List[Dict[str, Any]] = []
    for t in tickers:
        try:
            results.append(run_ticker(t, session))
        except Exception as exc:
            print(f"\n=== {t} FAILED: {exc} ===", file=sys.stderr)
            return 1
    out_path = ROOT / "cache" / "edgar_test_run.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps({"tickers": results}, indent=2) + "\n", encoding="utf-8")
    print(f"\nWrote summary: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())