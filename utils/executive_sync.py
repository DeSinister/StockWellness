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


def _mentions_rating(text: str, rec: str) -> bool:
    blob = str(text or "").upper()
    r = rec.upper()
    if re.search(rf"\b{r}\b", blob):
        return True
    return f"OUR {r}" in blob


def _first_sentence(text: str, *, limit: int = 260) -> str:
    blob = str(text or "").strip()
    if not blob:
        return ""
    parts = re.split(r"(?<=[.!?])\s+", blob)
    sentence = parts[0] if parts else blob
    if len(sentence) > limit:
        sentence = sentence[: limit - 1].rsplit(" ", 1)[0] + "…"
    return sentence


def _too_numeric(text: str) -> bool:
    blob = str(text or "")
    if not blob.strip():
        return True
    digits = sum(1 for c in blob if c.isdigit())
    return digits / len(blob) > 0.12


def _thesis_bridge(rec: str, claims: List[dict]) -> str:
    roles = {str(c.get("role") or "").lower() for c in claims}
    if "driver" not in roles and "risk" not in roles:
        return ""
    if rec == "BUY":
        return (
            "The cited drivers in section I outweigh the listed risks on the evidence in this brief."
        )
    if rec == "SELL":
        return (
            "The cited risks in section I outweigh the listed drivers on the evidence in this brief."
        )
    return (
        "Section I lists both supporting drivers and offsets; taken with valuation, tape, and macro "
        "below, that mix supports a neutral stance rather than a strong add or exit."
    )


def _compose_report_rationale(
    analysis: Dict[str, Any],
    *,
    rec: str,
    symbol: str,
) -> str:
    sym = (symbol or "").strip().upper()
    sym_bit = f"{sym} " if sym else ""
    claims = analysis.get("claims") or []
    parts = [
        f"Our {rec} on {sym_bit}follows from the full brief, not a single metric.",
        _thesis_bridge(rec, claims),
        _first_sentence(analysis.get("macro_view")),
        _first_sentence(analysis.get("price_action_view")),
        _first_sentence(analysis.get("valuation_view")),
    ]
    lit = str(analysis.get("literature_note") or "").strip()
    if analysis.get("literature_matched") and lit:
        parts.append(_first_sentence(lit))
    body = " ".join(p for p in parts if p and str(p).strip())
    return body.strip()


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
    evidence_pack: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """
    Tie BUY/HOLD/SELL to the published brief (macro, tape, valuation, thesis balance).
    """
    out = dict(analysis)
    if out.get("verdict_withheld"):
        out.pop("recommendation_rationale", None)
        return out
    rec = (out.get("recommendation") or "").upper().strip()
    if rec not in _VALID_REC:
        return out

    from_model = str(out.get("recommendation_rationale") or "").strip()
    reject_model = False
    if evidence_pack:
        from .data_consistency import (
            false_missing_in_text,
            scrub_false_missing_data_narrative,
        )

        from_model = scrub_false_missing_data_narrative(from_model, evidence_pack)
        reject_model = false_missing_in_text(from_model, evidence_pack)
    if (
        from_model
        and _mentions_rating(from_model, rec)
        and not _too_numeric(from_model)
        and not reject_model
    ):
        rationale = from_model
    else:
        rationale = _compose_report_rationale(out, rec=rec, symbol=symbol)
    out["recommendation_rationale"] = rationale

    claims = out.get("claims") or []
    dedupe_against = [rationale] + [
        str(c.get("text") or "").strip() for c in claims if c.get("text")
    ]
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