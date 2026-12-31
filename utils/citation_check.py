"""Verify model claims reference retrieved evidence IDs and plausible values."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple

_NUM_RE = re.compile(
    r"(?<!\w)(-?\d{1,3}(?:,\d{3})*(?:\.\d+)?|-?\d+\.\d+)(%?)(?!\w)"
)
_BILLION_RE = re.compile(
    r"(?<!\w)(-?\d{1,3}(?:,\d{3})*(?:\.\d+)?|-?\d+\.\d+)\s*(?:billion|b\.?|\$b)\b",
    re.I,
)
_MILLION_RE = re.compile(
    r"(?<!\w)(-?\d{1,3}(?:,\d{3})*(?:\.\d+)?|-?\d+\.\d+)\s*(?:million|m\.?|\$m)\b",
    re.I,
)
_PE_LANES = (
    (re.compile(r"\btrailing\s+p/?e\b", re.I), ("yahoo.trailing_pe", "yahoo.trailing_pe_sanity")),
    (re.compile(r"\bforward\s+p/?e\b", re.I), ("yahoo.forward_pe", "yahoo.forward_pe_context")),
    (
        re.compile(r"\bp/?e\b(?!\s+ratio)", re.I),
        ("yahoo.trailing_pe", "yahoo.forward_pe", "yahoo.pe_current_year", "yahoo.trailing_pe_sanity"),
    ),
    (re.compile(r"\bpeg\b", re.I), ("yahoo.peg", "yahoo.peg_context")),
)
_PE_RELATED_IDS = frozenset(
    {
        "yahoo.trailing_pe",
        "yahoo.forward_pe",
        "yahoo.peg",
        "yahoo.pe_current_year",
        "yahoo.peg_context",
        "yahoo.forward_pe_context",
        "yahoo.trailing_pe_sanity",
    }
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


def _scaled_numbers_in_text(text: str) -> List[float]:
    scaled: List[float] = []
    for m in _BILLION_RE.finditer(text or ""):
        try:
            scaled.append(float(m.group(1).replace(",", "")) * 1e9)
        except ValueError:
            continue
    for m in _MILLION_RE.finditer(text or ""):
        try:
            scaled.append(float(m.group(1).replace(",", "")) * 1e6)
        except ValueError:
            continue
    return scaled


def _pe_lane_ok(text: str, evidence_ids: List[str]) -> bool:
    ids = set(evidence_ids)
    for rx, required_any in _PE_LANES:
        if rx.search(text):
            if not any(r in ids for r in required_any):
                return False
    return True


def _multiples_suppressed(evidence_pack: Dict[str, Any]) -> bool:
    try:
        from .earnings_distortion import should_suppress_valuation_multiples

        return should_suppress_valuation_multiples(evidence_pack)
    except Exception:
        return False


def _macro_ids_valid(evidence_pack: Dict[str, Any]) -> Set[str]:
    if not evidence_pack.get("macro_headlines_citable"):
        return set()
    return {str(x) for x in (evidence_pack.get("macro_headline_ids") or [])}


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
    nums = list(_numbers_in_text(text)) + _scaled_numbers_in_text(text)
    if not nums:
        return True
    blobs = [values.get(i, "") for i in evidence_ids]
    for n in nums:
        pos = text.find(str(n).rstrip("0").rstrip("."))
        if pos < 0:
            pos = 0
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
    macro_valid = _macro_ids_valid(evidence_pack)
    if macro_valid:
        valid |= macro_valid
    else:
        valid = {i for i in valid if not str(i).startswith("news.macro.")}
    suppress_multiples = _multiples_suppressed(evidence_pack)
    values = _catalog_values(evidence_pack)
    claims: List[Dict[str, Any]] = analysis.get("claims") or []
    if not claims:
        claims = _claims_from_legacy(analysis)
    total = len(claims)
    kept = 0
    value_ok = 0
    filtered: List[Dict[str, Any]] = []
    drop_log: List[Dict[str, str]] = []

    def _drop(claim: Dict[str, Any], reason: str) -> None:
        drop_log.append(
            {
                "role": str(claim.get("role") or ""),
                "text": str(claim.get("text") or "")[:200],
                "reason": reason,
            }
        )

    for claim in claims:
        ids = [str(x) for x in (claim.get("evidence_ids") or [])]
        if not ids:
            _drop(claim, "no_evidence_ids")
            continue
        good = [i for i in ids if i in valid]
        if not good:
            _drop(claim, "invalid_evidence_ids")
            continue
        text = str(claim.get("text") or "")
        if suppress_multiples:
            if set(good) & _PE_RELATED_IDS:
                _drop(claim, "multiples_suppressed_pe_ids")
                continue
            if re.search(r"\b(p/?e|peg)\b", text, re.I):
                _drop(claim, "multiples_suppressed_pe_prose")
                continue
        if any(str(i).startswith("news.macro.") for i in good) and macro_valid:
            if not all(str(i) in macro_valid for i in good if str(i).startswith("news.macro.")):
                _drop(claim, "macro_id_not_in_tape")
                continue
        if not _pe_lane_ok(text, good):
            _drop(claim, "pe_lane_citation_mismatch")
            continue
        if not _claim_value_ok(text, good, values):
            _drop(claim, "numeric_mismatch_vs_catalog")
            continue
        value_ok += 1
        kept += 1
        c = dict(claim)
        c["evidence_ids"] = good
        from .claim_sanitize import strip_embedded_evidence_ids

        c["text"] = strip_embedded_evidence_ids(str(c.get("text") or ""))
        filtered.append(c)

    analysis = dict(analysis)
    analysis["claims"] = filtered
    if drop_log:
        analysis["citation_drop_log"] = drop_log
    id_coverage = (kept / total) if total else 0.0
    value_coverage = (value_ok / kept) if kept else (1.0 if not total else 0.0)
    coverage = round(min(id_coverage, value_coverage), 3)

    books = evidence_pack.get("book_sources") or []
    book_queries = (evidence_pack.get("book_queries_attempted") or 0) > 0
    if not books:
        analysis["literature_note"] = ""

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