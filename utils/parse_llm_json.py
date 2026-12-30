"""Parse JSON from Claude replies; tolerate common formatting mistakes."""

from __future__ import annotations

import json
import logging
import re
from json import JSONDecodeError
from typing import Any, Dict

logger = logging.getLogger(__name__)

_TRAILING_COMMA_RE = re.compile(r",(\s*[}\]])")


def _extract_json_string(text: str) -> str:
    raw = (text or "").strip()
    if not raw:
        raise ValueError("Empty model response")
    fence = re.search(
        r"```(?:json)?\s*(\{.*\})\s*```", raw, re.DOTALL | re.IGNORECASE
    )
    if fence:
        raw = fence.group(1).strip()
    start = raw.find("{")
    end = raw.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("No JSON object in model response")
    return raw[start : end + 1]


def _repair_json(candidate: str) -> str:
    out = candidate.strip()
    out = out.replace("\u201c", '"').replace("\u201d", '"').replace("\u2019", "'")
    out = _TRAILING_COMMA_RE.sub(r"\1", out)
    return out


def _try_load(candidate: str) -> Dict[str, Any]:
    data = json.loads(candidate)
    if not isinstance(data, dict):
        raise ValueError("Model JSON root must be an object")
    return data


def _repair_with_json_repair(candidate: str) -> str | None:
    try:
        from json_repair import repair_json
    except ImportError:
        return None
    try:
        fixed = repair_json(candidate)
    except Exception:
        return None
    if isinstance(fixed, dict):
        return json.dumps(fixed)
    if isinstance(fixed, str) and fixed.strip():
        return fixed
    return None


def parse_llm_json(text: str, *, context: str = "llm") -> Dict[str, Any]:
    candidate = _extract_json_string(text)
    try:
        return _try_load(candidate)
    except JSONDecodeError as first:
        repaired = _repair_json(candidate)
        try:
            return _try_load(repaired)
        except JSONDecodeError:
            jr = _repair_with_json_repair(repaired)
            if jr:
                try:
                    return _try_load(jr)
                except JSONDecodeError:
                    pass
            preview = repaired[:800].replace("\n", "\\n")
            logger.warning(
                "%s JSON parse failed (%s); len=%s preview=%r",
                context,
                first,
                len(repaired),
                preview,
                exc_info=True,
            )
            raise ValueError(f"Invalid JSON in model response: {first}") from first