"""Offline importer for a documented subset of OTLP/JSON trace exports.

Only identifiers, hierarchy, timestamps, status and the allowlisted attributes below are read. Message
bodies, events, links and every other attribute are ignored and counted by category, not by content.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from ..config import validate_project
from ..domain.records import (
    ModelInfo,
    RunRecord,
    SpanKind,
    SpanRecord,
    Status,
    ToolInfo,
    clean_count,
    clean_label,
)
from ..errors import DataError

MAX_SPANS = 200_000
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_INPUT = ("gen_ai.usage.input_tokens", "gen_ai.usage.prompt_tokens")
_OUTPUT = ("gen_ai.usage.output_tokens", "gen_ai.usage.completion_tokens")
_MODEL = ("gen_ai.response.model", "gen_ai.request.model")
_PROVIDER = ("gen_ai.provider.name", "gen_ai.system")
_CACHED = ("gen_ai.usage.cache_read.input_tokens",)
_CACHE_WRITE = ("gen_ai.usage.cache_creation.input_tokens",)
SUPPORTED_ATTRIBUTES = frozenset(
    (*_INPUT, *_OUTPUT, *_MODEL, *_PROVIDER, *_CACHED, *_CACHE_WRITE, "gen_ai.operation.name", "gen_ai.tool.name")
)


@dataclass(frozen=True, slots=True)
class ImportResult:
    """Imported runs, and counts of everything that was skipped or could not be mapped."""

    runs: tuple[RunRecord, ...]
    notes: tuple[tuple[str, int], ...]


def _attributes(raw: Any, notes: Counter[str]) -> dict[str, Any]:
    found: dict[str, Any] = {}
    for item in raw or []:
        key, value = item.get("key"), item.get("value")
        if key not in SUPPORTED_ATTRIBUTES or not isinstance(value, dict):
            notes["ignored_attributes"] += 1
        elif "stringValue" in value:
            found[key] = value["stringValue"]
        elif "intValue" in value:
            found[key] = int(value["intValue"])  # OTLP/JSON encodes 64-bit integers as strings
    return found


def _first(attributes: dict[str, Any], names: tuple[str, ...], kind: type) -> Any:
    return next((attributes[n] for n in names if isinstance(attributes.get(n), kind)), None)


def _status(raw: Any) -> tuple[Status, str | None]:
    code = (raw or {}).get("code", 0)
    return ("error", "ReportedError") if code in (2, "STATUS_CODE_ERROR") else ("ok", None)


def _details(name: str, attributes: dict[str, Any]) -> tuple[str, SpanKind, ToolInfo | None, ModelInfo | None]:
    operation = attributes.get("gen_ai.operation.name")
    if operation == "execute_tool" or "gen_ai.tool.name" in attributes:
        # The read-only property is not part of the convention, so it stays undeclared.
        return clean_label(attributes.get("gen_ai.tool.name", name), "tool"), "tool", ToolInfo(), None
    model = _first(attributes, _MODEL, str)
    if model is None:
        return name, "function", None, None
    counts = [_first(attributes, names, int) for names in (_INPUT, _OUTPUT, _CACHED, _CACHE_WRITE)]
    tokens = [None if c is None else clean_count(c, "token count") for c in counts]
    provider = _first(attributes, _PROVIDER, str)
    info = ModelInfo(
        clean_label(model, "model"),
        None if provider is None else clean_label(provider, "provider"),
        input_tokens=tokens[0],
        output_tokens=tokens[1],
        cached_input_tokens=tokens[2],
        cache_write_tokens=tokens[3],
        usage_source="imported" if any(t is not None for t in tokens) else None,
    )
    return name, "model", None, info


def import_otlp(data: bytes, *, project: str, variant: str | None = None) -> ImportResult:
    """Convert one OTLP/JSON document, or one document per line, into runs.

    Each trace with exactly one root becomes one run. Traces with several roots, or with spans whose parent
    is absent, are kept out and counted, because their totals would be misleading.
    """
    validate_project(project)
    notes: Counter[str] = Counter()
    traces: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = defaultdict(list)
    count = 0
    try:
        for document in _documents(data):
            for resource in document["resourceSpans"]:
                for scope in resource.get("scopeSpans", []):
                    for span in scope.get("spans", []):
                        count += 1
                        if count > MAX_SPANS:
                            raise DataError(f"the export has more than {MAX_SPANS} spans")
                        notes["ignored_events"] += len(span.get("events") or [])
                        notes["ignored_links"] += len(span.get("links") or [])
                        traces[str(span["traceId"])].append((span, _attributes(span.get("attributes"), notes)))
    except DataError:
        raise
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise DataError("the input is not a supported OTLP/JSON trace export") from None
    runs = []
    for trace_id, spans in sorted(traces.items()):
        problem = _trace_problem(spans)
        if problem:
            notes[problem] += 1
            continue
        try:
            runs.append(_convert(trace_id, spans, project, variant))
        except (ValueError, KeyError, TypeError, OverflowError):
            notes["invalid_traces"] += 1
    return ImportResult(tuple(runs), tuple(sorted((k, v) for k, v in notes.items() if v)))


def _documents(data: bytes) -> list[dict[str, Any]]:
    text = data.decode("utf-8")
    try:
        return [json.loads(text)]
    except ValueError:
        return [json.loads(line) for line in text.splitlines() if line.strip()]


def _trace_problem(spans: list[tuple[dict[str, Any], dict[str, Any]]]) -> str | None:
    ids = [s.get("spanId") for s, _ in spans]
    if len(set(ids)) != len(ids):
        return "duplicate_span_ids"
    if any(s.get("parentSpanId") and s["parentSpanId"] not in ids for s, _ in spans):
        return "incomplete_traces"
    return None if sum(not s.get("parentSpanId") for s, _ in spans) == 1 else "ambiguous_roots"


def _hex(*parts: str, size: int) -> str:
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:size]


def _convert(
    trace_id: str, spans: list[tuple[dict[str, Any], dict[str, Any]]], project: str, variant: str | None
) -> RunRecord:
    root, root_attributes = next(item for item in spans if not item[0].get("parentSpanId"))
    origin, finish = int(root["startTimeUnixNano"]), int(root["endTimeUnixNano"])
    status, error = _status(root.get("status"))
    children: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = defaultdict(list)
    for item in spans:
        if item[0] is not root:
            children[item[0]["parentSpanId"]].append(item)
    for group in children.values():
        group.sort(key=lambda i: (int(i[0]["startTimeUnixNano"]), i[0]["spanId"]))
    records: list[SpanRecord] = []

    def add(item: tuple[dict[str, Any], dict[str, Any]], parent: str | None) -> str:
        span, attributes = item
        name, kind, tool, model = _details(clean_label(span["name"], "span name"), attributes)
        start, end = int(span["startTimeUnixNano"]), int(span["endTimeUnixNano"])
        if end < start:
            raise ValueError("a span ends before it starts")
        span_status, span_error = _status(span.get("status"))
        span_id = _hex(trace_id, str(span["spanId"]), size=16)
        records.append(
            SpanRecord(
                span_id, parent, name, kind, max(0, start - origin), end - start, span_status, span_error, tool, model
            )
        )
        return span_id

    # A root that is itself a model or tool call keeps its details in a span of its own.
    parent_of_children = None
    if _details("root", root_attributes)[1] != "function":
        parent_of_children = add((root, root_attributes), None)
    stack = [(item, parent_of_children) for item in reversed(children.pop(root["spanId"], []))]
    while stack:
        item, parent = stack.pop()
        span_id = add(item, parent)
        stack += [(child, span_id) for child in reversed(children.pop(item[0]["spanId"], []))]
    if children or finish < origin:
        raise ValueError("the trace is not a tree")
    return RunRecord(
        run_id=_hex(trace_id, size=32),
        project=project,
        name=clean_label(root["name"], "span name"),
        started_at=_EPOCH + timedelta(microseconds=origin // 1000),
        duration_ns=finish - origin,
        status=status,
        error_class=error,
        variant=variant,
        spans=tuple(records),
    )
