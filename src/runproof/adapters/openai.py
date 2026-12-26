"""Copy usage counters from a non-streaming OpenAI response. Nothing else is read.

Verified against ``openai`` 3.76.1 response types:

* Responses API: ``response.usage`` with ``input_tokens`` and ``output_tokens``
* Chat Completions: ``response.usage`` with ``prompt_tokens`` and ``completion_tokens``

In both, the input counter is the total and includes cached tokens, which matches RunProof's definition.
This module works on attributes, so importing it does not require the ``openai`` package.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..capture.recorder import ModelHandle


@dataclass(frozen=True, slots=True)
class ExtractedUsage:
    """Counters found in a response. ``missing`` names those the response did not report."""

    input_tokens: int | None
    output_tokens: int | None
    cached_input_tokens: int | None
    cache_write_tokens: int | None
    missing: tuple[str, ...]


def _count(source: Any, *names: str) -> int | None:
    for name in names:
        value = getattr(source, name, None)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            return value
    return None


def extract_usage(response: Any) -> ExtractedUsage:
    """Read token counters from a completed response. Absent counters stay None and are never estimated."""
    if hasattr(response, "__aiter__") or (hasattr(response, "__iter__") and not hasattr(response, "usage")):
        raise TypeError(
            "streaming responses are not supported: consume the stream, then pass the final response object "
            "(for Chat Completions, request stream_options={'include_usage': True})"
        )
    usage = getattr(response, "usage", None)
    details = getattr(usage, "input_tokens_details", None) or getattr(usage, "prompt_tokens_details", None)
    found = {
        "input_tokens": _count(usage, "input_tokens", "prompt_tokens"),
        "output_tokens": _count(usage, "output_tokens", "completion_tokens"),
        "cached_input_tokens": _count(details, "cached_tokens"),
        "cache_write_tokens": _count(details, "cache_write_tokens"),
    }
    return ExtractedUsage(**found, missing=tuple(name for name, value in found.items() if value is None))


def record_usage(call: ModelHandle, response: Any) -> ExtractedUsage:
    """Record a response's counters on an active model span. Call this explicitly; nothing is patched."""
    usage = extract_usage(response)
    call.usage(
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cached_input_tokens=usage.cached_input_tokens,
        cache_write_tokens=usage.cache_write_tokens,
        source="provider",
    )
    return usage
