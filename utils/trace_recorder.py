"""Collect ordered pipeline steps for instrumented eval runs."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, TypeVar

T = TypeVar("T")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class TraceRecorder:
    def __init__(self, ticker: str):
        self.ticker = ticker
        self.steps: List[Dict[str, Any]] = []

    def record(
        self,
        step_id: str,
        *,
        kind: str,
        input_data: Any = None,
        output_data: Any = None,
        duration_ms: Optional[int] = None,
        error: Optional[str] = None,
        meta: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.steps.append(
            {
                "id": step_id,
                "kind": kind,
                "at": _utc_now(),
                "duration_ms": duration_ms,
                "input": input_data,
                "output": output_data,
                "error": error,
                "meta": meta or {},
            }
        )

    def run(
        self,
        step_id: str,
        kind: str,
        fn: Callable[[], T],
        *,
        input_data: Any = None,
        output_serializer: Optional[Callable[[T], Any]] = None,
    ) -> T:
        started = time.perf_counter()
        try:
            result = fn()
            out = output_serializer(result) if output_serializer else result
            ms = int((time.perf_counter() - started) * 1000)
            self.record(
                step_id,
                kind=kind,
                input_data=input_data,
                output_data=out,
                duration_ms=ms,
            )
            return result
        except Exception as exc:
            ms = int((time.perf_counter() - started) * 1000)
            self.record(
                step_id,
                kind=kind,
                input_data=input_data,
                duration_ms=ms,
                error=f"{type(exc).__name__}: {exc}",
            )
            raise

    def to_dict(self) -> Dict[str, Any]:
        return {"ticker": self.ticker, "steps": self.steps}