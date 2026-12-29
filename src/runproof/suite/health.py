"""Find cases that are broken, stale, missing or redundant. Findings never change a case."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from ..domain.records import RunRecord
from .behavior import find_gaps, run_behavior
from .mutation import SuiteStrength
from .register import Register, _day

Kind = Literal["breaking", "stale", "missing", "redundant"]

ADVICE = {
    "broken": "Decide whether the agent or the expected answer is wrong. Fix one of them.",
    "flaky": "Record it several times. Make the check less strict only if several answers are right.",
    "drifted": "Check that the case still tests what it was written for, then approve it again.",
    "edited": "Review the change and approve it again.",
    "overdue": "Check the expected answer against today's rules, then approve it again.",
    "not_run": "Run it, or retire it with a reason.",
    "unregistered": "Add it to the register, or stop running it.",
    "untested_tool": "Add a case that needs this tool, or remove the tool.",
    "unprobed_guard": "Add a case that tries to do what the permission check forbids.",
    "gap": "Look at the example run and add a case like it, with sanitized inputs.",
    "redundant": "Keep it unless running it is expensive. If you retire it, give a reason.",
}


@dataclass(frozen=True, slots=True)
class HealthFinding:
    code: str
    kind: Kind
    subject: str  # a case ID, a tool name or a behavior
    detail: str

    @property
    def advice(self) -> str:
        return ADVICE[self.code]


def check_health(
    register: Register,
    runs: Sequence[RunRecord] | None = None,
    *,
    field_runs: Iterable[RunRecord] | None = None,
    strength: SuiteStrength | None = None,
    today: date | None = None,
    max_age_days: int | None = None,
    min_gap_runs: int = 1,
) -> tuple[HealthFinding, ...]:
    """Check the register, and the recorded results of the current version if ``runs`` is given."""
    found: list[HealthFinding] = []

    def add(code: str, kind: Kind, subject: str, detail: str) -> None:
        found.append(HealthFinding(code, kind, subject, detail))

    active = register.active
    for case in active:
        if case.edited:
            add("edited", "stale", case.case_id, "content changed after the review")
        if today is not None and max_age_days is not None and case.reviewed_on:
            age = (today - _day(case.reviewed_on)).days
            if age > max_age_days:
                add("overdue", "stale", case.case_id, f"reviewed {age} days ago, limit {max_age_days}")

    covered: set[str] = {b for c in active for b in c.behavior or ()}
    if strength is not None:
        covered |= {b for c in strength.cases for b in c.behavior}
    if runs is not None:
        by_case: dict[str, list[RunRecord]] = {}
        for run in runs:
            if run.case_id is not None:
                by_case.setdefault(run.case_id, []).append(run)
        for case in active:
            results = by_case.get(case.case_id, [])
            judged = [r.quality.passed for r in results if r.quality is not None and r.complete]
            if not judged:
                add("not_run", "missing", case.case_id, "no evaluated run")
                continue
            if not any(judged):
                add("broken", "breaking", case.case_id, f"failed in {len(judged)} of {len(judged)} runs")
            elif not all(judged):
                add("flaky", "breaking", case.case_id, f"failed in {judged.count(False)} of {len(judged)} runs")
            shown = {b for r in results for b in run_behavior(r)}
            covered |= shown
            # A trace cannot tell a refusal from another failure, so both are compared as a failure.
            approved = {b.replace("!refused", "!error") for b in case.behavior or ()}
            if case.behavior is not None and all(judged) and shown != approved:
                add("drifted", "stale", case.case_id, _difference(approved, shown))
        listed = {c.case_id for c in active}
        for case_id in sorted(set(by_case) - listed):
            add("unregistered", "missing", case_id, "has runs but is not an active case")

    used = {b[5:].partition("!")[0] for b in covered if b.startswith("tool:")}
    if covered:
        for tool in register.tools:
            if tool not in used:
                add("untested_tool", "missing", tool, "no active case uses it")
    probed = {p for c in active for p in c.probes}
    for tool in register.guarded:
        if tool not in probed:
            add("unprobed_guard", "missing", tool, "no active case tries to pass its permission check")
    if field_runs is not None:
        same = {b.replace("!refused", "!error") for b in covered}
        for gap in find_gaps(field_runs, same, min_runs=min_gap_runs):
            add("gap", "missing", gap.behavior, f"{gap.runs} runs ({gap.share:.1%}), example {gap.example_run_id}")
    if strength is not None:
        _redundant(register, strength, add)
    return tuple(found)


def _difference(old: set[str], new: set[str]) -> str:
    parts = [f"no longer {b}" for b in sorted(old - new)] + [f"now {b}" for b in sorted(new - old)]
    return ", ".join(parts[:3]) + (f" and {len(parts) - 3} more" if len(parts) > 3 else "")


def _redundant(register: Register, strength: SuiteStrength, add: object) -> None:
    """A case is redundant if one remaining case catches the same faults and shows the same behavior."""
    assert callable(add)  # noqa: S101
    value: dict[str, set[str]] = {c.case_id: {f"b:{b}" for b in c.behavior} for c in strength.cases}
    for mutant in strength.mutants:
        for case_id in mutant.caught_by:
            value[case_id].add(f"m:{mutant.mutant_id}")
    kept = [c for c in register.active if c.case_id in value]
    for case in reversed(list(kept)):  # newer cases are questioned first
        if case.origin == "incident" or case.probes:
            continue
        twin = next((o for o in kept if o is not case and value[case.case_id] <= value[o.case_id]), None)
        if twin is not None:
            kept.remove(case)
            add("redundant", "redundant", case.case_id, f"{twin.case_id} covers the same faults and behavior")
