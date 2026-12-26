"""Paired comparison. Errors and exclusions are always reported and never silently dropped."""

from __future__ import annotations

import hashlib
import math
import random
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from ..analysis.pricing import Cost, PriceTable, billable_calls, run_cost
from ..analysis.stats import nearest_rank
from ..domain.records import RunRecord
from ..domain.results import (
    Basis,
    CaseChange,
    CaseKey,
    Comparison,
    Decision,
    Delta,
    ExcludedCase,
    GateDecision,
    GateStatus,
    Interval,
    Number,
    QualityTransitions,
    Side,
)
from .policy import GatePolicy

BOOTSTRAP_MIN_CASES = 30
BOOTSTRAP_MAX_CASES = 10_000
BOOTSTRAP_RESAMPLES = 2_000
DEFAULT_SEED = 20_250_101

SideName = Literal["baseline", "candidate"]


@dataclass(frozen=True, slots=True)
class Cohort:
    runs: Sequence[RunRecord]
    fingerprint: str
    variant: str | None = None  # optional filter


@dataclass(frozen=True, slots=True)
class Pair:
    key: CaseKey
    baseline: RunRecord
    candidate: RunRecord


def case_reference(key: CaseKey, salt: str) -> str:
    """A short opaque reference. The CLI and the MCP server derive the same value from the same inputs."""
    text = "\x1f".join((salt, key.project, key.case_id, key.repetition_id or ""))
    return "case-" + hashlib.sha256(text.encode()).hexdigest()[:8]


def compare_runs(
    baseline: Cohort,
    candidate: Cohort,
    *,
    prices: PriceTable | None = None,
    reprice: bool = False,
    policy: GatePolicy | None = None,
    seed: int = DEFAULT_SEED,
    problems: Sequence[str] = (),
    confounders: Sequence[str] = (),
    intervention: str | None = None,
) -> Comparison:
    policy = policy or GatePolicy()
    issues = list(problems)
    left, left_variant = _select(baseline, "baseline", issues)
    right, right_variant = _select(candidate, "candidate", issues)
    if left and right and left_variant == right_variant:
        issues.append("Both sides carry the same variant label. Record them with distinct variants.")
    pairs, excluded = _match(left, right, issues)
    usable = []
    for pair in pairs:
        if pair.baseline.complete and pair.candidate.complete:
            usable.append(pair)
        else:
            excluded.append(ExcludedCase("both", pair.key, "incomplete or truncated record"))
    if not usable and not issues:
        issues.append("No case appears in complete form on both sides, so nothing can be compared.")
    if issues:
        usable = []
    costs = [
        (run_cost(p.baseline, prices, reprice=reprice), run_cost(p.candidate, prices, reprice=reprice)) for p in usable
    ]
    metrics = _metrics(usable, costs) if usable else ()
    quality = _quality(usable, baseline.fingerprint + candidate.fingerprint) if usable else None
    gates = _gates(policy, usable, excluded, quality, metrics, issues)
    synthetic = any(r.synthetic for r in (*left, *right)) or bool(prices and prices.synthetic)
    left_models, right_models = _models(left), _models(right)
    mixed = list(confounders)
    if left_models != right_models and usable and not intervention:
        mixed.append("The two sides use different models. Differences cannot be attributed to another change.")
    intervals, note = _intervals(usable, costs, metrics, seed) if usable else ((), "No matched cases.")
    used_prices = prices if any(c.basis in ("estimated", "mixed") for pair in costs for c in pair) else None
    return Comparison(
        source_kind="synthetic" if synthetic else "project",
        baseline=Side(left_variant, len(left), baseline.fingerprint, left_models),
        candidate=Side(right_variant, len(right), candidate.fingerprint, right_models),
        matched_pairs=len(usable),
        matched_cases=len({(p.key.project, p.key.case_id) for p in usable}),
        excluded=tuple(excluded),
        problems=tuple(issues),
        metrics=metrics,
        quality=quality,
        gates=gates,
        decision=_decide(gates, issues),
        intervals=intervals,
        interval_note=note,
        price_basis=None if used_prices is None else used_prices.basis(reprice),
        confounders=tuple(mixed),
        limitations=_limitations(usable, quality, synthetic),
        execution_regressions=sum(p.baseline.status == "ok" and p.candidate.status != "ok" for p in usable),
        intervention=intervention,
        policy_fingerprint=policy.fingerprint if policy.active else None,
    )


def _select(cohort: Cohort, side: SideName, issues: list[str]) -> tuple[list[RunRecord], str | None]:
    runs = [r for r in cohort.runs if cohort.variant is None or r.variant == cohort.variant]
    if not runs:
        issues.append(f"The {side} has no runs" + (" for the selected variant." if cohort.variant else "."))
        return [], cohort.variant
    variants = {r.variant for r in runs}
    if None in variants:
        issues.append(f"The {side} contains runs without a variant label.")
    elif len(variants) > 1:
        issues.append(f"The {side} mixes several variants. Select one with --{side}-variant.")
    if any(r.case_id is None for r in runs):
        issues.append(f"The {side} contains runs without a case ID, so they cannot be paired.")
    return runs, next(iter(variants)) if len(variants) == 1 else None


def _match(
    left: Sequence[RunRecord], right: Sequence[RunRecord], issues: list[str]
) -> tuple[list[Pair], list[ExcludedCase]]:
    indexes: list[dict[CaseKey, RunRecord]] = []
    for side, runs in (("baseline", left), ("candidate", right)):
        index: dict[CaseKey, RunRecord] = {}
        duplicates = 0
        for run in runs:
            if run.case_id is None:
                continue
            key = CaseKey(run.project, run.case_id, run.repetition_id)
            duplicates += key in index
            index[key] = run
        if duplicates:
            issues.append(
                f"The {side} repeats {duplicates} case and repetition keys. Give repeated runs distinct "
                "repetition IDs, or start a new trace file."
            )
        indexes.append(index)
    first, second = indexes
    order = sorted(set(first) | set(second), key=lambda k: (k.project, k.case_id, k.repetition_id or ""))
    pairs = [Pair(k, first[k], second[k]) for k in order if k in first and k in second]
    excluded = [ExcludedCase("baseline", k, "missing from the candidate") for k in order if k not in second]
    excluded += [ExcludedCase("candidate", k, "missing from the baseline") for k in order if k not in first]
    if first and second and not pairs:
        issues.append("The two sides share no case IDs.")
    return pairs, excluded


def _models(runs: Sequence[RunRecord]) -> tuple[str, ...]:
    return tuple(sorted({s.model.model for r in runs for s in r.spans if s.model}))


def _delta(
    name: str,
    label: str,
    unit: str,
    before: Number | None,
    after: Number | None,
    *,
    basis: Basis = "observed",
    known: int,
    total: int,
    reason: str | None = None,
) -> Delta:
    delta = reduction = None
    if before is not None and after is not None:
        delta = after - before  # type: ignore[operator]
        if before:
            reduction = (Decimal(str(before)) - Decimal(str(after))) / Decimal(str(before))
        else:
            reason = reason or "relative change is undefined for a zero baseline"
    return Delta(name, label, unit, before, after, delta, reduction, basis, known, total, reason)


def _case_means(pairs: Sequence[Pair], values: Sequence[tuple[Decimal, Decimal]]) -> list[tuple[Decimal, Decimal]]:
    """Average repetitions within each case first, so that cases weigh the same."""
    grouped: dict[tuple[str, str], list[tuple[Decimal, Decimal]]] = defaultdict(list)
    for pair, value in zip(pairs, values, strict=True):
        grouped[(pair.key.project, pair.key.case_id)].append(value)
    return [
        (sum((a for a, _ in v), Decimal(0)) / len(v), sum((b for _, b in v), Decimal(0)) / len(v))
        for v in grouped.values()
    ]


def _count_delta(
    pairs: Sequence[Pair], name: str, label: str, unit: str, count: Callable[[RunRecord], int | None]
) -> Delta:
    values = [(count(p.baseline), count(p.candidate)) for p in pairs]
    known = [(a, b) for a, b in values if a is not None and b is not None]
    if len(known) != len(values):
        return _delta(
            name,
            label,
            unit,
            None,
            None,
            known=len(known),
            total=len(values),
            reason="some model calls did not report this counter",
        )
    return _delta(
        name, label, unit, sum(a for a, _ in known), sum(b for _, b in known), known=len(known), total=len(values)
    )


def _tokens(field: str) -> Callable[[RunRecord], int | None]:
    def count(run: RunRecord) -> int | None:
        values = [getattr(s.model, field) for s in billable_calls(run)]
        return None if not values or None in values else sum(values)

    return count


def _metrics(pairs: Sequence[Pair], costs: Sequence[tuple[Cost, Cost]]) -> tuple[Delta, ...]:
    n = len(pairs)
    quality = [(p.baseline.quality, p.candidate.quality) for p in pairs]
    judged = [(a.passed, b.passed) for a, b in quality if a is not None and b is not None]
    rows = [
        _delta(
            "quality_passed",
            "Correct answers",
            "runs",
            sum(a for a, _ in judged) if judged else None,
            sum(b for _, b in judged) if judged else None,
            known=len(judged),
            total=n,
            reason=None if judged else "no pair has quality outcomes on both sides",
        ),
        _count_delta(pairs, "tool_calls", "Tool calls", "calls", lambda r: sum(s.kind == "tool" for s in r.spans)),
        _count_delta(pairs, "model_calls", "Model calls", "calls", lambda r: len(billable_calls(r))),
        _count_delta(pairs, "input_tokens", "Input tokens", "tokens", _tokens("input_tokens")),
        _count_delta(pairs, "output_tokens", "Output tokens", "tokens", _tokens("output_tokens")),
        *_cost_metrics(pairs, costs),
        _count_delta(pairs, "errors", "Runs that raised", "runs", lambda r: int(r.status == "error")),
    ]
    for percent, name, label in ((50, "wall_median", "Run time, median"), (95, "wall_p95", "Run time, p95")):
        before = nearest_rank([p.baseline.duration_ns for p in pairs], percent)
        after = nearest_rank([p.candidate.duration_ns for p in pairs], percent)
        rows.append(_delta(name, label, "ns", before, after, known=n, total=n))
    return tuple(rows)


def _cost_metrics(pairs: Sequence[Pair], costs: Sequence[tuple[Cost, Cost]]) -> list[Delta]:
    n = len(pairs)
    labels = (("cost", "Total cost"), ("cost_per_case", "Mean cost per case"))
    known = [(a, b) for a, b in costs if a.amount is not None and b.amount is not None]
    sides = [c for pair in costs for c in pair]
    currencies = {c.currency for c in sides if c.currency}
    bases = {c.basis for c in sides if c.basis != "unknown"}
    reason = None
    if len(known) != n:
        causes = sorted({r for c in sides for r in c.reasons})
        reason = f"cost is known for {len(known)} of {n} pairs ({', '.join(causes)})"
    elif len(currencies) > 1:
        reason = "the runs use different currencies"
    elif len(bases) > 1:
        reason = "recorded charges and estimates are mixed; use --reprice with one price table"
    if reason is not None:
        return [
            _delta(k, v, "currency", None, None, basis="unknown", known=len(known), total=n, reason=reason)
            for k, v in labels
        ]
    basis = next(iter(bases))
    amounts = [(a.amount or Decimal(0), b.amount or Decimal(0)) for a, b in known]
    means = _case_means(pairs, amounts)
    totals = (sum((a for a, _ in amounts), Decimal(0)), sum((b for _, b in amounts), Decimal(0)))
    average = (sum((a for a, _ in means), Decimal(0)) / len(means), sum((b for _, b in means), Decimal(0)) / len(means))
    unit = next(iter(currencies))
    return [
        _delta(k, v, unit, before, after, basis=basis, known=n, total=n)
        for (k, v), (before, after) in zip(labels, (totals, average), strict=True)
    ]


def _quality(pairs: Sequence[Pair], salt: str) -> QualityTransitions:
    regressions: list[CaseChange] = []
    improvements: list[CaseChange] = []
    both_passed = both_failed = 0
    for p in pairs:
        if p.baseline.quality is None or p.candidate.quality is None:
            continue
        before, after = p.baseline.quality.passed, p.candidate.quality.passed
        if before == after:
            both_passed += before
            both_failed += not before
        else:
            change = CaseChange(case_reference(p.key, salt), p.key, p.baseline.run_id, p.candidate.run_id)
            (regressions if before else improvements).append(change)
    evaluated = both_passed + both_failed + len(regressions) + len(improvements)
    return QualityTransitions(
        evaluated_pairs=evaluated,
        total_pairs=len(pairs),
        baseline_passed=both_passed + len(regressions),
        candidate_passed=both_passed + len(improvements),
        both_passed=both_passed,
        both_failed=both_failed,
        regressions=tuple(regressions),
        improvements=tuple(improvements),
    )


def _gates(
    policy: GatePolicy,
    pairs: Sequence[Pair],
    excluded: Sequence[ExcludedCase],
    quality: QualityTransitions | None,
    metrics: Sequence[Delta],
    issues: Sequence[str],
) -> tuple[GateDecision, ...]:
    if not policy.active:
        return ()
    blocked = None
    if issues:
        blocked = "the inputs cannot be compared: " + issues[0]
    elif excluded:
        blocked = f"{len(excluded)} cases are unmatched or incomplete"
    unjudged = 0 if quality is None else quality.total_pairs - quality.evaluated_pairs
    gates: list[GateDecision] = []
    if policy.require_complete:
        reason = blocked or (f"{unjudged} pairs have no quality outcome" if unjudged else None)
        gates.append(
            GateDecision(
                "complete_evidence",
                "insufficient_evidence" if reason else "pass",
                None,
                len(pairs),
                "pairs",
                reason or "every case is matched, complete and evaluated on both sides",
            )
        )
    if policy.max_new_failures is not None:
        observed = None if quality is None or not quality.evaluated_pairs else quality.new_failing_cases
        reason = blocked or (f"{unjudged} pairs have no quality outcome" if unjudged else None)
        status: GateStatus
        if reason or observed is None:
            status, reason = "insufficient_evidence", reason or "no quality outcomes were recorded"
            if observed:
                reason += f"; {observed} newly failing cases were already seen"
        else:
            status = "pass" if observed <= policy.max_new_failures else "fail"
            reason = f"{observed} newly failing cases, limit {policy.max_new_failures}"
        gates.append(GateDecision("max_new_failures", status, policy.max_new_failures, observed, "cases", reason))
    if policy.min_cost_reduction is not None:
        cost = next((m for m in metrics if m.name == "cost_per_case"), None)
        reduction = None if cost is None else cost.relative_reduction
        if blocked or reduction is None:
            detail = blocked or (cost.reason if cost else None) or "no comparable cost"
            gates.append(
                GateDecision(
                    "min_cost_reduction",
                    "insufficient_evidence",
                    policy.min_cost_reduction,
                    reduction,
                    "fraction",
                    detail,
                )
            )
        else:
            passed = Decimal(str(reduction)) >= Decimal(str(policy.min_cost_reduction))
            gates.append(
                GateDecision(
                    "min_cost_reduction",
                    "pass" if passed else "fail",
                    policy.min_cost_reduction,
                    reduction,
                    "fraction",
                    f"cost per case fell by {Decimal(str(reduction)) * 100:.2f}%, "
                    f"required {Decimal(str(policy.min_cost_reduction)) * 100:.2f}%",
                )
            )
    return tuple(gates)


def _decide(gates: Sequence[GateDecision], issues: Sequence[str]) -> Decision:
    statuses = {g.status for g in gates}
    if issues or "insufficient_evidence" in statuses:
        return "insufficient_evidence"
    if "fail" in statuses:
        return "fail"
    return "pass" if gates else "descriptive_only"


def _intervals(
    pairs: Sequence[Pair], costs: Sequence[tuple[Cost, Cost]], metrics: Sequence[Delta], seed: int
) -> tuple[tuple[Interval, ...], str]:
    cases = len({(p.key.project, p.key.case_id) for p in pairs})
    if cases < BOOTSTRAP_MIN_CASES:
        return (), f"Descriptive only: {cases} matched cases, and an interval needs at least {BOOTSTRAP_MIN_CASES}."
    if cases > BOOTSTRAP_MAX_CASES:
        return (), f"Intervals are not computed for more than {BOOTSTRAP_MAX_CASES} cases."
    series: list[tuple[str, str, list[float]]] = []
    cost = next(m for m in metrics if m.name == "cost_per_case")
    if cost.delta is not None:
        amounts = [(a.amount or Decimal(0), b.amount or Decimal(0)) for a, b in costs]
        series.append(("cost_per_case", cost.unit, [float(b - a) for a, b in _case_means(pairs, amounts)]))
    if all(p.baseline.quality and p.candidate.quality for p in pairs):
        verdicts = [
            (Decimal(int(p.baseline.quality.passed)), Decimal(int(p.candidate.quality.passed)))
            for p in pairs
            if p.baseline.quality and p.candidate.quality
        ]
        series.append(("quality_rate", "fraction", [float(b - a) for a, b in _case_means(pairs, verdicts)]))
    intervals = []
    for name, unit, deltas in series:
        rng = random.Random(f"{seed}:{name}")  # noqa: S311 - reproducible resampling, not security
        means = sorted(math.fsum(rng.choices(deltas, k=cases)) / cases for _ in range(BOOTSTRAP_RESAMPLES))
        low, high = means[int(0.025 * BOOTSTRAP_RESAMPLES) - 1], means[int(0.975 * BOOTSTRAP_RESAMPLES) - 1]
        intervals.append(Interval(name, unit, low, high, cases, BOOTSTRAP_RESAMPLES, seed))
    note = "95% percentile bootstrap intervals over cases, assuming the cases are independent and representative."
    return tuple(intervals), note if intervals else "No metric has complete values for an interval."


def _limitations(pairs: Sequence[Pair], quality: QualityTransitions | None, synthetic: bool) -> tuple[str, ...]:
    notes = []
    if synthetic:
        notes.append("Synthetic data: units, rates and savings are simulated and say nothing about production.")
    if quality is not None and quality.evaluated_pairs:
        notes.append("Equal scores on these cases do not prove that the versions behave the same on others.")
    elif pairs:
        notes.append("Quality is unknown. Runs that finish without an error may still be wrong.")
    if pairs:
        notes.append("Run times are observed on one machine and are not used in any decision.")
    return tuple(notes)
