"""The public recording API: ``monitor``, ``RunProof`` and ``current_run``."""

from __future__ import annotations

import functools
import inspect
import os
import threading
import time
from collections.abc import Awaitable, Callable
from types import TracebackType
from typing import TYPE_CHECKING, Any, ParamSpec, TypeVar, cast

from .capture.guard import Guard
from .capture.recorder import RunHandle, RunRecorder, SpanHandle, find_frame
from .config import RunProofConfig, is_disabled, validate_project
from .domain.records import RunRecord, clean_label
from .errors import ConfigurationError, InstrumentationError
from .storage.jsonl import JsonlSink
from .storage.sink import Sink

if TYPE_CHECKING:
    from typing_extensions import Self

P = ParamSpec("P")
R = TypeVar("R")


class RunProof:
    """Records runs for one project.

    Creating a client touches no files. The trace file is opened when the first run completes.
    """

    def __init__(
        self,
        project: str = "default",
        *,
        path: str | os.PathLike[str] | None = None,
        directory: str | os.PathLike[str] | None = None,
        sink: Sink | None = None,
        strict: bool = False,
        process_shards: bool = False,
        config: RunProofConfig | None = None,
        clock: Callable[[], int] = time.perf_counter_ns,
    ) -> None:
        if config is None:
            config = RunProofConfig(
                project, path=path, directory=directory, strict=strict, process_shards=process_shards
            )
        self.config = config
        self._guard = Guard(config.strict)
        self._clock = clock
        self._sink = sink
        self._sink_lock = threading.Lock()
        self._closed = False

    @property
    def closed(self) -> bool:
        return self._closed

    def run(
        self,
        *,
        name: str = "run",
        case_id: str | None = None,
        variant: str | None = None,
        repetition_id: str | None = None,
    ) -> RunHandle:
        """Start a root run. Use opaque case labels, because labels are stored as given.

        Inside an active run of the same client, the call attaches to that run instead of creating a second
        root. The labels of the outer run apply.
        """
        if is_disabled():
            return RunHandle(None)
        if self._closed:
            self._problem("record a run on a closed client", None)
            return RunHandle(None)
        outer = find_frame(self)
        if outer is not None:
            return RunHandle(outer.recorder, attached=True)
        try:
            labels = {
                key: None if value is None else clean_label(value, key)
                for key, value in (("case_id", case_id), ("variant", variant), ("repetition_id", repetition_id))
            }
            label = clean_label(name, "name")
        except ValueError as exc:
            self._problem("record a run with an invalid label", exc)
            return RunHandle(None)
        recorder = RunRecorder(
            self,
            self._guard,
            project=self.config.project,
            name=label,
            clock=self._clock,
            max_spans=self.config.max_spans_per_run,
            max_bytes=self.config.max_record_bytes,
            synthetic=self.config.synthetic,
            **labels,
        )
        return RunHandle(recorder, self._store)

    def monitor(self, *, name: str | None = None) -> Callable[[Callable[P, R]], Callable[P, R]]:
        """Decorate a synchronous or asynchronous function. Nested monitored calls become child spans."""

        def decorate(func: Callable[P, R]) -> Callable[P, R]:
            return _wrap(func, lambda: self, name)

        return decorate

    def flush(self) -> None:
        """Ask the operating system to persist everything written so far."""
        self._sink_call("flush traces", lambda sink: sink.flush())

    def close(self) -> None:
        """Release the sink. Safe to call repeatedly. Runs still active are discarded with a warning."""
        if not self._closed:
            self._closed = True
            self._sink_call("close the trace file", lambda sink: sink.close())

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        try:
            self.close()
        except InstrumentationError:
            if exc is None:
                raise

    def _enter(self, name: str) -> RunHandle | SpanHandle:
        outer = find_frame(self)
        if outer is not None and not is_disabled():
            return SpanHandle(outer.recorder, name, "function")
        return self.run(name=name)

    def _store(self, run: RunRecord) -> None:
        if self._closed:
            raise InstrumentationError("the client was closed before the run ended")
        with self._sink_lock:
            if self._sink is None:
                self._sink = JsonlSink(self.config.resolve_path(), process_shards=self.config.process_shards)
            sink = self._sink
        sink.write(run)

    def _sink_call(self, action: str, call: Callable[[Sink], None]) -> None:
        if self._sink is None:
            return
        try:
            call(self._sink)
        except Exception as exc:
            self._problem(action, exc)

    def _problem(self, action: str, exc: BaseException | None) -> None:
        if self._guard.strict:
            raise InstrumentationError(f"RunProof could not {action}") from exc
        self._guard.report(action, exc)


_DEFAULT_CLIENTS: dict[tuple[str, str | None], RunProof] = {}
_DEFAULT_LOCK = threading.Lock()


def _default_client(project: str) -> RunProof:
    key = (project, os.environ.get("RUNPROOF_DIR"))
    with _DEFAULT_LOCK:
        client = _DEFAULT_CLIENTS.get(key)
        if client is None or client.closed:
            client = _DEFAULT_CLIENTS[key] = RunProof(project)
        return client


def monitor(*, project: str = "default", name: str | None = None) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Record calls to a function in ``.runproof/<project>.jsonl``.

    One decorator observes elapsed time and whether the call raised. It cannot see tool calls, token usage
    or whether the answer was correct. Use ``current_run()`` inside the function to add those.
    """
    if not is_disabled():
        validate_project(project)

    def decorate(func: Callable[P, R]) -> Callable[P, R]:
        return _wrap(func, lambda: _default_client(project), name)

    return decorate


def current_run() -> RunHandle:
    """The active run in this context, or a handle that ignores everything when there is none."""
    frame = None if is_disabled() else find_frame(None)
    return RunHandle(None if frame is None else frame.recorder, attached=True)


def _wrap(func: Callable[P, R], client: Callable[[], RunProof], name: str | None) -> Callable[P, R]:
    if isinstance(func, (classmethod, staticmethod)):
        if is_disabled():
            return func
        raise ConfigurationError("place the monitor decorator below @classmethod or @staticmethod")
    if not callable(func):
        raise ConfigurationError("monitor can only decorate a callable; write @monitor(project=...)")
    target: Any = inspect.unwrap(func)
    while isinstance(target, functools.partial):
        target = target.func
    if inspect.isgeneratorfunction(target) or inspect.isasyncgenfunction(target):
        if is_disabled():
            return func
        raise ConfigurationError(
            "monitor does not support generator functions, because returning an iterator is not completing "
            "the work. Wrap the code that consumes the stream in `with client.run(...)` instead"
        )
    label = name if name is not None else getattr(target, "__qualname__", type(target).__name__)
    label = label.replace("<locals>.", "")[-200:]
    if not is_disabled():
        try:
            clean_label(label, "name")
        except ValueError as exc:
            raise ConfigurationError(str(exc)) from None

    if inspect.iscoroutinefunction(target) or inspect.iscoroutinefunction(getattr(target, "__call__", None)):  # noqa: B004
        async_func = cast("Callable[P, Awaitable[Any]]", func)

        @functools.wraps(func)
        async def async_wrapper(*args: P.args, **kwargs: P.kwargs) -> Any:
            if is_disabled():
                return await async_func(*args, **kwargs)
            with client()._enter(label):
                return await async_func(*args, **kwargs)

        return cast("Callable[P, R]", async_wrapper)

    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        if is_disabled():
            return func(*args, **kwargs)
        with client()._enter(label):
            return func(*args, **kwargs)

    return wrapper
