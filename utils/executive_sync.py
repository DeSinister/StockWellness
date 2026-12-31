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