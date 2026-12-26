from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from runproof import ConfigurationError, DataError, MemorySink, RunProof, analyze, read_dataset
from runproof.adapters.langgraph import require_langgraph, traced_node
from runproof.adapters.openai import extract_usage, record_usage
from runproof.adapters.otlp import import_otlp
from runproof.cli.main import main

from ..conftest import ROOT

FIXTURE = ROOT / "tests/fixtures/otlp.json"


def responses_usage(**changes):
    values = {"input_tokens": 100, "output_tokens": 20,
              "input_tokens_details": NS(cached_tokens=40, cache_write_tokens=0)} | changes  # fmt: skip
    return NS(usage=NS(**values), output_text="CANARY")


def test_openai_usage_is_copied_and_nothing_else(client, sink):
    with client.run() as run, run.model("m") as call:
        record_usage(call, responses_usage())
    info = sink.runs[0].spans[0].model
    assert (info.input_tokens, info.output_tokens, info.cached_input_tokens, info.cache_write_tokens) == (
        100,
        20,
        40,
        0,
    )
    assert info.usage_source == "provider" and "CANARY" not in repr(sink.runs)


def test_openai_chat_completions_and_missing_fields():
    chat = NS(usage=NS(prompt_tokens=7, completion_tokens=3, prompt_tokens_details=None))
    found = extract_usage(chat)
    assert (found.input_tokens, found.output_tokens, found.missing) == (
        7,
        3,
        ("cached_input_tokens", "cache_write_tokens"),
    )
    assert extract_usage(NS(usage=None)).missing[:2] == ("input_tokens", "output_tokens")
    assert extract_usage(NS(usage=NS(input_tokens=True, output_tokens=-1))).input_tokens is None


def test_openai_streams_are_refused():
    with pytest.raises(TypeError, match="streaming"):
        extract_usage(iter([]))


def test_openai_installed_types():
    pytest.importorskip("openai")
    from openai.types import CompletionUsage
    from openai.types.completion_usage import PromptTokensDetails
    from openai.types.responses import ResponseUsage

    details = {"cached_tokens": 2, "cache_write_tokens": 1}
    usage = ResponseUsage.model_validate(
        {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15, "input_tokens_details": details,
         "output_tokens_details": {"reasoning_tokens": 0}}
    )  # fmt: skip
    assert extract_usage(NS(usage=usage)).cached_input_tokens == 2
    chat = CompletionUsage(
        prompt_tokens=10,
        completion_tokens=5,
        total_tokens=15,
        prompt_tokens_details=PromptTokensDetails(cached_tokens=3),
    )
    assert extract_usage(NS(usage=chat)).cached_input_tokens == 3


def test_traced_nodes_attach_to_the_active_run(client, sink):
    @traced_node("draft")
    def draft(state):
        return {**state, "a": 1}

    assert draft({}) == {"a": 1}  # works without a run
    with client.run():
        draft({"secret": "CANARY"})
    assert [s.name for s in sink.runs[0].spans] == ["draft"] and "CANARY" not in repr(sink.runs)


async def test_async_traced_node(client, sink):
    @traced_node("draft")
    async def draft(state):
        return state

    with client.run():
        assert await draft(3) == 3
    assert sink.runs[0].spans[0].status == "ok"


def test_langgraph_help_when_absent(monkeypatch):
    monkeypatch.setattr("importlib.util.find_spec", lambda name: None)
    with pytest.raises(ConfigurationError, match="extra"):
        require_langgraph()


def test_langgraph_real_graph():
    pytest.importorskip("langgraph")
    import runpy

    sink = MemorySink()
    module = runpy.run_path(str(ROOT / "examples/langgraph_agent.py"))
    with RunProof("support", sink=sink) as client:
        assert module["answer"](client, "A1") == "Order A1 is delivered"
    (run,) = sink.runs
    assert [s.name for s in run.spans] == ["retrieve", "lookup_order", "write", "fake-model"]
    assert run.spans[1].parent_id == run.spans[0].span_id


def test_otlp_import_maps_the_documented_subset():
    result = import_otlp(FIXTURE.read_bytes(), project="support", variant="baseline")
    (run,) = result.runs
    assert (run.name, run.duration_ns, run.started_at.isoformat()) == (
        "answer",
        1_500_000_000,
        "2026-01-01T00:00:00+00:00",
    )
    tool, chat = run.spans
    assert (tool.kind, tool.name, tool.status, tool.start_offset_ns) == ("tool", "lookup", "error", 100_000_000)
    assert (chat.model.model, chat.model.provider, chat.model.input_tokens, chat.model.output_tokens) == (
        "example-model",
        "example",
        120,
        30,
    )
    assert dict(result.notes) == {
        "ambiguous_roots": 1,
        "incomplete_traces": 1,
        "ignored_attributes": 2,
        "ignored_events": 1,
    }
    assert "CANARY" not in repr(result)


def test_otlp_cli_and_reimport(capsys):
    assert main(["import-otlp", "--input", str(FIXTURE), "--out", "t.jsonl", "--project", "support"]) == 0
    assert "ambiguous_roots: 1" in capsys.readouterr().err
    assert len(read_dataset("t.jsonl", strict=True).runs) == 1
    assert analyze("t.jsonl").metric("input_tokens").value == 120
    assert main(["import-otlp", "--input", str(FIXTURE), "--out", "t.jsonl", "--project", "support"]) == 2
    Path("empty.json").write_text('{"resourceSpans": []}')
    assert main(["import-otlp", "--input", "empty.json", "--out", "e.jsonl", "--project", "p"]) == 3


def test_otlp_lines_model_roots_and_invalid_traces():
    span = {"traceId": "t", "spanId": "1", "name": "chat", "startTimeUnixNano": "5", "endTimeUnixNano": "9",
            "attributes": [{"key": "gen_ai.request.model", "value": {"stringValue": "m"}}]}  # fmt: skip
    doc = lambda *spans: json.dumps({"resourceSpans": [{"scopeSpans": [{"spans": list(spans)}]}]})  # noqa: E731
    lines = "\n".join([doc(span), doc({**span, "traceId": "u", "endTimeUnixNano": "1"})])
    result = import_otlp(lines.encode(), project="p")
    assert result.runs[0].spans[0].model.model == "m" and dict(result.notes)["invalid_traces"] == 1
    assert dict(import_otlp(doc(span, span).encode(), project="p").notes) == {"duplicate_span_ids": 1}
    for bad in (b"nonsense", b"{}", b"[]", b'{"resourceSpans": 3}'):
        with pytest.raises(DataError):
            import_otlp(bad, project="p")
