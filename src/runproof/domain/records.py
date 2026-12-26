"""Versioned trace records and their strict JSON representation."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from .._version import TRACE_SCHEMA_VERSION, __version__
from ..errors import DataError

Status = Literal["ok", "error", "cancelled", "incomplete"]
SpanKind = Literal["function", "tool", "model"]
UsageSource = Literal["provider", "manual", "synthetic", "imported"]

STATUSES = ("ok", "error", "cancelled", "incomplete")
KINDS = ("function", "tool", "model")
USAGE_SOURCES = ("provider", "manual", "synthetic", "imported")

MAX_LABEL = 200
MAX_COUNT = 2**53 - 1
_ID = re.compile(r"[0-9a-f]{16,32}\Z")
_ERROR_CLASS = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,79}\Z")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069]")
_CURRENCY = re.compile(r"[A-Z]{3}\Z")


@dataclass(frozen=True, slots=True)
class ToolInfo:
    """Declared tool semantics. ``operation`` and ``retry_group`` are per-run ordinals, never raw keys."""

    read_only: bool = False
    operation: int | None = None
    retry_group: int | None = None
    attempt: int | None = None


@dataclass(frozen=True, slots=True)
class ModelInfo:
    """Provider-reported usage. ``input_tokens`` is the total and includes both cache categories."""

    model: str
    provider: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_input_tokens: int | None = None
    cache_write_tokens: int | None = None
    usage_source: UsageSource | None = None
    charge: Decimal | None = None
    charge_currency: str | None = None

    @property
    def has_usage(self) -> bool:
        return self.input_tokens is not None or self.output_tokens is not None


@dataclass(frozen=True, slots=True)
class SpanRecord:
    span_id: str
    parent_id: str | None
    name: str
    kind: SpanKind
    start_offset_ns: int
    duration_ns: int
    status: Status
    error_class: str | None = None
    tool: ToolInfo | None = None
    model: ModelInfo | None = None


@dataclass(frozen=True, slots=True)
class QualityOutcome:
    """An independent assessment of the task result, distinct from execution status."""

    passed: bool
    evaluator: str | None = None


@dataclass(frozen=True, slots=True)
class RunRecord:
    run_id: str
    project: str
    name: str
    started_at: datetime
    duration_ns: int
    status: Status
    case_id: str | None = None
    repetition_id: str | None = None
    variant: str | None = None
    error_class: str | None = None
    quality: QualityOutcome | None = None
    spans: tuple[SpanRecord, ...] = ()
    truncated: bool = False
    dropped_spans: int = 0
    incomplete_spans: int = 0
    synthetic: bool = False
    sdk_version: str = __version__
    schema_version: str = TRACE_SCHEMA_VERSION

    @property
    def complete(self) -> bool:
        """Whether this record can support a strict comparison."""
        return self.status != "incomplete" and not self.truncated and self.incomplete_spans == 0


def clean_label(value: object, field: str) -> str:
    """Validate an external label. The message never repeats the rejected value."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    if len(value) > MAX_LABEL:
        raise ValueError(f"{field} exceeds {MAX_LABEL} characters")
    if _CONTROL.search(value):
        raise ValueError(f"{field} contains control characters")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError(f"{field} is not valid Unicode text") from None
    return value


def clean_count(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MAX_COUNT:
        raise ValueError(f"{field} must be a nonnegative integer")
    return value


def clean_currency(value: object, field: str = "currency") -> str:
    if not isinstance(value, str) or not _CURRENCY.match(value):
        raise ValueError(f"{field} must be a three-letter uppercase code")
    return value


def clean_money(value: object, field: str) -> Decimal:
    if isinstance(value, (bool, float)) or not isinstance(value, (str, int, Decimal)):
        raise ValueError(f"{field} must be a decimal string, integer or Decimal")
    try:
        amount = Decimal(value)
    except InvalidOperation:
        raise ValueError(f"{field} is not a decimal number") from None
    if not amount.is_finite() or amount < 0 or amount > Decimal("1e15"):
        raise ValueError(f"{field} must be finite and nonnegative")
    return amount


def safe_error_class(exc: BaseException) -> str:
    """Only a class name is ever stored. Messages, arguments and tracebacks are not."""
    name = type(exc).__name__
    return name if _ERROR_CLASS.match(name) else "Exception"


def run_to_dict(run: RunRecord) -> dict[str, Any]:
    return {
        "schema_version": run.schema_version,
        "record_type": "run",
        "run_id": run.run_id,
        "project": run.project,
        "name": run.name,
        "case_id": run.case_id,
        "repetition_id": run.repetition_id,
        "variant": run.variant,
        "started_at": run.started_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "duration_ns": run.duration_ns,
        "status": run.status,
        "error_class": run.error_class,
        "quality": None if run.quality is None else {"passed": run.quality.passed, "evaluator": run.quality.evaluator},
        "truncated": run.truncated,
        "dropped_spans": run.dropped_spans,
        "incomplete_spans": run.incomplete_spans,
        "synthetic": run.synthetic,
        "sdk_version": run.sdk_version,
        "spans": [_span_to_dict(span) for span in run.spans],
    }


def _span_to_dict(span: SpanRecord) -> dict[str, Any]:
    data: dict[str, Any] = {
        "span_id": span.span_id,
        "parent_id": span.parent_id,
        "name": span.name,
        "kind": span.kind,
        "start_offset_ns": span.start_offset_ns,
        "duration_ns": span.duration_ns,
        "status": span.status,
        "error_class": span.error_class,
    }
    if span.tool is not None:
        data["tool"] = {
            "read_only": span.tool.read_only,
            "operation": span.tool.operation,
            "retry_group": span.tool.retry_group,
            "attempt": span.tool.attempt,
        }
    if span.model is not None:
        info = span.model
        data["model"] = {
            "model": info.model,
            "provider": info.provider,
            "input_tokens": info.input_tokens,
            "output_tokens": info.output_tokens,
            "cached_input_tokens": info.cached_input_tokens,
            "cache_write_tokens": info.cache_write_tokens,
            "usage_source": info.usage_source,
            "charge": None if info.charge is None else str(info.charge),
            "charge_currency": info.charge_currency,
        }
    return data


def encode_run(run: RunRecord) -> bytes:
    text = json.dumps(run_to_dict(run), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return text.encode("utf-8") + b"\n"


_RUN_KEYS = {
    "schema_version",
    "record_type",
    "run_id",
    "project",
    "name",
    "case_id",
    "repetition_id",
    "variant",
    "started_at",
    "duration_ns",
    "status",
    "error_class",
    "quality",
    "truncated",
    "dropped_spans",
    "incomplete_spans",
    "synthetic",
    "sdk_version",
    "spans",
}
_SPAN_KEYS = {
    "span_id",
    "parent_id",
    "name",
    "kind",
    "start_offset_ns",
    "duration_ns",
    "status",
    "error_class",
    "tool",
    "model",
}
_TOOL_KEYS = {"read_only", "operation", "retry_group", "attempt"}
_MODEL_KEYS = {
    "model",
    "provider",
    "input_tokens",
    "output_tokens",
    "cached_input_tokens",
    "cache_write_tokens",
    "usage_source",
    "charge",
    "charge_currency",
}


def run_from_dict(data: object) -> RunRecord:
    """Parse and validate one record. Raises DataError without echoing record contents."""
    try:
        return _parse_run(data)
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        if isinstance(exc, KeyError):
            raise DataError("a required field is missing") from None
        if isinstance(exc, DataError):
            raise
        message = str(exc) if type(exc) is ValueError else "a field has an invalid value"
        raise DataError(message) from None


def _object(value: object, keys: set[str], what: str) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{what} must be an object")
    if not set(value) <= keys:
        raise ValueError(f"{what} has unknown fields")
    return value


def _optional_label(value: object, field: str) -> str | None:
    return None if value is None else clean_label(value, field)


def _optional_count(value: object, field: str) -> int | None:
    return None if value is None else clean_count(value, field)


def _choice(value: object, allowed: tuple[str, ...], field: str) -> Any:
    if not isinstance(value, str) or value not in allowed:
        raise ValueError(f"{field} is not a supported value")
    return value


def _boolean(value: object, field: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{field} must be true or false")
    return value


def _identifier(value: object, field: str) -> str:
    if not isinstance(value, str) or not _ID.match(value):
        raise ValueError(f"{field} is not a valid identifier")
    return value


def _error_class(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not _ERROR_CLASS.match(value):
        raise ValueError("error_class is invalid")
    return value


def _parse_run(raw: object) -> RunRecord:
    if isinstance(raw, dict) and "schema_version" in raw and raw["schema_version"] != TRACE_SCHEMA_VERSION:
        raise DataError(f"unsupported schema version (this release reads {TRACE_SCHEMA_VERSION})")
    data = _object(raw, _RUN_KEYS, "record")
    if data["record_type"] != "run":
        raise ValueError("record_type must be run")
    started_text = data["started_at"]
    if not isinstance(started_text, str):
        raise ValueError("started_at must be a UTC timestamp")
    started = datetime.fromisoformat(started_text.replace("Z", "+00:00"))
    if started.tzinfo is None:
        raise ValueError("started_at must include a UTC offset")
    quality_raw = data["quality"]
    quality = None
    if quality_raw is not None:
        fields = _object(quality_raw, {"passed", "evaluator"}, "quality")
        quality = QualityOutcome(
            _boolean(fields["passed"], "quality.passed"), _optional_label(fields.get("evaluator"), "evaluator")
        )
    if not isinstance(data["spans"], list):
        raise ValueError("spans must be an array")
    spans = tuple(_parse_span(item) for item in data["spans"])
    _check_tree(spans)
    return RunRecord(
        run_id=_identifier(data["run_id"], "run_id"),
        project=clean_label(data["project"], "project"),
        name=clean_label(data["name"], "name"),
        started_at=started.astimezone(timezone.utc),
        duration_ns=clean_count(data["duration_ns"], "duration_ns"),
        status=_choice(data["status"], STATUSES, "status"),
        case_id=_optional_label(data["case_id"], "case_id"),
        repetition_id=_optional_label(data["repetition_id"], "repetition_id"),
        variant=_optional_label(data["variant"], "variant"),
        error_class=_error_class(data["error_class"]),
        quality=quality,
        spans=spans,
        truncated=_boolean(data["truncated"], "truncated"),
        dropped_spans=clean_count(data["dropped_spans"], "dropped_spans"),
        incomplete_spans=clean_count(data["incomplete_spans"], "incomplete_spans"),
        synthetic=_boolean(data["synthetic"], "synthetic"),
        sdk_version=clean_label(data["sdk_version"], "sdk_version"),
    )


def _parse_span(raw: object) -> SpanRecord:
    data = _object(raw, _SPAN_KEYS, "span")
    kind = _choice(data["kind"], KINDS, "span kind")
    tool = model = None
    if data.get("tool") is not None:
        fields = _object(data["tool"], _TOOL_KEYS, "tool")
        tool = ToolInfo(
            read_only=_boolean(fields["read_only"], "read_only"),
            operation=_optional_count(fields.get("operation"), "operation"),
            retry_group=_optional_count(fields.get("retry_group"), "retry_group"),
            attempt=_optional_count(fields.get("attempt"), "attempt"),
        )
    if data.get("model") is not None:
        model = _parse_model(data["model"])
    if (kind == "tool") != (tool is not None) or (kind == "model") != (model is not None):
        raise ValueError("span details do not match the span kind")
    parent = data["parent_id"]
    return SpanRecord(
        span_id=_identifier(data["span_id"], "span_id"),
        parent_id=None if parent is None else _identifier(parent, "parent_id"),
        name=clean_label(data["name"], "span name"),
        kind=kind,
        start_offset_ns=clean_count(data["start_offset_ns"], "start_offset_ns"),
        duration_ns=clean_count(data["duration_ns"], "span duration_ns"),
        status=_choice(data["status"], STATUSES, "span status"),
        error_class=_error_class(data["error_class"]),
        tool=tool,
        model=model,
    )


def _parse_model(raw: object) -> ModelInfo:
    fields = _object(raw, _MODEL_KEYS, "model")
    charge = fields.get("charge")
    currency = fields.get("charge_currency")
    if (charge is None) != (currency is None):
        raise ValueError("charge and charge_currency must appear together")
    source = fields.get("usage_source")
    return ModelInfo(
        model=clean_label(fields["model"], "model"),
        provider=_optional_label(fields.get("provider"), "provider"),
        input_tokens=_optional_count(fields.get("input_tokens"), "input_tokens"),
        output_tokens=_optional_count(fields.get("output_tokens"), "output_tokens"),
        cached_input_tokens=_optional_count(fields.get("cached_input_tokens"), "cached_input_tokens"),
        cache_write_tokens=_optional_count(fields.get("cache_write_tokens"), "cache_write_tokens"),
        usage_source=None if source is None else _choice(source, USAGE_SOURCES, "usage_source"),
        charge=None if charge is None else clean_money(charge, "charge"),
        charge_currency=None if currency is None else clean_currency(currency, "charge_currency"),
    )


def _check_tree(spans: tuple[SpanRecord, ...]) -> None:
    """Parents must precede children, which also rules out cycles and duplicate IDs."""
    seen: set[str] = set()
    for span in spans:
        if span.span_id in seen:
            raise ValueError("span identifiers are not unique")
        if span.parent_id is not None and span.parent_id not in seen:
            raise ValueError("a span refers to a missing or later parent")
        seen.add(span.span_id)
