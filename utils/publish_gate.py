"""Certify briefs before UI: groundedness is not the same as publishable."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from .brief_quality import audit_user_facing_analysis


def apply_publish_gate(
    analysis: Dict[str, Any],
    *,
    citation_coverage: Optional[float] = None,
    claims_before: int = 0,
) -> Tuple[Dict[str, Any], str]:
    """
    Set brief_status: ok | degraded | blocked and optional recommendation cap.

    Returns (analysis, brief_status).
    """
    out = dict(analysis)
    reasons: List[str] = []
    claims = out.get("claims") or []
    warnings = list(out.get("brief_quality_warnings") or [])

    # Server-owned fields must stay investor-clean
    for msg in audit_user_facing_analysis(out):
        warnings.append(msg)

    status = "ok"

    if claims_before > 0 and not claims:
        status = "blocked"
        reasons.append("citation_gate_removed_all_claims")
    elif not claims:
        status = "blocked"
        reasons.append("no_cited_claims")

    if citation_coverage is not None and citation_coverage < 0.35:
        reasons.append(f"low_citation_coverage:{citation_coverage}")
        if status == "ok":
            status = "degraded"

    headline_gap = [
        w
        for w in warnings
        if w.startswith("macro_headlines_present:")
        or w.startswith("company_headlines_present:")
    ]
    dropped = [w for w in warnings if w.startswith("citation_gate_dropped:")]
    leak = [w for w in warnings if "internal tokens" in w]

    if leak:
        status = "blocked"
        reasons.extend(leak)

    if dropped:
        reasons.extend(dropped)
        if status == "ok":
            status = "degraded"

    if headline_gap:
        reasons.extend(headline_gap)
        if status == "ok":
            status = "degraded"

    for w in warnings:
        if w not in reasons:
            reasons.append(w)

    out["brief_quality_warnings"] = warnings
    out["brief_status"] = status
    out["publish_gate_reasons"] = reasons[:12]

    if status == "blocked":
        out["recommendation"] = "HOLD"
        note = (
            "This brief did not pass publish checks (missing or removed cited claims). "
            "Treat as HOLD for review only, not a grounded call."
        )
        summary = out.get("executive_summary")
        if isinstance(summary, list):
            out["executive_summary"] = [note] + [s for s in summary if s][:2]
        else:
            out["executive_summary"] = [note]

    elif status == "degraded":
        out["publish_gate_banner"] = (
            "Brief completeness warning: some headline themes or claims may be missing from the "
            "cited thesis. Read sections II and IV alongside the rating."
        )

    return out, status