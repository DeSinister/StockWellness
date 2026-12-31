"""Shared Anthropic model ID and Messages API helpers (Sonnet 5.6+)."""
from __future__ import annotations

import os


class AnalysisUnavailableError(Exception):
    """Raised when synthesis cannot run; callers should return an API error, not a fake HOLD."""


CLAUDE_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-6")


def claude_messages_create(
    client,
    *,
    max_tokens: int,
    messages,
    system: str | None = None,
    effort: str = "medium",
    use_thinking: bool = True,
):
    kwargs = {
        "model": CLAUDE_MODEL,
        "max_tokens": max_tokens,
        "messages": messages,
        "output_config": {"effort": effort},
    }
    if use_thinking:
        kwargs["thinking"] = {"type": "adaptive"}
    if system:
        kwargs["system"] = system
    return client.messages.create(**kwargs)


def extract_message_text(message) -> str:
    parts: list[str] = []
    for block in message.content:
        block_type = getattr(block, "type", None)
        if block_type == "thinking":
            continue
        if block_type == "text" and getattr(block, "text", None):
            parts.append(block.text)
        elif block_type is None and getattr(block, "text", None):
            parts.append(block.text)
    return "".join(parts)