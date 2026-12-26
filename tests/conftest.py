from __future__ import annotations

import os
import socket
from collections.abc import Callable, Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from runproof import MemorySink, RunProof
from runproof.domain.records import ModelInfo, QualityOutcome, RunRecord, SpanRecord, ToolInfo

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every test runs in an empty directory and home, without RunProof settings or a network."""
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    monkeypatch.setattr("runproof.api._DEFAULT_CLIENTS", {})  # default clients keep their first directory
    for name in list(os.environ):
        if name.startswith("RUNPROOF"):
            monkeypatch.delenv(name)

    def refuse(self: socket.socket, address: object) -> None:
        if self.family != getattr(socket, "AF_UNIX", None):
            host = address[0] if isinstance(address, tuple) else ""
            if host not in ("127.0.0.1", "::1"):
                raise AssertionError("tests must not use the network")
        original(self, address)

    original = socket.socket.connect
    monkeypatch.setattr(socket.socket, "connect", refuse)


class FakeClock:
    def __init__(self) -> None:
        self.now = 1_000

    def __call__(self) -> int:
        return self.now

    def advance(self, nanoseconds: int) -> None:
        self.now += nanoseconds


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def sink() -> MemorySink:
    return MemorySink()


@pytest.fixture
def client(sink: MemorySink, clock: FakeClock) -> Iterator[RunProof]:
    with RunProof(project="support", sink=sink, strict=True, clock=clock) as instance:
        yield instance


_counter = iter(range(1, 10**9))


def make_span(name: str = "lookup", kind: str = "tool", **kw: object) -> SpanRecord:
    number = next(_counter)
    tool_fields = {k: kw.pop(k) for k in ("read_only", "operation", "retry_group", "attempt") if k in kw}
    model_fields = {
        k: kw.pop(k)
        for k in ("model", "provider", "input_tokens", "output_tokens", "cached_input_tokens", "cache_write_tokens",
                  "charge", "charge_currency")
        if k in kw
    }  # fmt: skip
    values: dict[str, object] = {
        "span_id": f"{number:016x}", "parent_id": None, "name": name, "kind": kind, "start_offset_ns": 0,
        "duration_ns": 10, "status": "ok",
        "tool": ToolInfo(**tool_fields) if kind == "tool" else None,
        "model": ModelInfo(**{"model": name, **model_fields}) if kind == "model" else None,
    }  # fmt: skip
    values.update(kw)
    return SpanRecord(**values)  # type: ignore[arg-type]


def make_run(
    case: str | None = "c1", variant: str | None = "baseline", passed: bool | None = True, **kw: object
) -> RunRecord:
    number = next(_counter)
    values: dict[str, object] = {
        "run_id": f"{number:032x}", "project": "support", "name": "answer",
        "started_at": datetime(2026, 1, 1, tzinfo=timezone.utc), "duration_ns": 1_000, "status": "ok",
        "case_id": case, "variant": variant, "quality": None if passed is None else QualityOutcome(passed),
    }  # fmt: skip
    values.update(kw)
    values["spans"] = tuple(values.get("spans", ()))  # type: ignore[arg-type]
    return RunRecord(**values)  # type: ignore[arg-type]


@pytest.fixture
def run_factory() -> Callable[..., RunRecord]:
    return make_run
