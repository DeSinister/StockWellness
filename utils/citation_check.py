"""Verify model claims reference retrieved evidence IDs and plausible values."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple

_NUM_RE = re.compile(
    r"(?<!\w)(-?\d{1,3}(?:,\d{3})*(?:\.\d+)?|-?\d+\.\d+)(%?)(?!\w)"
)


def _valid_ids(evidence_pack: Dict[str, Any]) -> Set[str]:
    ids: Set[str] = set()
    for item in evidence_pack.get("catalog", []) or []:
        eid = item.get("id")
        if eid:
            ids.add(str(eid))
    for key, val in (evidence_pack.get("news_index") or {}).items():
        ids.add(str(key))
        if isinstance(val, dict) and val.get("id"):
            ids.add(str(val["id"]))
    for hit in evidence_pack.get("issuer_web_hits") or []:
        eid = hit.get("evidence_id")
        if eid:
            ids.add(str(eid))
    for src in evidence_pack.get("book_sources") or []:
        eid = src.get("evidence_id")
        if eid:
            ids.add(str(eid))
    return ids


def _catalog_values(evidence_pack: Dict[str, Any]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for row in evidence_pack.get("catalog", []) or []:
        eid = row.get("id")
        if not eid:
            continue
        val = row.get("value")
        if val is not None:
            out[str(eid)] = str(val)
    for eid, meta in (evidence_pack.get("news_index") or {}).items():
        if isinstance(meta, dict):
            blob = " ".join(
                str(meta.get(k) or "") for k in ("title", "description", "source")
            )
            out[str(eid)] = blob
    return out


def _numbers_in_text(text: str) -> List[float]:
    found: List[float] = []
    for m in _NUM_RE.finditer(text or ""):
        raw = m.group(1).replace(",", "")
        try:
            found.append(float(raw))
        except ValueError:
            continue
    return found


def _number_in_value(num: float, blob: str, *, pct: bool = False) -> bool:
    if not blob:
        return False
    targets = _numbers_in_text(blob)
    if not targets and re.search(r"\d", blob):
        try:
            targets = [float(re.sub(r"[^\d.\-]", "", blob.split()[0]))]
        except ValueError:
            targets = []
    tol = max(0.15, abs(num) * 0.02)
    for t in targets:
        if abs(t - num) <= tol:
            return True
        if pct and abs(t - num) <= 0.5:
            return True
    return False


def _claim_value_ok(text: str, evidence_ids: List[str], values: Dict[str, str]) -> bool:
    nums = _numbers_in_text(text)
    if not nums:
        return True
    blobs = [values.get(i, "") for i in evidence_ids]
    for n in nums:
        pos = text.find(str(n).rstrip('0').rstrip('.'))
        is_pct = "%" in text[max(0, pos) : max(0, pos) + 12]
        if not any(_number_in_value(n, b, pct=is_pct or "%" in b) for b in blobs):
            return False
    return True


def enforce_citations(
    analysis: Dict[str, Any],
    evidence_pack: Dict[str, Any],
    *,
    research_memo: Dict[str, Any] | None = None,
) -> Tuple[Dict[str, Any], float]:
    del research_memo  # reserved for memo-id cross-check later
    valid = _valid_ids(evidence_pack)
    values = _catalog_values(evidence_pack)
    claims: List[Dict[str, Any]] = analysis.get("claims") or []
    if not claims:
        claims = _claims_from_legacy(analysis)
    total = len(claims)
    kept = 0
    value_ok = 0
    filtered: List[Dict[str, Any]] = []
    for claim in claims:
        ids = [str(x) for x in (claim.get("evidence_ids") or [])]
        if not ids:
            continue
        good = [i for i in ids if i in valid]
        if not good:
            continue
        text = str(claim.get("text") or "")
        if not _claim_value_ok(text, good, values):
            continue
        value_ok += 1
        kept += 1
        c = dict(claim)
        c["evidence_ids"] = good
        filtered.append(c)

    analysis = dict(analysis)
    analysis["claims"] = filtered
    id_coverage = (kept / total) if total else 0.0
    value_coverage = (value_ok / kept) if kept else (1.0 if not total else 0.0)
    coverage = round(min(id_coverage, value_coverage), 3)

    books = evidence_pack.get("book_sources") or []
    book_queries = (evidence_pack.get("book_queries_attempted") or 0) > 0
    if not books:
        note = analysis.get("literature_note") or ""
        if not note or ("book" in note.lower() and "no " not in note.lower()):
            analysis["literature_note"] = (
                "No relevant investing-book excerpts matched this run; "
                "the call rests on live data and headlines only."
            )

    if filtered:
        drivers = [c["text"] for c in filtered if c.get("role") == "driver"]
        risks = [c["text"] for c in filtered if c.get("role") == "risk"]
        if drivers:
            analysis["key_factors"] = drivers[:6]
        if risks:
            analysis["risks"] = risks[:6]

    analysis["citation_value_coverage"] = value_coverage
    analysis["literature_matched"] = bool(books)
    analysis["book_rag_attempted"] = book_queries

    return analysis, coverage


def _claims_from_legacy(analysis: Dict[str, Any]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for text in analysis.get("key_factors") or []:
        out.append({"text": text, "role": "driver", "evidence_ids": []})
    for text in analysis.get("risks") or []:
        out.append({"text": text, "role": "risk", "evidence_ids": []})
    return out