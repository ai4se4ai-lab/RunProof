"""Summaries of one group of runs. Unknown values stay None and carry their coverage."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from ..domain.records import RunRecord
from ..domain.results import Measurement, OperationStats
from .pricing import Cost, PriceTable, billable_calls, call_cost, combine
from .stats import nearest_rank

SMALL_SAMPLE = 20
ROOT_KIND = "run"


@dataclass(frozen=True, slots=True)
class Observation:
    """A timed operation: either a span or the root of a run."""

    run: RunRecord
    span_id: str | None
    name: str
    kind: str
    status: str
    duration_ns: int
    error_class: str | None


def observations(runs: Sequence[RunRecord]) -> dict[tuple[str, str], list[Observation]]:
    groups: dict[tuple[str, str], list[Observation]] = defaultdict(list)
    for run in runs:
        groups[(ROOT_KIND, run.name)].append(
            Observation(run, None, run.name, ROOT_KIND, run.status, run.duration_ns, run.error_class)
        )
        for s in run.spans:
            groups[(s.kind, s.name)].append(
                Observation(run, s.span_id, s.name, s.kind, s.status, s.duration_ns, s.error_class)
            )
    return groups


def operation_stats(runs: Sequence[RunRecord]) -> tuple[OperationStats, ...]:
    rows = []
    for (kind, name), items in observations(runs).items():
        durations = [o.duration_ns for o in items if o.status != "incomplete"]
        rows.append(
            OperationStats(
                name=name,
                kind=kind,
                calls=len(items),
                errors=sum(o.status == "error" for o in items),
                cancelled=sum(o.status == "cancelled" for o in items),
                median_ns=nearest_rank(durations, 50),
                p95_ns=nearest_rank(durations, 95),
                cumulative_ns=sum(durations),
            )
        )
    return tuple(sorted(rows, key=lambda r: (r.kind != ROOT_KIND, -r.cumulative_ns, r.kind, r.name)))


def total_cost(runs: Sequence[RunRecord], table: PriceTable | None, *, reprice: bool = False) -> Cost:
    return combine(call_cost(s.model, table, reprice=reprice) for run in runs for s in billable_calls(run) if s.model)


def token_total(runs: Sequence[RunRecord], field: str) -> tuple[int | None, int, int]:
    """Sum of one counter, the calls that reported it, and all calls. None unless every call reported it."""
    values = [getattr(s.model, field) for run in runs for s in billable_calls(run)]
    known = [v for v in values if v is not None]
    complete = bool(values) and len(known) == len(values) and not any(r.truncated for r in runs)
    return (sum(known) if complete else None), len(known), len(values)


def summarize(runs: Sequence[RunRecord], table: PriceTable | None, *, reprice: bool = False) -> tuple[Measurement, ...]:
    count = len(runs)
    evaluated = [r.quality.passed for r in runs if r.quality is not None]
    durations = [r.duration_ns for r in runs if r.status != "incomplete"]
    small = f"small sample (n={len(durations)})" if 0 < len(durations) < SMALL_SAMPLE else None

    def status(name: str, label: str, value: str) -> Measurement:
        return Measurement(name, label, sum(r.status == value for r in runs), "runs", total=count)

    def tokens(name: str, label: str, field: str) -> Measurement:
        total, known, calls = token_total(runs, field)
        note = None if total is not None else ("no model calls recorded" if not calls else "some calls lack usage")
        return Measurement(name, label, total, "tokens", known=known, total=calls, note=note)

    cost = total_cost(runs, table, reprice=reprice)
    if any(r.truncated for r in runs) and cost.amount is not None:
        cost = Cost(
            None, cost.currency, cost.basis, cost.known_calls, cost.total_calls, cost.partial, ("truncated_record",)
        )
    cost_note = None
    if cost.amount is None:
        cost_note = ", ".join(cost.reasons)
        if cost.partial is not None:
            cost_note += f"; partial subtotal {cost.partial.normalize():f} {cost.currency}"
    return (
        status("completed", "Completed without raising", "ok"),
        status("errors", "Raised an error", "error"),
        status("cancelled", "Cancelled", "cancelled"),
        Measurement(
            "quality_passed",
            "Passed the quality check",
            sum(evaluated) if evaluated else None,
            "runs",
            known=len(evaluated),
            total=count,
            note=None if evaluated else "no quality outcomes recorded",
        ),
        Measurement("tool_calls", "Tool calls", sum(s.kind == "tool" for r in runs for s in r.spans), "calls"),
        Measurement("model_calls", "Model calls", sum(len(billable_calls(r)) for r in runs), "calls"),
        tokens("input_tokens", "Input tokens", "input_tokens"),
        tokens("output_tokens", "Output tokens", "output_tokens"),
        Measurement(
            "cost",
            "Cost",
            cost.amount,
            cost.currency or "currency",
            basis=cost.basis,
            known=cost.known_calls,
            total=cost.total_calls,
            note=cost_note,
        ),
        Measurement(
            "wall_median",
            "Run time, median",
            nearest_rank(durations, 50),
            "ns",
            known=len(durations),
            total=count,
            note=small,
        ),
        Measurement(
            "wall_p95",
            "Run time, p95",
            nearest_rank(durations, 95),
            "ns",
            known=len(durations),
            total=count,
            note=small,
        ),
    )
