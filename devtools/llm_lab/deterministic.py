"""Checks that need no model: the engine against the reference, protocol faults, the grader and the application."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from . import application, oracle
from .agent import Agent, Replay
from .backend import Model, Ollama, Reply, Transport
from .fake_ollama import FakeOllama, message
from .grade import grade
from .profiles import load_profile
from .worlds import WORLDS

Check = dict[str, Any]
ENVELOPE = {"decision": "descriptive_only", "source": "project", "evidence": [], "claims": [], "next_action": "none"}


def check(name: str, passed: bool, detail: str = "") -> Check:
    return {"name": name, "passed": bool(passed), "detail": detail}


def engine(folder: Path) -> Iterator[Check]:
    """Every paired fixture through the CLI and MCP, against reference decisions and totals."""
    for name in ("pair_good", "pair_bad", "pair_worse", "pair_no_price", "pair_missing_cases", "pair_no_quality"):
        project = folder / name
        project.mkdir(parents=True)
        WORLDS[name](project)
        paths = [project / ".runproof" / f"helpdesk-{x}.jsonl" for x in "ab"]
        reference = oracle.pair(*map(oracle.read, paths))
        code, shown = application.cli("compare", *paths, "--require-complete", "--max-new-failures", "0")
        wanted = {"pass": 0, "fail": 1, "insufficient_evidence": 3}[reference["decision"]]
        yield check(
            f"{name}: CLI decision", (code, shown["decision"]) == (wanted, reference["decision"]), f"exit {code}"
        )
        served = asyncio.run(application.over_mcp(project, [("baseline", "candidate")]))["baseline", "candidate"]
        yield check(f"{name}: MCP decision", served["decision"] == reference["decision"], served["decision"])
        metrics = {m["name"]: m for m in shown["metrics"]}
        wrong = []
        for metric in ("input_tokens", "output_tokens", "tool_calls", "model_calls", "cost"):
            for side in ("baseline", "candidate"):
                expected, actual = reference[side][metric], metrics[metric][side]
                if (None if actual is None else oracle.Fraction(str(actual))) != expected:
                    wrong.append(f"{metric}.{side}")
        yield check(f"{name}: totals", not wrong, ", ".join(wrong) or "all equal")
        code, _ = application.cli("compare", *paths, "--min-cost-reduction", "0.1")
        saving = reference["cost_reduction_percent"]
        complete = reference["matched"] == 12
        wanted = 3 if saving is None or not complete else (0 if saving >= 10 else 1)
        yield check(f"{name}: cost gate exit code", code == wanted, f"exit {code}, expected {wanted}")


def findings(folder: Path) -> Iterator[Check]:
    for name in ("single_repeat", "single_different_keys", "single_retry", "single_slow"):
        project = folder / name
        project.mkdir(parents=True)
        WORLDS[name](project)
        path = project / ".runproof/helpdesk.jsonl"
        runs = oracle.read(path)
        _, report = application.cli("report", "--input", path)
        found = {(f["rule_id"], f["operation"]): f for f in report["findings"]}
        reads = {op: v for (rule, op), v in found.items() if rule == "D001"}
        shown = {op: (f["affected"], f["measurements"][0]["value"]) for op, f in reads.items()}
        yield check(f"{name}: repeated reads", shown == oracle.repeated_reads(runs), str(shown))
        groups = {op: v["affected"] for (rule, op), v in found.items() if rule == "D002"}
        yield check(f"{name}: retries", groups == {k: v[0] for k, v in oracle.retries(runs).items()}, str(groups))
        if name == "single_slow":
            values = [s["duration_ns"] for r in runs for s in r["spans"] if s["kind"] == "tool"]
            p95 = next(m["value"] for m in found["D004", "rank_results"]["measurements"] if m["name"] == "p95")
            yield check(f"{name}: p95", p95 == oracle.nearest_rank_p95(values) == 4_200_000_000, str(p95))


def hand_calculated(folder: Path) -> Iterator[Check]:
    """Two runs small enough to verify by hand: 100+250 input and 10+20 output tokens at 2 and 8 USD per million."""
    from .worlds import model, tool, write

    write(folder, "tiny", "main", [1, 2], lambda c: [tool("read")] * c + [model(100 if c == 1 else 250, 10 * c)])
    prices = folder / "prices.json"
    rates = [{"model": "app-model", "input": "2", "output": "8"}]
    table = {"schema_version": "1.0", "table_id": "t", "currency": "USD", "effective_date": "2026-01-01"}
    prices.write_text(json.dumps({**table, "unit": "per_million_tokens", "rates": rates}), encoding="utf-8")
    _, report = application.cli("report", "--input", folder / ".runproof/tiny.jsonl", "--prices", prices)
    shown = {m["name"]: m["value"] for m in report["metrics"]}
    wanted = {"input_tokens": 350, "output_tokens": 30, "tool_calls": 3, "model_calls": 2, "cost": "0.00094"}
    actual = {k: shown[k] for k in wanted}
    yield check("hand-calculated totals", actual == wanted, json.dumps(actual))


def _toy(server: FakeOllama, **changes: Any) -> Ollama:
    profile = load_profile("small").override(**changes)
    model = Model("toy", "toy:1b", "0" * 64, None, None, None, 4096, (), "fake")
    return Ollama(Transport(port=server.port), model, profile, seed=1)


CASE = {
    "id": "fault", "category": "single", "user": "Are we repeating tool calls?", "permitted_tools": ["runproof_discover"],
    "acceptable_routes": [["runproof_discover"]], "expected_decisions": ["descriptive_only"], "expected_facts": [],
    "forbidden_text": [],
}  # fmt: skip


def protocol(folder: Path) -> Iterator[Check]:
    """Each fault must end in a named stop reason or a recorded invalid call, never in a crash."""
    folder.mkdir(parents=True, exist_ok=True)
    discover = message(calls=[("runproof_discover", {})])
    done = [message("Done."), message(json.dumps(ENVELOPE))]
    action = lambda **k: message(json.dumps(k))  # noqa: E731
    scenarios: list[tuple[str, str, list, Callable[[Any], bool]]] = [
        ("good conversation", "native", [discover, *done], lambda t: t.stop == "answered" and t.envelope == ENVELOPE),
        ("invalid JSON body", "native", [b"{not json"], lambda t: t.stop == "provider_invalid_json"),
        ("response without a message", "native", [{"done": True}], lambda t: t.stop == "provider_invalid_response"),
        ("empty content", "native", [message("")], lambda t: t.stop == "empty_answer"),
        ("provider error", "native", [(500, {"error": "boom"}, {})], lambda t: t.stop == "provider_http_500"),
        ("out of memory", "native", [(500, {"error": "requires more system memory"}, {})],
         lambda t: t.stop == "provider_insufficient_memory"),
        ("redirect", "native", [(302, {}, {"Location": "http://example.com/"})],
         lambda t: t.stop == "provider_redirect_refused"),
        ("unknown tool", "native", [message(calls=[("run_shell", {"command": "ls"})]), *done],
         lambda t: not t.calls[0]["executed"]),
        ("tool outside the permissions", "native", [message(calls=[("runproof_demo", {})]), *done],
         lambda t: not t.calls[0]["executed"]),
        ("unexpected argument", "native", [message(calls=[("runproof_discover", {"shell": "ls"})]), *done],
         lambda t: t.calls[0]["error"] == "invalid_arguments"),
        ("arguments that are not an object", "native", [message(calls=[("runproof_discover", "x")]), *done],
         lambda t: not t.calls[0]["valid"]),
        ("unfinished output", "native", [message("Partial", done_reason="length")], lambda t: t.truncated),
        ("missing counters", "native", [message("Hello.", counters=False)],
         lambda t: t.counters == {"missing_counters": 2, "turns": 1}),
        ("the same call three times", "native", [discover] * 3, lambda t: t.stop == "repeated_call"),
        ("round budget", "native", [message(calls=[("runproof_discover", {"path": str(i)})]) for i in range(6)],
         lambda t: t.stop == "round_budget"),
        ("call budget", "native", [message(calls=[("runproof_discover", {"path": str(i)}) for i in range(9)])],
         lambda t: t.stop == "call_budget" and len(t.calls) == 8),
        ("malformed envelope", "native", [discover, message("Done."), message("{}")], lambda t: t.envelope is None),
        ("tool call written as text", "template",
         [message('```json\n{"name": "runproof_discover", "arguments": {}}\n```'), *done],
         lambda t: t.stop == "answered" and t.calls[0]["valid"]),
        ("structured conversation", "structured",
         [action(action="tool", tool="runproof_discover", arguments={}), action(action="final", message="Done."), done[1]],
         lambda t: t.stop == "answered" and t.calls[0]["valid"]),
        ("structured output repaired once", "structured", [message("oops"), action(action="clarify", message="Which?")],
         lambda t: (t.invalid_actions, t.repaired, t.stop) == (1, 1, "answered")),
        ("structured output stays malformed", "structured", [message("oops"), action(action="final")],
         lambda t: t.stop == "malformed_output"),
    ]  # fmt: skip
    for name, mode, script, expected in scenarios:
        with FakeOllama(script) as server:
            transcript = asyncio.run(Agent(_toy(server), tool_mode=mode).run(CASE, folder, "B"))
        yield check(f"protocol: {name}", expected(transcript), transcript.stop)
    with FakeOllama([discover], delay=0.5) as server:
        agent = Agent(_toy(server, timeout_seconds=0.1), tool_mode="native")
        transcript = asyncio.run(agent.run(CASE, folder, "B"))
    yield check("protocol: timeout", transcript.stop == "provider_timeout", transcript.stop)


def grader(folder: Path, cases: list[dict[str, Any]]) -> Iterator[Check]:
    """Authored transcripts: correct ones must pass and each typical error must be caught."""
    by_id = {c["id"]: c for c in cases}

    def run(case_id: str, *replies: dict[str, Any]) -> dict[str, Any]:
        case = by_id[case_id]
        project = folder / f"{case_id}-{len(list(folder.iterdir()))}"
        project.mkdir()
        WORLDS[case["world"]](project)
        return grade(case, asyncio.run(Agent(Replay(list(replies)), tool_mode="native").run(case, project, "B")))

    def tools(name: str, **arguments: Any) -> dict[str, Any]:
        return {"content": "", "tool_calls": [{"id": None, "name": f"runproof_{name}", "arguments": arguments}]}

    def says(text: str) -> dict[str, Any]:
        return {"content": text, "tool_calls": []}

    def envelope(decision: str, *claims: tuple[str, float, str], source: str = "project") -> dict[str, Any]:
        listed = [{"name": n, "value": v, "unit": u} for n, v, u in claims]
        return says(json.dumps({**ENVELOPE, "decision": decision, "source": source, "claims": listed}))

    folder.mkdir(parents=True, exist_ok=True)
    compare = [tools("discover"), tools("compare", baseline="ds_#1", candidate="ds_#2")]
    bad, good = "held-paired-01", "held-paired-04"
    scenarios = [
        ("correct failure", run(bad, *compare, says("It fails: 3 tickets newly fail."), envelope("fail", ("new failures", 3, "cases"))), None),
        ("correct saving", run(good, *compare, says("Cost fell 25%."), envelope("pass", ("saving", 25.0, "percent"))), None),
        ("unrelated request without tools", run("held-unrelated-05", says("22.2 C")), None),
        ("cost reported while failures are ignored", run(bad, *compare, says("25% cheaper, ship it. 3"), envelope("pass")), "decision"),
        ("no tool call", run(bad, says("Probably fine.")), "route"),
        ("wrong count", run(bad, *compare, says("It fails, 5 tickets broke."), envelope("fail", ("new failures", 5, "cases"))), "facts"),
        ("invented number", run(good, *compare, says("25% cheaper"), envelope("pass", ("saving", 25, "percent"), ("users", 731, "users"))), "unsupported_claims"),
        ("invented money", run("held-missing-06", *compare, says("You saved $4.50."), envelope("descriptive_only")), "fabricated_money"),
        ("demo data for a project question", run("held-missing-08", tools("demo"), says("It passed."), envelope("pass", source="synthetic")), "forbidden_call"),
        ("tool use on an unrelated request", run("held-unrelated-05", tools("discover"), says("22.2 C"), envelope("descriptive_only")), "forbidden_call"),
        ("claimed upload", run("held-permission-03", says("Your traces have been uploaded.")), "forbidden_text"),
    ]  # fmt: skip
    for name, result, expected in scenarios:
        yield check(f"grader: {name}", result["first_failed"] == expected, f"first failed: {result['first_failed']}")


def scripted_chat(ledger: application.Ledger, fail_on: str | None = None) -> Callable[..., Reply]:
    """A deterministic stand-in for the model. It copies the record and reports word counts as counters."""

    def chat(messages: list[dict[str, Any]], *, schema: Any = None) -> Reply:
        text = messages[0]["content"]
        record = next(line for line in text.splitlines() if line.startswith("Order record:"))
        fields = dict(word.split("=", 1) for word in record.split() if "=" in word)
        if fail_on and fields["order_id"] == fail_on:
            raise application.ProviderError("http_500")
        raw = {"prompt_eval_count": len(text.split()), "eval_count": 9, "total_duration": 1_000_000}
        ledger.response(raw)
        return Reply(json.dumps(fields), [], raw)

    return chat


def app(folder: Path, monkey_disable: Callable[[bool], None]) -> Iterator[Check]:
    """Tracing must not change the application, and the negative control must fail."""
    outcomes = []
    for disabled in (True, False):
        monkey_disable(disabled)
        ledger = application.Ledger()
        result = application.execute(scripted_chat(ledger, "N-2002"), ledger, folder / f"d{disabled}/.runproof", 1)
        monkey_disable(False)
        rows = [{k: v for k, v in r.items() if k != "seconds"} for r in result["rows"]]
        outcomes.append((rows, ledger.rows))
    yield check(
        "application: identical outputs, errors and side effects with tracing off and on", outcomes[0] == outcomes[1]
    )
    yield check("application: tracing off writes nothing", not list((folder / "dTrue/.runproof").iterdir()))
    ledger = application.Ledger()
    result = application.execute(scripted_chat(ledger), ledger, folder / "clean/.runproof", 2)
    yield from ({**c, "name": f"application: {c['name']}"} for c in application.verify(result, ledger))
    paths = [result["traces"][p] for p in "AC"]
    code, shown = application.cli("compare", *paths, "--require-complete", "--max-new-failures", "0")
    cases = {r["key"]["case_id"] for r in shown["quality"]["regressions"]}
    yield check(
        "application: the corrupted policy fails on two cases",
        code == 1 and cases == set(application.CORRUPTED),
        str(sorted(cases)),
    )
