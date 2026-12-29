"""Five everyday changes to a small support agent, recorded with RunProof for the website.

The agent, its cases and its model are invented and scripted, so the runs are repeatable. RunProof's
decisions, counts and findings are real output. capture.py calls `record` and keeps the results.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from runproof import RunProof, RunProofConfig

CASES = [f"case-{n:03d}" for n in range(1, 13)]
PRICES = {
    "schema_version": "1.0", "table_id": "website-example", "currency": "USD", "effective_date": "2026-01-01",
    "unit": "per_million_tokens", "synthetic": True,
    "rates": [
        {"model": "scripted-large", "input": "3.00", "output": "12.00"},
        {"model": "scripted-small", "input": "0.60", "output": "2.40"},
    ],
}  # fmt: skip

# One version of the agent: how often it reads the order, its model, its input size for case n, the
# cases it answers wrongly, and the cases that never ran.
Version = dict[str, Any]


def version(
    reads: int = 1,
    model: str = "scripted-large",
    tokens: Callable[[int], int] = lambda n: 600 + 10 * n,
    wrong: tuple[int, ...] = (),
    missing: tuple[int, ...] = (),
) -> Version:
    return {"reads": reads, "model": model, "tokens": tokens, "wrong": wrong, "missing": missing}


SCENARIOS: dict[str, tuple[Version, Version]] = {
    "read": (version(reads=2, tokens=lambda n: 820 + 10 * n), version()),
    "model": (version(), version(model="scripted-small", wrong=(4, 9, 11))),
    "prompt": (version(tokens=lambda n: 1100 + 10 * n), version(wrong=(7,))),
    # Every sixth case is a long conversation whose whole history is sent again.
    "history": (version(tokens=lambda n: 4200 if n % 6 == 0 else 600 + 10 * n), version()),
    "partial": (version(reads=2, tokens=lambda n: 820 + 10 * n), version(missing=(10, 11, 12))),
}


def play(path: Path, name: str, agent: Version) -> None:
    config = RunProofConfig(project="support", path=path, synthetic=True)
    with RunProof(config=config) as client:
        for number, case in enumerate(CASES, 1):
            if number in agent["missing"]:
                continue
            with client.run(name="answer", case_id=case, variant=name) as run:
                for _ in range(agent["reads"]):
                    with run.tool("get_order", read_only=True, operation_key=case):
                        pass
                with run.model(agent["model"], operation="write_reply") as call:
                    call.usage(input_tokens=agent["tokens"](number), output_tokens=80, source="synthetic")
                run.evaluate(passed=number not in agent["wrong"])


def record(folder: Path, runproof: Callable[..., tuple[str, int]]) -> dict[str, Any]:
    """Play every scenario and let the RunProof command line judge it."""
    found: dict[str, Any] = {}
    for key, versions in SCENARIOS.items():
        cwd = folder / key
        cwd.mkdir(parents=True)
        (cwd / "prices.json").write_text(json.dumps(PRICES), encoding="utf-8")
        for name, agent in zip(("baseline", "candidate"), versions, strict=True):
            play(cwd / f"{name}.jsonl", name, agent)
        prices = ("--prices", "prices.json", "--format", "json")
        report = json.loads(runproof("report", "--input", "baseline.jsonl", *prices, cwd=cwd)[0])
        gates = ("--require-complete", "--max-new-failures", "0")
        text, code = runproof("compare", "baseline.jsonl", "candidate.jsonl", *gates, *prices, cwd=cwd)
        found[key] = {"exit": code, "report": report, "compare": json.loads(text)}
    return found
