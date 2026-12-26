"""Diagnostic rules D001-D007.

Each rule is a function from a ``Context`` to findings. To add one, write the function, append it to
``RULES`` and test its boundary and one false positive. See docs/diagnostics.md.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, fields
from decimal import Decimal

from ..domain.records import RunRecord, SpanRecord, clean_currency, clean_money
from ..domain.results import SEVERITY_ORDER, EvidenceRef, Finding, Measurement
from ..errors import ConfigurationError
from .aggregate import observations
from .pricing import PriceTable, billable_calls, call_cost, run_cost
from .stats import median, nearest_rank

MAX_EXAMPLES = 3
MAX_EXAMPLE_SPANS = 5


@dataclass(frozen=True, slots=True)
class Thresholds:
    """Documented defaults for every rule. ``run_budget`` is None until you set it."""

    repeated_read_min_calls: int = 2
    retry_min_attempts: int = 3
    failure_min_calls: int = 10
    failure_min_rate: float = 0.20
    slow_min_observations: int = 20
    slow_p95_seconds: float = 2.0
    growth_min_calls: int = 10
    growth_factor: float = 2.0
    run_budget: Decimal | None = None
    budget_currency: str = "USD"

    def __post_init__(self) -> None:
        minimums = {
            "repeated_read_min_calls": 2,
            "retry_min_attempts": 2,
            "failure_min_calls": 1,
            "slow_min_observations": 1,
            "growth_min_calls": 2,
        }
        for field in fields(self):
            value = getattr(self, field.name)
            if field.name in minimums:
                low = minimums[field.name]
                if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= 1_000_000:
                    raise ConfigurationError(f"{field.name} must be an integer of at least {low}")
        for name, valid in (
            ("failure_min_rate", 0 < self.failure_min_rate <= 1),
            ("slow_p95_seconds", 0 < self.slow_p95_seconds <= 86_400),
            ("growth_factor", 1 < self.growth_factor <= 1_000),
        ):
            if not valid:
                raise ConfigurationError(f"{name} is out of range")
        try:
            if self.run_budget is not None:
                clean_money(self.run_budget, "run_budget")
            clean_currency(self.budget_currency, "budget_currency")
        except ValueError as exc:
            raise ConfigurationError(str(exc)) from None


@dataclass(frozen=True, slots=True)
class Context:
    runs: Sequence[RunRecord]
    prices: PriceTable | None
    thresholds: Thresholds
    reprice: bool = False


Rule = Callable[[Context], list[Finding]]


def _refs(items: Sequence[tuple[RunRecord, Sequence[SpanRecord]]]) -> tuple[EvidenceRef, ...]:
    return tuple(
        EvidenceRef(run.run_id, tuple(s.span_id for s in spans[:MAX_EXAMPLE_SPANS]))
        for run, spans in items[:MAX_EXAMPLES]
    )


def plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def repeated_reads(ctx: Context) -> list[Finding]:
    """D001: the same declared read succeeded more than once in one run, outside retry groups."""
    hits: dict[str, list[tuple[RunRecord, list[SpanRecord]]]] = defaultdict(list)
    users: Counter[str] = Counter()
    for run in ctx.runs:
        groups: dict[tuple[str, int], list[SpanRecord]] = defaultdict(list)
        for s in run.spans:
            if (
                s.tool
                and s.tool.read_only
                and s.tool.operation is not None
                and s.tool.retry_group is None
                and s.status == "ok"
            ):
                groups[(s.name, s.tool.operation)].append(s)
        users.update({name for name, _ in groups})
        repeated: dict[str, list[SpanRecord]] = defaultdict(list)
        for (name, _), spans in groups.items():
            if len(spans) >= ctx.thresholds.repeated_read_min_calls:
                repeated[name] += spans[1:]
        for name, extra in repeated.items():
            hits[name].append((run, extra))
    findings = []
    for name, items in hits.items():
        extra_calls = sum(len(spans) for _, spans in items)
        duration = sum(s.duration_ns for _, spans in items for s in spans)
        findings.append(
            Finding(
                rule_id="D001",
                rule_version=1,
                title="Repeated read",
                severity="medium",
                evidence_strength="strong",
                operation=name,
                summary=f"{name} repeated an identical read in {len(items)} of {users[name]} runs that use it, "
                f"for {plural(extra_calls, 'extra call')}.",
                affected=len(items),
                denominator=users[name],
                denominator_label="runs using this operation",
                measurements=(
                    Measurement("extra_calls", "Extra calls", extra_calls, "calls"),
                    Measurement("extra_duration", "Cumulative time in extra calls", duration, "ns"),
                ),
                examples=_refs(items),
                limitation="A repeated read is not proof of waste. The second read may be needed if the data can "
                "change during a run.",
                suggested_change="Hypothesis: reuse the first result within the same run, only if freshness, tenant "
                "and authorization rules allow it. Never share it across runs.",
                verification="Rerun the same cases and compare the traces with --max-new-failures 0.",
            )
        )
    return findings


def retry_pressure(ctx: Context) -> list[Finding]:
    """D002: an explicit retry group needed at least ``retry_min_attempts`` attempts."""
    hits: dict[str, list[tuple[RunRecord, list[SpanRecord]]]] = defaultdict(list)
    groups_seen: Counter[str] = Counter()
    for run in ctx.runs:
        groups: dict[tuple[str, int], list[SpanRecord]] = defaultdict(list)
        for s in run.spans:
            if s.tool and s.tool.retry_group is not None:
                groups[(s.name, s.tool.retry_group)].append(s)
        for (name, _), spans in groups.items():
            groups_seen[name] += 1
            if len(spans) >= ctx.thresholds.retry_min_attempts:
                hits[name].append((run, spans))
    findings = []
    for name, items in hits.items():
        recovered = sum(spans[-1].status == "ok" for _, spans in items)
        attempts = sum(len(spans) for _, spans in items)
        writes = any(s.tool and not s.tool.read_only for _, spans in items for s in spans)
        findings.append(
            Finding(
                rule_id="D002",
                rule_version=1,
                title="Retry pressure",
                severity="medium",
                evidence_strength="strong",
                operation=name,
                summary=f"{name} needed {ctx.thresholds.retry_min_attempts} or more attempts in {len(items)} of "
                f"{groups_seen[name]} retry groups. {recovered} recovered and {len(items) - recovered} did not.",
                affected=len(items),
                denominator=groups_seen[name],
                denominator_label="retry groups",
                measurements=(
                    Measurement("attempts", "Attempts in affected groups", attempts, "calls"),
                    Measurement("recovered", "Groups that recovered", recovered, "groups", total=len(items)),
                    Measurement(
                        "exhausted", "Groups that never succeeded", len(items) - recovered, "groups", total=len(items)
                    ),
                ),
                examples=_refs(items),
                limitation="Attempt counts do not show why the calls failed. "
                + (
                    "Some attempts were not declared read-only, so replaying them may repeat side effects."
                    if writes
                    else "Errors are recorded by class name only."
                ),
                suggested_change="Inspect the transient cause, then cap attempts and add backoff. Do not retry writes "
                "automatically unless they are idempotent.",
                verification="Add a fixture that fails and recovers, then compare attempts and quality.",
            )
        )
    return findings


def frequent_failures(ctx: Context) -> list[Finding]:
    """D003: an operation fails often. Cancellations are reported but excluded from the rate."""
    findings = []
    for (_, name), items in observations(ctx.runs).items():
        finished = [o for o in items if o.status in ("ok", "error")]
        errors = [o for o in finished if o.status == "error"]
        if len(finished) < ctx.thresholds.failure_min_calls:
            continue
        if Decimal(len(errors)) < Decimal(str(ctx.thresholds.failure_min_rate)) * len(finished):
            continue
        cancelled = sum(o.status == "cancelled" for o in items)
        classes = Counter(o.error_class or "Unknown" for o in errors)
        listing = ", ".join(f"{k} x{v}" for k, v in sorted(classes.items(), key=lambda kv: (-kv[1], kv[0]))[:5])
        runs = {o.run.run_id for o in errors}
        findings.append(
            Finding(
                rule_id="D003",
                rule_version=1,
                title="Frequent failures",
                severity="high",
                evidence_strength="strong",
                operation=name,
                summary=f"{name} failed in {len(errors)} of {len(finished)} finished calls, across "
                f"{plural(len(runs), 'run')} ({listing}).",
                affected=len(errors),
                denominator=len(finished),
                denominator_label="finished calls",
                measurements=(
                    Measurement("error_rate", "Error rate", Decimal(len(errors)) / len(finished), "fraction"),
                    Measurement("affected_runs", "Runs with an error", len(runs), "runs"),
                    Measurement("cancelled", "Cancelled calls, excluded from the rate", cancelled, "calls"),
                ),
                examples=tuple(
                    EvidenceRef(o.run.run_id, () if o.span_id is None else (o.span_id,)) for o in errors[:MAX_EXAMPLES]
                ),
                limitation="An error in one call does not mean the final answer was wrong, and a call without errors "
                "does not mean it was right.",
                suggested_change="Reproduce the most common error class in a regression fixture before changing "
                "error handling.",
                verification="Rerun the fixture and compare error counts together with the quality check.",
            )
        )
    return findings


def slow_operations(ctx: Context) -> list[Finding]:
    """D004: p95 above the configured limit over enough complete observations."""
    findings = []
    limit = int(ctx.thresholds.slow_p95_seconds * 1_000_000_000)
    for (_, name), items in observations(ctx.runs).items():
        done = [o for o in items if o.status in ("ok", "error")]
        durations = [o.duration_ns for o in done]
        p95 = nearest_rank(durations, 95)
        if len(done) < ctx.thresholds.slow_min_observations or p95 is None or p95 <= limit:
            continue
        slow = sorted((o for o in done if o.duration_ns > limit), key=lambda o: (-o.duration_ns, o.run.run_id))
        findings.append(
            Finding(
                rule_id="D004",
                rule_version=1,
                title="Slow operation",
                severity="medium",
                evidence_strength="moderate",
                operation=name,
                summary=f"{name} has a p95 of {p95 / 1e9:.2f} s over {len(done)} calls, above the "
                f"{ctx.thresholds.slow_p95_seconds:g} s limit.",
                affected=len(slow),
                denominator=len(done),
                denominator_label="complete observations",
                measurements=(
                    Measurement("median", "Median", nearest_rank(durations, 50), "ns"),
                    Measurement("p95", "p95 (nearest rank)", p95, "ns"),
                ),
                examples=tuple(
                    EvidenceRef(o.run.run_id, () if o.span_id is None else (o.span_id,)) for o in slow[:MAX_EXAMPLES]
                ),
                limitation="Timings depend on the machine, load and network. Nested and parallel spans overlap, so "
                "span times do not add up to run time.",
                suggested_change="Inspect the slowest traces to find where time goes before changing any timeout.",
                verification="Repeat both versions under the same conditions and compare run time.",
            )
        )
    return findings


def input_growth(ctx: Context) -> list[Finding]:
    """D005: some calls of one operation and model use far more input than the cohort median."""
    cohorts: dict[tuple[str, str], list[tuple[RunRecord, SpanRecord, int]]] = defaultdict(list)
    for run in ctx.runs:
        for s in billable_calls(run):
            if s.model and s.model.input_tokens is not None and s.status == "ok":
                cohorts[(s.name, s.model.model)].append((run, s, s.model.input_tokens))
    findings = []
    for (name, model), items in cohorts.items():
        middle = median([tokens for _, _, tokens in items])
        if len(items) < ctx.thresholds.growth_min_calls or not middle:
            continue
        large = sorted(
            (i for i in items if i[2] > middle * ctx.thresholds.growth_factor), key=lambda i: (-i[2], i[0].run_id)
        )
        if not large:
            continue
        where = name if name == model else f"{name} on {model}"
        findings.append(
            Finding(
                rule_id="D005",
                rule_version=1,
                title="Input growth",
                severity="low",
                evidence_strength="moderate",
                operation=name,
                summary=f"{where} used more than {ctx.thresholds.growth_factor:g} times the median input in "
                f"{len(large)} of {len(items)} calls.",
                affected=len(large),
                denominator=len(items),
                denominator_label="comparable calls",
                measurements=(
                    Measurement("median_input", "Median input", middle, "tokens"),
                    Measurement("largest_input", "Largest input", large[0][2], "tokens"),
                ),
                examples=_refs([(run, [s]) for run, s, _ in large]),
                limitation="Token counts alone cannot show that content was duplicated. Some tasks need more context.",
                suggested_change="Inspect how context is assembled for the largest calls, for example unbounded history.",
                verification="Trim one source of context, rerun the same cases and compare tokens and quality.",
            )
        )
    return findings


def budget_overrun(ctx: Context) -> list[Finding]:
    """D006: a run costs more than the budget you set. Partial costs are never compared."""
    budget, currency = ctx.thresholds.run_budget, ctx.thresholds.budget_currency
    if budget is None:
        return []
    comparable = []
    for run in ctx.runs:
        cost = run_cost(run, ctx.prices, reprice=ctx.reprice)
        if cost.amount is not None and cost.currency == currency:
            comparable.append((run, cost.amount, cost.basis))
    over = sorted((c for c in comparable if c[1] > budget), key=lambda c: (-c[1], c[0].run_id))
    if not over:
        return []
    spans_by_cost = []
    for run, _, _ in over[:MAX_EXAMPLES]:
        priced = [
            (call_cost(s.model, ctx.prices, reprice=ctx.reprice).amount or Decimal(0), s)
            for s in billable_calls(run)
            if s.model
        ]
        spans_by_cost.append((run, [s for _, s in sorted(priced, key=lambda p: (-p[0], p[1].span_id))]))
    source = f"price table {ctx.prices.table_id}" if ctx.prices and over[0][2] != "observed" else "recorded charges"
    largest = spans_by_cost[0][1][0].name
    return [
        Finding(
            rule_id="D006",
            rule_version=1,
            title="Budget overrun",
            severity="high",
            evidence_strength="strong" if over[0][2] == "observed" else "moderate",
            operation=largest,
            summary=f"{len(over)} of {len(comparable)} fully priced runs exceed the budget of {budget} {currency}. "
            f"The largest charge comes from {largest}.",
            affected=len(over),
            denominator=len(comparable),
            denominator_label="runs with a complete cost",
            measurements=(
                Measurement("budget", "Budget per run", budget, currency),
                Measurement(
                    "highest", "Highest run cost", over[0][1], currency, basis=over[0][2], note=f"from {source}"
                ),
            ),
            examples=_refs(spans_by_cost),
            limitation=f"{len(ctx.runs) - len(comparable)} runs have no complete cost in {currency} and were not checked.",
            suggested_change="Test a cheaper model or smaller context for the largest charge, against an explicit "
            "quality check.",
            verification="Compare both versions with --max-new-failures 0 and --min-cost-reduction.",
        )
    ]


_RECIPES = {
    "quality": (
        "Quality",
        "Whether answers are correct is unknown.",
        "Call run.evaluate(passed=result == expected) with an independent expected answer.",
    ),
    "model_calls": (
        "Token usage and cost",
        "No model calls were recorded, so token usage and cost are unknown.",
        "Wrap the call: with current_run().model('model-name') as call: ... then call.usage(...).",
    ),
    "usage": (
        "Token usage",
        "Some model calls have no token counters, so totals and cost are unavailable.",
        "Copy the provider's counters: call.usage(input_tokens=..., output_tokens=..., source='provider').",
    ),
    "price": (
        "Cost",
        "Token usage is known but no matching price is available, so cost is unknown.",
        "Pass --prices prices.json with a dated table for the models you use.",
    ),
    "case": (
        "Case matching",
        "Runs without a case ID cannot be paired in a comparison.",
        "Record each case with client.run(case_id='case-001', variant='baseline').",
    ),
    "truncated": (
        "Complete records",
        "Some records were cut off or contain unfinished spans.",
        "Raise max_spans_per_run, and close every span before its run ends.",
    ),
}


def missing_evidence(ctx: Context) -> list[Finding]:
    """D007: say exactly which analysis is unavailable, and the smallest step that enables it."""
    missing: dict[str, list[RunRecord]] = {key: [] for key in _RECIPES}
    for run in ctx.runs:
        calls = [s.model for s in billable_calls(run) if s.model]
        if run.quality is None:
            missing["quality"].append(run)
        if not calls:
            missing["model_calls"].append(run)
        elif any(c.charge is None and (c.input_tokens is None or c.output_tokens is None) for c in calls):
            missing["usage"].append(run)
        elif run_cost(run, ctx.prices, reprice=ctx.reprice).amount is None and not run.truncated:
            missing["price"].append(run)
        if run.case_id is None:
            missing["case"].append(run)
        if not run.complete:
            missing["truncated"].append(run)
    findings = []
    for key, runs in missing.items():
        if runs:
            what, why, fix = _RECIPES[key]
            findings.append(
                Finding(
                    rule_id="D007",
                    rule_version=1,
                    title=f"Missing evidence: {what.lower()}",
                    severity="info",
                    evidence_strength="strong",
                    operation=what,
                    summary=f"{why} This affects {len(runs)} of {len(ctx.runs)} runs.",
                    affected=len(runs),
                    denominator=len(ctx.runs),
                    denominator_label="runs",
                    measurements=(),
                    examples=_refs([(r, ()) for r in runs]),
                    limitation="This describes missing instrumentation, not a problem in the application.",
                    suggested_change=fix,
                    verification="Record new runs and check that the metric is no longer unknown.",
                )
            )
    return findings


RULES: dict[str, Rule] = {
    "D001": repeated_reads,
    "D002": retry_pressure,
    "D003": frequent_failures,
    "D004": slow_operations,
    "D005": input_growth,
    "D006": budget_overrun,
    "D007": missing_evidence,
}


def run_rules(ctx: Context, rule_ids: Sequence[str] | None = None) -> tuple[Finding, ...]:
    """Run the selected rules and order findings by severity, share affected, rule and operation."""
    chosen = list(RULES) if rule_ids is None else list(dict.fromkeys(rule_ids))
    if any(r not in RULES for r in chosen):
        raise ConfigurationError(f"unknown rule; choose from {', '.join(RULES)}")
    found = [finding for rule_id in chosen for finding in RULES[rule_id](ctx)] if ctx.runs else []
    return tuple(
        sorted(
            found,
            key=lambda f: (
                SEVERITY_ORDER[f.severity],
                -(f.affected / max(1, f.denominator)),
                f.rule_id,
                f.operation,
                f.title,
            ),
        )
    )
