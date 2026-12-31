"""Per-run API usage counters for grounded brief pipeline."""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional


class CostTrace:
    def __init__(self) -> None:
        self.started = time.perf_counter()
        self.cache_hit = False
        self.claude_calls = 0
        self.claude_stages: Dict[str, Dict[str, int]] = {}
        self.tavily_calls = 0
        self.issuer_search_triggered = False
        self.issuer_search_kept = 0
        self.lambda_calls = 0
        self.rag_candidates = 0
        self.rag_kept = 0
        self.rag_matched = 0
        self.book_rag_attempted = False
        self.book_rag_matched = False
        self.evidence_present = 0
        self.evidence_expected = 0
        self.citation_coverage: Optional[float] = None
        self.brief_quality_warnings: List[str] = []
        self.brief_status: str = "ok"
        self.prompt_tokens_est = 0

    def record_claude(self, stage: str, message: Any, *, max_tokens: int = 0) -> None:
        self.claude_calls += 1
        inp = out = 0
        usage = getattr(message, "usage", None)
        if usage:
            inp = int(getattr(usage, "input_tokens", 0) or 0)
            out = int(getattr(usage, "output_tokens", 0) or 0)
        self.claude_stages[stage] = {
            "input_tokens": inp,
            "output_tokens": out,
            "max_tokens": max_tokens,
        }

    def to_dict(self) -> Dict[str, Any]:
        latency_ms = int((time.perf_counter() - self.started) * 1000)
        input_total = sum(s.get("input_tokens", 0) for s in self.claude_stages.values())
        output_total = sum(s.get("output_tokens", 0) for s in self.claude_stages.values())
        return {
            "cache_hit": self.cache_hit,
            "claude_calls": self.claude_calls,
            "claude_stages": self.claude_stages,
            "input_tokens": input_total,
            "output_tokens": output_total,
            "tavily_calls": self.tavily_calls,
            "issuer_search_triggered": self.issuer_search_triggered,
            "issuer_search_kept": self.issuer_search_kept,
            "lambda_calls": self.lambda_calls,
            "rag_candidates": self.rag_candidates,
            "rag_kept": self.rag_kept,
            "rag_matched": self.rag_matched,
            "book_rag_attempted": self.book_rag_attempted,
            "book_rag_matched": self.book_rag_matched,
            "evidence_present": self.evidence_present,
            "evidence_expected": self.evidence_expected,
            "citation_coverage": self.citation_coverage,
            "brief_quality_warnings": self.brief_quality_warnings,
            "brief_status": self.brief_status,
            "prompt_tokens_est": self.prompt_tokens_est,
            "latency_ms": latency_ms,
        }


def estimate_prompt_tokens(text: str) -> int:
    return max(1, len(text or "") // 4)


def record_aggregate_cost(trace: Dict[str, Any]) -> None:
    """Persist rolling counters for /stats (portfolio telemetry)."""
    from .request_stats import merge_cost_aggregate

    merge_cost_aggregate(trace or {})