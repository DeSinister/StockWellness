"""Keep executive-summary bullets aligned with cited risk claims."""

from __future__ import annotations

import re
from typing import Any, Dict, List

_TOPIC_RULES = (
    {
        "exec_pat": re.compile(
            r"investment gain|non-?operating gain|openai|equity[- ]method",
            re.I,
        ),
        "risk_pat": re.compile(
            r"investment gain|non-?operating|openai|equity[- ]method|distort",
            re.I,
        ),
        "evidence": frozenset(
            {"yahoo.q.investment_gains_ttm", "yahoo.q.investment_gains"}
        ),
    },
    {
        "exec_pat": re.compile(
            r"cash conversion|free cash flow|fcf\b|cash generation",
            re.I,
        ),
        "risk_pat": re.compile(
            r"free cash flow|fcf|cash conversion|cash generation|capex",
            re.I,
        ),
        "evidence": frozenset({"yahoo.q.fcf", "yahoo.q.fcf_ttm", "yahoo.q.capex"}),
    },
)


def harmonize_executive_summary(analysis: Dict[str, Any]) -> Dict[str, Any]:
    """
    Drop summary bullets that raise a risk theme without a matching risk claim
    (same theme + required quarterly evidence ids).
    """
    out = dict(analysis)
    risk_claims = [
        c for c in (out.get("claims") or []) if str(c.get("role") or "").lower() == "risk"
    ]
    kept: List[str] = []
    dropped = 0
    for bullet in out.get("executive_summary") or []:
        text = str(bullet or "").strip()
        if not text:
            continue
        remove = False
        for rule in _TOPIC_RULES:
            if not rule["exec_pat"].search(text):
                continue
            matched = False
            for rc in risk_claims:
                rtext = str(rc.get("text") or "")
                if not rule["risk_pat"].search(rtext):
                    continue
                ids = {str(x) for x in (rc.get("evidence_ids") or [])}
                if ids & rule["evidence"]:
                    matched = True
                    break
            if not matched:
                remove = True
                break
        if remove:
            dropped += 1
        else:
            kept.append(text)
    out["executive_summary"] = kept
    if dropped:
        warnings = list(out.get("brief_quality_warnings") or [])
        warnings.append(f"degraded:exec_summary_dropped_{dropped}_ungrounded_risk_bullets")
        out["brief_quality_warnings"] = warnings
    return out


_VALID_REC = frozenset({"BUY", "HOLD", "SELL"})


def _first_claim_text(claims: List[dict], role: str) -> str:
    want = role.lower()
    for row in claims:
        if str(row.get("role") or "").lower() != want:
            continue
        text = str(row.get("text") or "").strip()
        if text:
            return text
    return ""


def _collapse_ws(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip().lower())


def _near_duplicate(a: str, b: str) -> bool:
    na, nb = _collapse_ws(a), _collapse_ws(b)
    if not na or not nb:
        return False
    if na == nb or na in nb or nb in na:
        return True
    shorter, longer = (na, nb) if len(na) <= len(nb) else (nb, na)
    if len(shorter) >= 72 and longer.startswith(shorter[:72]):
        return True
    return False


def attach_recommendation_tie_back(
    analysis: Dict[str, Any],
    *,
    symbol: str = "",
) -> Dict[str, Any]:
    """
    Link BUY/HOLD/SELL to cited driver/risk claims in prose users can search and skim.
    """
    out = dict(analysis)
    if out.get("verdict_withheld"):
        out.pop("recommendation_rationale", None)
        return out
    rec = (out.get("recommendation") or "").upper().strip()
    if rec not in _VALID_REC:
        return out

    claims = out.get("claims") or []
    driver = _first_claim_text(claims, "driver")
    risk = _first_claim_text(claims, "risk")
    sym = (symbol or "").strip().upper()
    name = f"{sym} " if sym else ""

    rationale = f"Our {rec} rating on {name}rests on cited fundamentals and headlines."
    if driver:
        rationale += f" Supporting case: {driver}"
    if risk:
        rationale += f" Main offset: {risk}"
    rationale = rationale.strip()
    out["recommendation_rationale"] = rationale

    dedupe_against = [rationale, driver, risk]
    summary: List[str] = []
    for line in out.get("executive_summary") or []:
        text = str(line or "").strip()
        if not text:
            continue
        if any(_near_duplicate(text, other) for other in dedupe_against if other):
            continue
        summary.append(text)
    out["executive_summary"] = summary[:3]
    return out