"""Mutable state behind one active run, and the public handles that write to it.

Handles never expose or store application data. Every handle method is a no-op once the run is finished,
except that late activity is reported once through the guard.
"""

from __future__ import annotations

import contextvars
import secrets
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from decimal import Decimal
from types import TracebackType
from typing import TYPE_CHECKING, TypeVar

from ..domain.records import (
    USAGE_SOURCES,
    ModelInfo,
    QualityOutcome,
    RunRecord,
    SpanKind,
    SpanRecord,
    Status,
    ToolInfo,
    UsageSource,
    clean_count,
    clean_currency,
    clean_label,
    clean_money,
    encode_run,
    safe_error_class,
)
from ..errors import InstrumentationError
from .guard import Guard

if TYPE_CHECKING:
    from typing_extensions import Self

T = TypeVar("T")


@dataclass(slots=True)
class Frame:
    """One entry of the context-local stack: which span is active, for which recorder."""

    recorder: RunRecorder
    span_id: str | None
    outer: Frame | None


ACTIVE: contextvars.ContextVar[Frame | None] = contextvars.ContextVar("runproof_active", default=None)


def find_frame(owner: object) -> Frame | None:
    """The innermost live frame that belongs to ``owner`` (or to anyone when owner is None)."""
    frame = ACTIVE.get()
    while frame is not None:
        if not frame.recorder.finished and (owner is None or frame.recorder.owner is owner):
            return frame
        frame = frame.outer
    return None


@dataclass(slots=True)
class _OpenSpan:
    span_id: str
    parent_id: str | None
    name: str
    kind: SpanKind
    started_ns: int
    tool: ToolInfo | None
    model: ModelInfo | None
    ended_ns: int | None = None
    status: Status = "incomplete"
    error_class: str | None = None


def outcome(exc: BaseException | None) -> tuple[Status, str | None]:
    if exc is None:
        return "ok", None
    # A CancelledError can only exist if asyncio is loaded, so avoid importing it here.
    cancelled = getattr(sys.modules.get("asyncio"), "CancelledError", KeyboardInterrupt)
    if isinstance(exc, (cancelled, KeyboardInterrupt, GeneratorExit)):
        return "cancelled", safe_error_class(exc)
    return "error", safe_error_class(exc)


class RunRecorder:
    """Collects one root run. Thread-safe, because child threads and tasks may add spans."""

    def __init__(
        self,
        owner: object,
        guard: Guard,
        *,
        project: str,
        name: str,
        case_id: str | None,
        variant: str | None,
        repetition_id: str | None,
        clock: Callable[[], int],
        max_spans: int,
        max_bytes: int,
        synthetic: bool,
    ) -> None:
        self.owner = owner
        self.guard = guard
        self.finished = False
        self._project = project
        self._name = name
        self._case_id = case_id
        self._variant = variant
        self._repetition_id = repetition_id
        self._clock = clock
        self._max_spans = max_spans
        self._max_bytes = max_bytes
        self._synthetic = synthetic
        self._run_id = secrets.token_hex(16)
        self._lock = threading.Lock()
        self._spans: list[_OpenSpan] = []
        self._dropped = 0
        self._ordinals: dict[tuple[str, object], int] = {}
        self._attempts: dict[int, int] = {}
        self._quality: QualityOutcome | None = None
        self._started_at = datetime.now(timezone.utc)
        self._started_ns = clock()

    def ordinal(self, namespace: str, key: object) -> int:
        """Map a caller key to a per-run number. The key lives only in memory for the length of the run."""
        with self._lock:
            size = sum(1 for space, _ in self._ordinals if space == namespace)
            return self._ordinals.setdefault((namespace, key), size + 1)

    def next_attempt(self, group: int) -> int:
        with self._lock:
            self._attempts[group] = self._attempts.get(group, 0) + 1
            return self._attempts[group]

    def start(
        self, name: str, kind: SpanKind, parent_id: str | None, tool: ToolInfo | None, model: ModelInfo | None
    ) -> _OpenSpan | None:
        with self._lock:
            if self.finished:
                return None
            if len(self._spans) >= self._max_spans:
                self._dropped += 1
                return None
            span = _OpenSpan(secrets.token_hex(8), parent_id, name, kind, self._clock(), tool, model)
            self._spans.append(span)
            return span

    def end(self, span: _OpenSpan, status: Status, error_class: str | None) -> bool:
        with self._lock:
            if self.finished:
                return False
            span.ended_ns = self._clock()
            span.status = status
            span.error_class = error_class
            return True

    def update_model(self, span: _OpenSpan, change: Callable[[ModelInfo], ModelInfo]) -> bool:
        with self._lock:
            if self.finished or span.model is None:
                return False
            span.model = change(span.model)
            return True

    def set_quality(self, quality: QualityOutcome) -> bool:
        with self._lock:
            if self.finished:
                return False
            self._quality = quality
            return True

    def finish(self, status: Status, error_class: str | None) -> RunRecord:
        with self._lock:
            ended = self._clock()
            self.finished = True
            self._ordinals.clear()
            spans = tuple(
                SpanRecord(
                    span_id=s.span_id,
                    parent_id=s.parent_id,
                    name=s.name,
                    kind=s.kind,
                    start_offset_ns=max(0, s.started_ns - self._started_ns),
                    duration_ns=max(0, (ended if s.ended_ns is None else s.ended_ns) - s.started_ns),
                    status=s.status,
                    error_class=s.error_class,
                    tool=s.tool,
                    model=s.model,
                )
                for s in self._spans
            )
            run = RunRecord(
                run_id=self._run_id,
                project=self._project,
                name=self._name,
                started_at=self._started_at,
                duration_ns=max(0, ended - self._started_ns),
                status=status,
                case_id=self._case_id,
                repetition_id=self._repetition_id,
                variant=self._variant,
                error_class=error_class,
                quality=self._quality,
                spans=spans,
                truncated=self._dropped > 0,
                dropped_spans=self._dropped,
                incomplete_spans=sum(1 for s in spans if s.status == "incomplete"),
                synthetic=self._synthetic,
            )
        return _fit(run, self._max_bytes)


def _fit(run: RunRecord, limit: int) -> RunRecord:
    """Drop the latest spans until the record fits. Parents start first, so any prefix stays a valid tree."""
    while len(run.spans) > 0 and len(encode_run(run)) > limit:
        keep = len(run.spans) // 2
        dropped = run.dropped_spans + len(run.spans) - keep
        run = replace(run, spans=run.spans[:keep], truncated=True, dropped_spans=dropped)
    return run


class SpanHandle:
    """Context manager for one operation inside a run. Obtained from a run handle."""

    def __init__(
        self,
        recorder: RunRecorder | None,
        name: str,
        kind: SpanKind,
        tool: ToolInfo | None = None,
        model: ModelInfo | None = None,
    ) -> None:
        self._recorder = recorder
        self._name = name
        self._kind: SpanKind = kind
        self._tool = tool
        self._model = model
        self._span: _OpenSpan | None = None
        self._token: contextvars.Token[Frame | None] | None = None
        self._entered = False
        self._marked: tuple[Status, str | None] | None = None

    def __enter__(self) -> Self:
        recorder = self._recorder
        if recorder is None:
            return self
        if self._entered:
            _problem(recorder.guard, "record a span that was entered twice", None)
            return self
        self._entered = True
        frame = find_frame(recorder.owner)
        parent = frame.span_id if frame is not None and frame.recorder is recorder else None
        self._span = recorder.start(self._name, self._kind, parent, self._tool, self._model)
        if self._span is not None:
            self._token = ACTIVE.set(Frame(recorder, self._span.span_id, ACTIVE.get()))
        elif recorder.finished:
            _problem(recorder.guard, "record a span that started after its run ended", None)
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        recorder, span = self._recorder, self._span
        if recorder is None or span is None:
            return
        self._span = None
        if self._token is not None:
            restore(self._token)
        status, error_class = outcome(exc)
        if exc is None and self._marked is not None:
            status, error_class = self._marked
        if not recorder.end(span, status, error_class):
            _problem(recorder.guard, "record a span that ended after its run", exc)

    def mark_error(self, error_class: str = "ReportedError") -> None:
        """Record a failure that the operation reported without raising. Pass a class name, not a message."""
        if self._recorder is not None:
            valid = error_class.isidentifier() and error_class.isascii() and len(error_class) <= 80
            self._marked = ("error", error_class if valid else "ReportedError")


class ModelHandle(SpanHandle):
    """A model call. Usage stays unknown until the provider's own counters are supplied."""

    def usage(
        self,
        *,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        cached_input_tokens: int | None = None,
        cache_write_tokens: int | None = None,
        source: UsageSource = "manual",
    ) -> None:
        """Record token counters. ``input_tokens`` is the total, including both cache categories."""

        def change(info: ModelInfo) -> ModelInfo:
            if source not in USAGE_SOURCES:
                raise ValueError("source is not supported")
            values = {
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "cached_input_tokens": cached_input_tokens,
                "cache_write_tokens": cache_write_tokens,
            }
            checked = {k: None if v is None else clean_count(v, k) for k, v in values.items()}
            return replace(info, **checked, usage_source=source)  # type: ignore[arg-type]

        self._update("record token usage", change)

    def charge(self, amount: str | int | Decimal, currency: str) -> None:
        """Record an amount the provider actually charged for this call."""
        self._update(
            "record a charge",
            lambda info: replace(info, charge=clean_money(amount, "amount"), charge_currency=clean_currency(currency)),
        )

    def _update(self, action: str, change: Callable[[ModelInfo], ModelInfo]) -> None:
        recorder, span = self._recorder, self._span
        if recorder is None:
            return
        try:
            if span is None or not recorder.update_model(span, change):
                raise InstrumentationError("the model span is not active")
        except Exception as exc:
            _problem(recorder.guard, action, exc, raising=True)


class RunHandle:
    """Context manager for one root run."""

    def __init__(
        self,
        recorder: RunRecorder | None,
        on_finish: Callable[[RunRecord], None] | None = None,
        *,
        attached: bool = False,
    ) -> None:
        self._recorder = recorder
        self._on_finish = on_finish
        self._attached = attached
        self._token: contextvars.Token[Frame | None] | None = None

    def __enter__(self) -> Self:
        if self._recorder is not None and not self._attached:
            self._token = ACTIVE.set(Frame(self._recorder, None, ACTIVE.get()))
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        recorder = self._recorder
        if recorder is None or self._attached:
            return
        if self._token is not None:
            restore(self._token)
        if recorder.finished:
            return
        try:
            run = recorder.finish(*outcome(exc))
            if self._on_finish is not None:
                self._on_finish(run)
        except Exception as error:
            _problem(recorder.guard, "store a completed run", error, raising=exc is None)

    def span(self, name: str) -> SpanHandle:
        """Record an application step such as a graph node."""
        return SpanHandle(self._recorder, self._label(name, "step"), "function")

    def tool(
        self,
        name: str,
        *,
        read_only: bool = False,
        operation_key: object = None,
        retry_group: object = None,
        attempt: int | None = None,
    ) -> SpanHandle:
        """Record a tool call.

        ``operation_key`` is an opaque, hashable equality marker: two calls with equal keys are the same
        operation. ``retry_group`` marks attempts of one logical call; attempts are numbered automatically.
        Raw keys never leave process memory.
        """
        recorder = self._recorder
        label = self._label(name, "tool")
        info = ToolInfo(read_only=read_only is True)
        if recorder is not None:
            try:
                group = None if retry_group is None else recorder.ordinal("retry", (label, retry_group))
                number = None
                if group is not None:
                    number = recorder.next_attempt(group) if attempt is None else clean_count(attempt, "attempt")
                operation = None if operation_key is None else recorder.ordinal("operation", operation_key)
                info = ToolInfo(read_only is True, operation, group, number)
            except Exception as exc:
                _problem(recorder.guard, "record tool identity", exc, raising=True)
        return SpanHandle(recorder, label, "tool", tool=info)

    def model(self, model: str, *, provider: str | None = None, operation: str | None = None) -> ModelHandle:
        """Record a model call. ``operation`` names the step when one model serves several purposes."""
        label = self._label(model, "unknown-model")
        name = label if operation is None else self._label(operation, label)
        owner = None if provider is None else self._label(provider, "unknown-provider")
        return ModelHandle(self._recorder, name, "model", model=ModelInfo(model=label, provider=owner))

    def evaluate(self, *, passed: bool, evaluator: str | None = None) -> None:
        """Record an independent verdict on the result. A run without one has unknown quality."""
        recorder = self._recorder
        if recorder is None:
            return
        try:
            if not isinstance(passed, bool):
                raise ValueError("passed must be True or False")
            label = None if evaluator is None else clean_label(evaluator, "evaluator")
            if not recorder.set_quality(QualityOutcome(passed, label)):
                raise InstrumentationError("the run has already ended")
        except Exception as exc:
            _problem(recorder.guard, "record a quality outcome", exc, raising=True)

    def _label(self, value: str, fallback: str) -> str:
        if self._recorder is None:
            return fallback
        try:
            return clean_label(value, "label")
        except ValueError as exc:
            _problem(self._recorder.guard, "use an invalid label", exc, raising=True)
            return fallback


def restore(token: contextvars.Token[Frame | None]) -> None:
    try:
        ACTIVE.reset(token)
    except ValueError:
        # The handle was closed in a different context, for example a callback in another task.
        # The original context keeps its frame, which find_frame ignores once the run has finished.
        pass


def _problem(guard: Guard, action: str, exc: BaseException | None, *, raising: bool = False) -> None:
    """Raise in strict mode when safe, otherwise warn. Never replaces an application exception."""
    if guard.strict and raising:
        raise InstrumentationError(f"RunProof could not {action}") from exc
    guard.report(action, exc)
