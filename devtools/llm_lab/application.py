"""A real model-backed support agent under three policies, measured by RunProof and by an independent ledger.

A  reads the order twice and sends its record twice
B  reads the order once and sends one copy
C  works like B, then corrupts two known answers after generation (negative control)
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from mcp import Client, StdioServerParameters

from runproof import RunProof, current_run

from . import oracle
from .backend import ProviderError, Reply

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures/llm/support_cases.json"
POLICIES = {"A": "repeated-read", "B": "single-read", "C": "corrupted"}
CORRUPTED = ("case-003", "case-014")
STATUSES = ["delivered", "cancelled", "in_transit", "not_found"]
ANSWER = {
    "type": "object",
    "properties": {
        "tenant": {"type": "string"},
        "order_id": {"type": "string"},
        "status": {"type": "string", "enum": STATUSES},
    },
    "required": ["tenant", "order_id", "status"],
}


def load_cases() -> list[dict[str, Any]]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


class Ledger:
    """Provider counters and tool calls, written down outside RunProof."""

    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []
        self.key: tuple[str, str, int] | None = None

    def response(self, raw: dict[str, Any]) -> None:
        """Called by the HTTP client with the undecoded provider response."""
        names = (
            "prompt_eval_count",
            "eval_count",
            "total_duration",
            "load_duration",
            "prompt_eval_duration",
            "eval_duration",
        )
        self.rows.append({"kind": "model", "key": self.key, **{n: raw.get(n) for n in names}})

    def tool(self, name: str, tenant: str, order_id: str) -> None:
        self.rows.append({"kind": "tool", "key": self.key, "name": name, "input": [tenant, order_id]})

    def of(self, kind: str, key: tuple[str, str, int]) -> list[dict[str, Any]]:
        return [r for r in self.rows if r["kind"] == kind and r["key"] == key]


def is_correct(case: dict[str, Any], text: str) -> bool:
    """The oracle. Expected values come from the frozen fixture; malformed answers are wrong."""
    try:
        data = json.loads(text)
        fields = {k: str(data[k]).strip().lower() for k in ("tenant", "order_id", "status")}
    except (ValueError, KeyError, TypeError):
        return False
    return fields == {
        "tenant": case["tenant"].lower(), "order_id": case["order_id"].lower(), "status": case["expected"],
    }  # fmt: skip


def answer(case: dict[str, Any], policy: str, chat: Callable[..., Reply], ledger: Ledger) -> str:
    """The application. It is the same code with tracing on, off or disabled."""
    status = "not_found"
    for _ in range(2 if policy == "A" else 1):
        with current_run().tool("lookup_order", read_only=True, operation_key=(case["tenant"], case["order_id"])):
            ledger.tool("lookup_order", case["tenant"], case["order_id"])
            status = case["record"] or "not_found"
    record = f"Order record: tenant={case['tenant']} order_id={case['order_id']} status={status}"
    prompt = "\n".join(
        [
            f"Report the status of order {case['order_id']} for tenant {case['tenant']}. Copy the values exactly.",
            *[record] * (2 if policy == "A" else 1),
        ]
    )
    with current_run().model("local-model", provider="ollama", operation="write_answer") as call:
        reply = chat([{"role": "user", "content": prompt}], schema=ANSWER)
        call.usage(
            input_tokens=reply.counters.get("prompt_eval_count"),
            output_tokens=reply.counters.get("eval_count"),
            source="provider",
        )
    text = reply.content
    if policy == "C" and case["case_id"] in CORRUPTED:
        wrong = "cancelled" if case["expected"] != "cancelled" else "delivered"
        text = json.dumps({"tenant": case["tenant"], "order_id": case["order_id"], "status": wrong})
    return text


def execute(chat: Callable[..., Reply], ledger: Ledger, folder: Path, repetitions: int) -> dict[str, Any]:
    """Run every case under every policy. Order alternates, so that drift does not favor one policy."""
    folder.mkdir(parents=True, exist_ok=True)
    traces = {p: folder / f"{name}.jsonl" for p, name in POLICIES.items()}
    clients = {p: RunProof("support-lab", path=path, strict=True) for p, path in traces.items()}
    rows = []
    for repetition in range(1, repetitions + 1):
        for index, case in enumerate(load_cases()):
            order = "ABC" if (index + repetition) % 2 else "BAC"
            for policy in order:
                ledger.key = (policy, case["case_id"], repetition)
                started, error, text = time.monotonic(), None, None
                try:
                    with clients[policy].run(
                        name="answer", case_id=case["case_id"], variant=POLICIES[policy], repetition_id=str(repetition)
                    ) as run:
                        text = answer(case, policy, chat, ledger)
                        run.evaluate(passed=is_correct(case, text), evaluator="support-fixture")
                except ProviderError as exc:
                    error = exc.code
                rows.append(
                    {
                        "policy": policy, "case_id": case["case_id"], "repetition": repetition,
                        "correct": None if text is None else is_correct(case, text), "error": error,
                        "seconds": round(time.monotonic() - started, 3),
                    }
                )  # fmt: skip
    for client in clients.values():
        client.close()
    return {"rows": rows, "traces": traces}


def cli(*args: str) -> tuple[int, Any]:
    process = subprocess.run(
        [sys.executable, "-I", "-m", "runproof", *map(str, args), "--format", "json"],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    return process.returncode, json.loads(process.stdout) if process.stdout else None


async def over_mcp(project: Path, pairs: list[tuple[str, str]]) -> dict[Any, dict[str, Any]]:
    """Analyze every dataset and compare the named pairs through the installed server."""
    server = StdioServerParameters(
        command=sys.executable, env={"PATH": "/usr/bin:/bin"},
        args=["-I", "-m", "runproof", "mcp", "serve", "--stdio", "--project-root", str(project), "--expose-labels"],
    )  # fmt: skip
    async with Client(server) as client:

        async def call(name: str, **arguments: Any) -> dict[str, Any]:
            return (await client.call_tool(f"runproof_{name}", arguments)).structured_content

        found = await call("discover")
        handles = {d["variant"]: d["dataset"] for d in found["data"]["datasets"]}
        results: dict[Any, dict[str, Any]] = {v: await call("analyze", dataset=h) for v, h in handles.items()}
        for before, after in pairs:
            results[before, after] = await call("compare", baseline=handles[before], candidate=handles[after])
    return results


def verify(result: dict[str, Any], ledger: Ledger) -> list[dict[str, Any]]:
    """Compare the ledger with stored spans, then independent totals and decisions with the CLI and MCP."""
    checks: list[dict[str, Any]] = []

    def check(name: str, passed: bool, detail: str = "") -> None:
        checks.append({"name": name, "passed": bool(passed), "detail": detail})

    records = {p: oracle.read(path) for p, path in result["traces"].items()}
    pairs = [(POLICIES[a], POLICIES[b]) for a, b in (("A", "B"), ("A", "C"), ("B", "C"))]
    served = asyncio.run(over_mcp(result["traces"]["A"].parent.parent, pairs))
    for policy, runs in records.items():
        differences = 0
        for run in runs:
            key = (policy, run["case_id"], int(run["repetition_id"]))
            models = [s["model"] for s in run["spans"] if s["kind"] == "model"]
            stored = [(m["input_tokens"], m["output_tokens"]) for m in models]
            seen = [(r["prompt_eval_count"], r["eval_count"]) for r in ledger.of("model", key)]
            tools = sum(s["kind"] == "tool" for s in run["spans"])
            answered = run["status"] == "ok"
            differences += (answered and stored != seen) or tools != len(ledger.of("tool", key))
        check(
            f"policy {policy}: spans equal the HTTP ledger", not differences, f"{len(runs)} runs, {differences} differ"
        )
        totals = oracle.totals(runs)
        _, report = cli("report", "--input", result["traces"][policy])
        shown = {m["name"]: m["value"] for m in report["metrics"]}
        expected = {
            "tool_calls": totals["tool_calls"], "model_calls": totals["model_calls"],
            "input_tokens": totals["input_tokens"], "output_tokens": totals["output_tokens"],
            "quality_passed": totals["passed"],
        }  # fmt: skip
        wrong = {k: (v, shown.get(k)) for k, v in expected.items() if shown.get(k) != v}
        check(f"policy {policy}: CLI totals equal the reference", not wrong, json.dumps(wrong or expected))
        listed = {m["name"]: m["value"] for m in served[POLICIES[policy]]["metrics"]}
        wrong = {k: (v, listed[k]) for k, v in expected.items() if k in listed and listed[k] != v}
        check(
            f"policy {policy}: MCP totals equal the reference",
            not wrong and "input_tokens" in listed,
            json.dumps(wrong),
        )
        check(f"policy {policy}: cost stays unknown without prices", shown.get("cost") is None)
    exit_codes = {"pass": 0, "fail": 1, "insufficient_evidence": 3}
    for before, after in (("A", "B"), ("A", "C"), ("B", "C")):
        reference = oracle.pair(records[before], records[after])
        paths = result["traces"][before], result["traces"][after]
        code, compared = cli("compare", *paths, "--require-complete", "--max-new-failures", "0")
        same = compared["decision"] == reference["decision"] and code == exit_codes[reference["decision"]]
        regressions = (
            sorted({r["key"]["case_id"] for r in compared["quality"]["regressions"]}) if compared["quality"] else []
        )
        check(
            f"{before} to {after}: decision and regressions equal the reference",
            same and regressions == reference["regressions"],
            f"{compared['decision']}, newly failing: {', '.join(regressions) or 'none'}",
        )
        reply = served[POLICIES[before], POLICIES[after]]
        check(f"{before} to {after}: MCP decision equals the reference", reply["decision"] == reference["decision"])
        code, _ = cli("compare", *paths, "--min-cost-reduction", "0.1")
        check(f"{before} to {after}: a cost gate without prices exits 3", code == 3, f"exit {code}")
    return checks


def measurements(result: dict[str, Any], ledger: Ledger) -> dict[str, Any]:
    """Observed counters and timings per policy, from the ledger only."""
    summary = {}
    for policy in POLICIES:
        rows = [r for r in result["rows"] if r["policy"] == policy]
        models = [r for r in ledger.rows if r["kind"] == "model" and r["key"][0] == policy]
        durations = sorted(r["total_duration"] / 1e6 for r in models if r["total_duration"] is not None)
        summary[policy] = {
            "policy": POLICIES[policy],
            "attempts": len(rows),
            "correct": sum(r["correct"] is True for r in rows),
            "provider_failures": sum(r["error"] is not None for r in rows),
            "tool_calls": sum(r["kind"] == "tool" and r["key"][0] == policy for r in ledger.rows),
            "input_tokens": sum(r["prompt_eval_count"] or 0 for r in models),
            "output_tokens": sum(r["eval_count"] or 0 for r in models),
            "missing_counters": sum(r["prompt_eval_count"] is None or r["eval_count"] is None for r in models),
            "median_request_ms": round(durations[len(durations) // 2], 1) if durations else None,
            "cost": "unknown",
        }
    return summary
