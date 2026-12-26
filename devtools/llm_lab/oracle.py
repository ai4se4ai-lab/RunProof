"""Reference calculations written without RunProof, straight from the JSON lines.

This module must not import runproof. A test enforces that.
"""

from __future__ import annotations

import json
from collections import Counter
from fractions import Fraction
from pathlib import Path
from typing import Any


def read(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def totals(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Physical totals. Cost is None unless every model call has a recorded charge."""
    spans = [s for r in runs for s in r["spans"]]
    models = [s["model"] for s in spans if s["kind"] == "model"]

    def counter(name: str) -> int | None:
        values = [m[name] for m in models]
        return None if not values or None in values else sum(values)

    charges = [m["charge"] for m in models]
    return {
        "runs": len(runs),
        "tool_calls": sum(s["kind"] == "tool" for s in spans),
        "model_calls": len(models),
        "input_tokens": counter("input_tokens"),
        "output_tokens": counter("output_tokens"),
        "cost": None if not charges or None in charges else sum(map(Fraction, charges), Fraction(0)),
        "passed": sum(bool(r["quality"] and r["quality"]["passed"]) for r in runs),
        "evaluated": sum(r["quality"] is not None for r in runs),
    }


def pair(before: list[dict[str, Any]], after: list[dict[str, Any]]) -> dict[str, Any]:
    """The default decision: every case matched and evaluated, and none newly failing."""
    left = {(r["project"], r["case_id"], r["repetition_id"]): r for r in before}
    right = {(r["project"], r["case_id"], r["repetition_id"]): r for r in after}
    shared = sorted(left.keys() & right.keys(), key=str)
    a, b = totals([left[k] for k in shared]), totals([right[k] for k in shared])
    evaluated = all(left[k]["quality"] and right[k]["quality"] for k in shared)
    regressions = [
        k[1]
        for k in shared
        if left[k]["quality"] and right[k]["quality"] and left[k]["quality"]["passed"]
        and not right[k]["quality"]["passed"]
    ]  # fmt: skip
    complete = bool(shared) and evaluated and len(shared) == len(left) == len(right)
    decision = "insufficient_evidence" if not complete else ("fail" if regressions else "pass")
    saving = None
    if a["cost"] and b["cost"] is not None:
        saving = float((a["cost"] - b["cost"]) / a["cost"] * 100)
    return {
        "decision": decision, "matched": len(shared), "regressions": sorted(set(regressions)), "baseline": a,
        "candidate": b, "cost_reduction_percent": saving,
        "input_reduction_percent": _percent(a["input_tokens"], b["input_tokens"]),
        "tool_call_reduction_percent": _percent(a["tool_calls"], b["tool_calls"]),
    }  # fmt: skip


def _percent(before: int | None, after: int | None) -> float | None:
    return None if not before or after is None else float(Fraction(before - after, before) * 100)


def repeated_reads(runs: list[dict[str, Any]]) -> dict[str, tuple[int, int]]:
    """Operation name to (affected runs, extra calls)."""
    affected: Counter[str] = Counter()
    extra: Counter[str] = Counter()
    for run in runs:
        seen = Counter(
            (s["name"], s["tool"]["operation"])
            for s in run["spans"]
            if s["kind"] == "tool" and s["tool"]["read_only"] and s["tool"]["operation"] is not None
            and s["tool"]["retry_group"] is None and s["status"] == "ok"
        )  # fmt: skip
        names = {name for (name, _), count in seen.items() if count > 1}
        for name in names:
            affected[name] += 1
            extra[name] += sum(c - 1 for (n, _), c in seen.items() if n == name)
    return {name: (affected[name], extra[name]) for name in affected}


def retries(runs: list[dict[str, Any]], minimum: int = 3) -> dict[str, tuple[int, int]]:
    """Operation name to (groups with at least ``minimum`` attempts, attempts in them)."""
    result: dict[str, tuple[int, int]] = {}
    groups = Counter(
        (r["run_id"], s["name"], s["tool"]["retry_group"])
        for r in runs
        for s in r["spans"]
        if s["kind"] == "tool" and s["tool"]["retry_group"] is not None
    )
    for (_, name, _), attempts in groups.items():
        if attempts >= minimum:
            count, total = result.get(name, (0, 0))
            result[name] = (count + 1, total + attempts)
    return result


def nearest_rank_p95(values: list[int]) -> int:
    ordered = sorted(values)
    rank = -(-95 * len(ordered) // 100)
    return ordered[rank - 1]
