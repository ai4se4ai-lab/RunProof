"""What a run did, as a small set of names. Nothing here depends on arguments, results or prompts."""

from __future__ import annotations

import itertools
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ..domain.records import RunRecord

REFUSED = "refused"


def behavior_of(calls: Sequence[tuple[str, str]], error: str | None = None) -> tuple[str, ...]:
    """Tools used, tool failures, steps from one tool to the next, and how the run ended.

    ``calls`` holds each tool name with ``ok``, ``error`` or ``refused``. Immediate repeats count as one step, because
    an agent that reads twice does the same work as one that reads once.
    """
    names = [name for name, _ in calls]
    found = {f"tool:{name}" for name in names}
    found |= {f"tool:{name}!{status}" for name, status in calls if status != "ok"}
    found |= {f"step:{a}>{b}" for a, b in itertools.pairwise(names) if a != b}
    if not names:
        found.add("no-tool")
    if error:
        found.add(f"end:{error}")
    return tuple(sorted(found))


def run_behavior(run: RunRecord) -> tuple[str, ...]:
    spans = sorted((s for s in run.spans if s.kind == "tool"), key=lambda s: s.start_offset_ns)
    calls = [(s.name, "ok" if s.status == "ok" else "error") for s in spans]
    return behavior_of(calls, None if run.status == "ok" else run.error_class or run.status)


@dataclass(frozen=True, slots=True)
class Gap:
    """Behavior of real runs that no case shows, with one run to look at."""

    behavior: str
    runs: int
    share: float
    example_run_id: str


def find_gaps(field_runs: Iterable[RunRecord], covered: Iterable[str], *, min_runs: int = 1) -> tuple[Gap, ...]:
    """List uncovered behavior, most frequent first."""
    known = set(covered)
    seen: Counter[str] = Counter()
    example: dict[str, str] = {}
    total = 0
    for run in field_runs:
        total += 1
        for name in run_behavior(run):
            if name not in known:
                seen[name] += 1
                example.setdefault(name, run.run_id)
    rows = [Gap(name, n, n / total, example[name]) for name, n in seen.items() if n >= min_runs]
    return tuple(sorted(rows, key=lambda g: (-g.runs, g.behavior)))
