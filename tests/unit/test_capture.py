"""Transparency, isolation and lifecycle of the recording API."""

from __future__ import annotations

import asyncio
import contextvars
import functools
import inspect
import os
import sys
import threading
import traceback
import warnings
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

import runproof
from runproof import (
    ConfigurationError,
    InstrumentationError,
    MemorySink,
    RunProof,
    RunProofConfig,
    RunProofWarning,
    current_run,
    monitor,
    read_dataset,
)
from runproof.capture.recorder import ACTIVE


class BrokenSink:
    def write(self, run):
        raise OSError("disk full CANARY")

    def flush(self):
        raise OSError("CANARY")

    def close(self):
        raise OSError("CANARY")


def test_minimal_decorator_records_a_run_and_preserves_the_function(tmp_path):
    marker = object()

    @monitor(project="support")
    def answer(order_id: str, *, flag: bool = False) -> object:
        """Doc."""
        return marker

    assert answer("A1") is marker
    assert (answer.__name__, answer.__doc__) == ("answer", "Doc.")
    assert list(inspect.signature(answer).parameters) == ["order_id", "flag"]
    assert answer.__annotations__["order_id"] == "str"
    (run,) = read_dataset(".runproof/support.jsonl").runs
    assert (run.status, run.quality, run.spans, run.case_id) == ("ok", None, (), None)
    assert run.duration_ns > 0 and run.name.endswith("answer")


def test_import_has_no_side_effects(tmp_path):
    import subprocess

    code = (
        "import sys, threading, logging, warnings, os; before=(threading.active_count(), len(logging.root.handlers), "
        "len(warnings.filters)); import runproof; after=(threading.active_count(), len(logging.root.handlers), "
        "len(warnings.filters)); assert before==after; assert os.listdir('.')==[]; "
        "assert not any(m in sys.modules for m in ('mcp','openai','langgraph','socket','asyncio'))"
    )
    # Coverage measurement in the child would itself open files and load modules.
    env = {k: v for k, v in os.environ.items() if not k.startswith("COVERAGE")}
    subprocess.run([sys.executable, "-c", code], check=True, env=env)


def test_same_exception_and_original_traceback(client, sink):
    error = ValueError("CANARY-secret")

    @client.monitor()
    def fails():
        raise error

    with pytest.raises(ValueError) as caught:
        fails()
    assert caught.value is error
    assert traceback.extract_tb(error.__traceback__)[-1].name == "fails"
    assert error.__cause__ is None and error.__context__ is None
    assert (sink.runs[0].status, sink.runs[0].error_class) == ("error", "ValueError")


async def test_async_function_and_cancellation(client, sink):
    @client.monitor(name="work")
    async def work(delay):
        await asyncio.sleep(delay)
        return delay

    assert inspect.iscoroutinefunction(work)
    assert await work(0) == 0
    task = asyncio.create_task(work(60))
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert [r.status for r in sink.runs] == ["ok", "cancelled"]


def test_nested_calls_become_children_without_a_second_root(client, sink):
    @client.monitor(name="inner")
    def inner():
        return 1

    @client.monitor(name="outer")
    def outer():
        return inner() + inner()

    assert outer() == 2
    (run,) = sink.runs
    assert run.name == "outer" and [s.name for s in run.spans] == ["inner", "inner"]
    with client.run(name="root") as run_handle, run_handle.span("step"):
        outer()
    tree = {s.name: s for s in sink.runs[1].spans}
    assert tree["outer"].parent_id == tree["step"].span_id
    assert tree["inner"].parent_id == tree["outer"].span_id


def test_nested_run_attaches_to_the_outer_run(client, sink):
    with client.run(case_id="outer"), client.run(case_id="inner") as inner, inner.tool("t"):
        pass
    (run,) = sink.runs
    assert run.case_id == "outer" and len(run.spans) == 1


def test_independent_clients_do_not_mix():
    first, second = MemorySink(), MemorySink()
    with (
        RunProof("a", sink=first) as a,
        RunProof("b", sink=second) as b,
        a.run() as ra,
        b.run() as rb,
        ra.tool("ta"),
        rb.tool("tb"),
        ra.tool("ta2"),
    ):
        pass
    assert [s.name for s in first.runs[0].spans] == ["ta", "ta2"]
    assert first.runs[0].spans[1].parent_id == first.runs[0].spans[0].span_id
    assert [s.name for s in second.runs[0].spans] == ["tb"]


def test_bound_methods_classmethods_and_partials(client, sink):
    class Agent:
        @client.monitor()
        def answer(self, x):
            return (self, x)

        @classmethod
        @client.monitor()
        def build(cls):
            return cls

    agent = Agent()
    assert agent.answer(3) == (agent, 3)
    assert Agent.build() is Agent
    assert client.monitor(name="p")(functools.partial(max, 1))(2) == 2
    assert len(sink.runs) == 3


def test_unsupported_targets_fail_at_decoration_time(client):
    def generator():
        yield 1

    async def async_generator():
        yield 1

    for func in (generator, async_generator, functools.partial(generator)):
        with pytest.raises(ConfigurationError, match="generator"):
            client.monitor()(func)
    with pytest.raises(ConfigurationError, match="below"):
        client.monitor()(classmethod(lambda cls: 1))
    with pytest.raises(ConfigurationError, match="callable"):
        client.monitor()(3)


async def test_concurrent_tasks_keep_their_own_case(client, sink):
    async def handle(case):
        with client.run(case_id=case) as run:
            await asyncio.sleep(0)
            with run.tool(f"tool-{case}"):
                await asyncio.sleep(0.001)

    await asyncio.gather(*(handle(f"c{i}") for i in range(25)))
    assert len(sink.runs) == 25
    assert all([s.name for s in r.spans] == [f"tool-{r.case_id}"] for r in sink.runs)


async def test_child_tasks_attach_to_the_run_that_started_them(client, sink):
    async def child(i):
        with current_run().tool(f"t{i}"):
            await asyncio.sleep(0)

    with client.run():
        await asyncio.gather(child(1), child(2))
    assert {s.name for s in sink.runs[0].spans} == {"t1", "t2"}


def test_threads_are_isolated_unless_context_is_copied(client, sink):
    def work():
        with current_run().tool("in-thread"):
            pass

    with client.run(case_id="main"), ThreadPoolExecutor(1) as pool:
        pool.submit(work).result()
        pool.submit(contextvars.copy_context().run, work).result()
    assert len(sink.runs[0].spans) == 1


def test_simultaneous_threads_write_valid_lines():
    with RunProof("support") as client:

        def work(i):
            with client.run(case_id=f"c{i}") as run, run.tool("t"):
                pass

        threads = [threading.Thread(target=work, args=(i,)) for i in range(40)]
        [t.start() for t in threads]
        [t.join() for t in threads]
    data = read_dataset(".runproof/support.jsonl", strict=True)
    assert {r.case_id for r in data.runs} == {f"c{i}" for i in range(40)}


def test_context_is_restored_after_failure(client):
    with pytest.raises(RuntimeError), client.run() as run, run.tool("x"):
        raise RuntimeError
    assert ACTIVE.get() is None


def test_unfinished_and_late_spans_mark_the_run_incomplete(sink):
    with RunProof("p", sink=sink) as client:
        run = client.run()
        with run:
            open_span = run.tool("never-closed")
            open_span.__enter__()
        assert sink.runs[0].incomplete_spans == 1 and not sink.runs[0].complete
        with pytest.warns(RunProofWarning, match="ended after its run"):
            open_span.__exit__(None, None, None)
        with pytest.warns(RunProofWarning, match="started after its run"), run.tool("late"):
            pass
        assert len(sink.runs) == 1


def test_span_limit_truncates_and_marks_the_run(sink):
    config = RunProofConfig("p", max_spans_per_run=3)
    with RunProof(sink=sink, config=config) as client, client.run() as run:
        for _ in range(5):
            with run.tool("t"):
                pass
    record = sink.runs[0]
    assert (len(record.spans), record.dropped_spans, record.truncated, record.complete) == (3, 2, True, False)


def test_record_size_limit_drops_spans_but_keeps_a_valid_tree(sink):
    config = RunProofConfig("p", max_record_bytes=4096)
    with RunProof(sink=sink, config=config) as client, client.run() as run:
        for _ in range(100):
            with run.span("outer"), run.tool("t" * 100):
                pass
    record = sink.runs[0]
    assert record.truncated and len(runproof.domain.records.encode_run(record)) <= 4096
    assert runproof.domain.records.run_from_dict(runproof.domain.records.run_to_dict(record)) == record


def test_storage_failure_never_reaches_the_application():
    client = RunProof("p", sink=BrokenSink())

    @client.monitor()
    def answer():
        return 42

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        assert [answer() for _ in range(5)] == [42] * 5
        client.flush()
        client.close()
    assert len(caught) == 3  # one per kind of failure, not one per call
    assert not any("CANARY" in str(w.message) for w in caught)


def test_storage_failure_does_not_replace_an_application_error():
    client = RunProof("p", sink=BrokenSink(), strict=True)
    with pytest.raises(KeyError), client.run():
        raise KeyError("app")
    with pytest.raises(InstrumentationError), client.run():
        pass


def test_warnings_as_errors_do_not_break_the_application(capsys):
    client = RunProof("p", sink=BrokenSink())
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with client.run():
            pass
    assert "RunProof could not" in capsys.readouterr().err


def test_invalid_labels_preserve_the_application(sink):
    with RunProof("p", sink=sink) as client, warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with client.run(case_id="bad\ncase"):
            done = True
        with client.run() as run, run.tool("x\x00y"):
            pass
    assert done and len(sink.runs) == 1 and len(caught) == 2
    assert "bad" not in str(caught[0].message)
    with pytest.raises(InstrumentationError), RunProof("p", sink=sink, strict=True).run(case_id=""):
        pass


@pytest.mark.parametrize(
    "project", ["", "../x", "a/b", "a\\b", ".hidden", "x" * 65, "con", "NUL.txt", "a.", None, "a\n"]
)
def test_project_names_are_validated(project):
    with pytest.raises(ConfigurationError):
        RunProof(project)
    with pytest.raises(ConfigurationError):
        monitor(project=project)


@pytest.mark.parametrize(
    "options",
    [
        {"path": ""},
        {"path": "a\0"},
        {"path": "a", "directory": "b"},
        {"max_spans_per_run": 0},
        {"max_record_bytes": 10},
    ],
)
def test_invalid_configuration(options):
    with pytest.raises(ConfigurationError):
        RunProofConfig("p", **options)


def test_disabled_mode_has_no_effects(monkeypatch, tmp_path):
    monkeypatch.setenv("RUNPROOF_DISABLED", "1")

    @monitor(project="not/valid")
    def gen():
        yield 1

    assert list(gen()) == [1]  # generators pass through untouched

    @monitor(project="support")
    def fails():
        with current_run().model("m") as call:
            call.usage(input_tokens=-1)
        raise LookupError("x")

    with pytest.raises(LookupError):
        fails()
    with RunProof("p", path="explicit.jsonl", strict=True) as client, client.run(case_id="\n") as run:
        run.evaluate(passed="nonsense")
    assert os.listdir(".") == []


async def test_disabled_can_change_at_runtime(monkeypatch, sink):
    with RunProof("p", sink=sink) as client:

        @client.monitor()
        async def f():
            return 1

        monkeypatch.setenv("RUNPROOF_DISABLED", "true")
        assert await f() == 1 and not sink.runs
        monkeypatch.setenv("RUNPROOF_DISABLED", "0")
        assert await f() == 1 and len(sink.runs) == 1


def test_configuration_precedence(monkeypatch, tmp_path):
    monkeypatch.setenv("RUNPROOF_DIR", str(tmp_path / "env"))
    assert RunProofConfig("p").resolve_path() == tmp_path / "env" / "p.jsonl"
    assert RunProofConfig("p", directory="d").resolve_path() == Path("d/p.jsonl")
    assert RunProofConfig("p", path="x.jsonl").resolve_path() == Path("x.jsonl")
    monkeypatch.delenv("RUNPROOF_DIR")
    assert RunProofConfig("p").resolve_path() == Path(".runproof/p.jsonl")


def test_close_is_idempotent_and_blocks_new_runs(sink):
    client = RunProof("p", sink=sink)
    client.close()
    client.close()
    with pytest.warns(RunProofWarning, match="closed client"), client.run():
        pass
    assert client.closed and not sink.runs


def test_closing_during_a_run_discards_it_with_a_warning(sink):
    client = RunProof("p", sink=sink)
    with pytest.warns(RunProofWarning, match="store a completed run"), client.run():
        client.close()
    assert not sink.runs


def test_usage_charge_and_evaluation_validation(client, sink):
    with client.run() as run:
        with run.model("m", provider="p", operation="draft") as call:
            call.usage(input_tokens=0, output_tokens=5, cached_input_tokens=0)
            call.charge("0.01", "USD")
            for bad in ({"input_tokens": -1}, {"input_tokens": True}, {"input_tokens": 1.5}, {"source": "guess"}):
                with pytest.raises(InstrumentationError):
                    call.usage(**bad)
            for amount, currency in ((0.1, "USD"), ("nan", "USD"), ("-1", "USD"), ("1", "usd"), ("x", "USD")):
                with pytest.raises(InstrumentationError):
                    call.charge(amount, currency)
        with pytest.raises(InstrumentationError):
            call.usage(input_tokens=1)  # after the span ended
        with pytest.raises(InstrumentationError):
            run.evaluate(passed=1)
        run.evaluate(passed=False, evaluator="exact")
    with pytest.raises(InstrumentationError):
        run.evaluate(passed=True)
    info = sink.runs[0].spans[0].model
    assert (info.input_tokens, info.output_tokens, str(info.charge)) == (0, 5, "0.01")
    assert sink.runs[0].quality.passed is False


def test_operation_keys_and_retries_become_ordinals(client, sink):
    with client.run() as run:
        for key in ("CANARY-a", "CANARY-b", "CANARY-a"):
            with run.tool("t", read_only=True, operation_key=key):
                pass
        for _ in range(2):
            with run.tool("t", retry_group="CANARY-g") as span:
                span.mark_error("Timeout")
        with run.tool("t", retry_group="CANARY-g", attempt=9):
            pass
        with pytest.raises(InstrumentationError):
            run.tool("t", operation_key=[])
    spans = sink.runs[0].spans
    assert [s.tool.operation for s in spans[:3]] == [1, 2, 1]
    assert [(s.tool.retry_group, s.tool.attempt, s.status) for s in spans[3:]] == [
        (1, 1, "error"), (1, 2, "error"), (1, 9, "ok"),
    ]  # fmt: skip
    assert spans[3].error_class == "Timeout"


def test_mark_error_accepts_only_class_names(client, sink):
    with client.run() as run, run.tool("t") as span:
        span.mark_error("secret message with spaces")
    assert sink.runs[0].spans[0].error_class == "ReportedError"


def test_durations_come_from_the_clock(client, sink, clock):
    with client.run() as run:
        clock.advance(100)
        with run.tool("t"):
            clock.advance(50)
        clock.advance(7)
    record = sink.runs[0]
    assert (record.duration_ns, record.spans[0].start_offset_ns, record.spans[0].duration_ns) == (157, 100, 50)


def test_entering_a_span_twice_is_reported(sink):
    with RunProof("p", sink=sink) as client, client.run() as run:
        span = run.tool("t")
        with span:
            pass
        with pytest.warns(RunProofWarning, match="twice"), span:
            pass
    assert len(sink.runs[0].spans) == 1


def test_current_run_outside_a_run_is_inert():
    with current_run() as run, run.model("m") as call, run.span("s"):
        call.usage(input_tokens=1)
        call.mark_error()
        run.evaluate(passed=True)
    assert os.listdir(".") == []


@pytest.mark.skipif(not hasattr(os, "fork"), reason="needs fork")
@pytest.mark.filterwarnings("ignore::DeprecationWarning")
def test_forked_child_writes_its_own_shard():
    client = RunProof("support")
    with client.run(case_id="parent"):
        pass
    pid = os.fork()
    if pid == 0:
        with client.run(case_id="child"):
            pass
        os._exit(0)
    os.waitpid(pid, 0)
    client.close()
    assert len(list(Path(".runproof").glob("support.shard-*.jsonl"))) == 1
    assert {r.case_id for r in read_dataset(".runproof/support.jsonl").runs} == {"parent", "child"}
    assert {r.case_id for r in read_dataset(".runproof").runs} == {"parent", "child"}
