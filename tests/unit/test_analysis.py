"""Detectors, pricing and statistics. Expected numbers are worked out by hand."""

from __future__ import annotations

from decimal import Decimal

import pytest

from runproof import ConfigurationError, DataError, Thresholds, analyze
from runproof.analysis.pricing import billable_calls, call_cost, parse_price_table, run_cost
from runproof.analysis.stats import median, nearest_rank
from runproof.analysis.workflow import workflow_view

from ..conftest import make_run, make_span


def table(*rates, currency="USD", **kw):
    rates = rates or ({"provider": "p", "model": "m", "input": "2", "output": "8", "cached_input": "0.5"},)
    return parse_price_table(
        {"schema_version": "1.0", "table_id": "t", "currency": currency, "effective_date": "2026-01-01",
         "unit": "per_million_tokens", "rates": list(rates), **kw}
    )  # fmt: skip


def read(key=1, **kw):
    return make_span("lookup", **{"read_only": True, "operation": key, **kw})


def model(tokens_in=100, tokens_out=10, **kw):
    return make_span("m", "model", **{"provider": "p", "input_tokens": tokens_in, "output_tokens": tokens_out, **kw})


def found(runs, rule, **kw):
    return analyze(runs, rules=[rule], **kw).findings


# D001 ---------------------------------------------------------------------------------------------------


def test_repeated_read_counts_only_the_extra_calls():
    runs = [make_run(spans=[read(duration_ns=5), read(duration_ns=7), read(duration_ns=11)]), make_run(spans=[read()])]
    (finding,) = found(runs, "D001")
    values = {m.name: m.value for m in finding.measurements}
    assert (finding.affected, finding.denominator, values) == (1, 2, {"extra_calls": 2, "extra_duration": 18})
    assert finding.examples[0].run_id == runs[0].run_id and len(finding.examples[0].span_ids) == 2


@pytest.mark.parametrize(
    "spans",
    [
        [read(1), read(2)],  # same tool, different inputs
        [read(None), read(None)],  # identity never supplied
        [read(read_only=False), read(read_only=False)],  # not declared read-only
        [read(status="error"), read()],  # only one succeeded
        [read(retry_group=1, attempt=1), read(retry_group=1, attempt=2)],  # retries are D002's subject
        [read()],
    ],
)
def test_repeated_read_false_positives(spans):
    assert not found([make_run(spans=spans)], "D001")


def test_the_same_read_in_different_runs_is_not_a_repeat():
    assert not found([make_run(spans=[read()]), make_run(spans=[read()])], "D001")


# D002 ---------------------------------------------------------------------------------------------------


def attempts(*statuses, group=1, **kw):
    return [read(None, retry_group=group, attempt=i, status=s, **kw) for i, s in enumerate(statuses, 1)]


def test_retry_pressure_boundary_and_recovery():
    assert not found([make_run(spans=attempts("error", "ok"))], "D002")
    runs = [make_run(spans=attempts("error", "error", "ok")), make_run(spans=attempts("error", "error", "error"))]
    (finding,) = found([*runs, make_run(spans=attempts("ok"))], "D002")
    values = {m.name: m.value for m in finding.measurements}
    assert values == {"attempts": 6, "recovered": 1, "exhausted": 1}
    assert (finding.affected, finding.denominator) == (2, 3)
    writes = found([make_run(spans=attempts("error", "error", "ok", read_only=False))], "D002")
    assert "side effects" in writes[0].limitation


# D003 ---------------------------------------------------------------------------------------------------


def outcomes(ok, error, cancelled=0):
    statuses = ["ok"] * ok + ["error"] * error + ["cancelled"] * cancelled
    return [make_run(spans=[make_span(status=s, error_class="E" if s == "error" else None)]) for s in statuses]


def test_failure_rate_boundaries():
    assert found(outcomes(8, 2), "D003")[0].affected == 2  # exactly 20% of exactly 10
    assert not found(outcomes(9, 1), "D003")
    assert not found(outcomes(4, 5), "D003")  # nine calls are too few
    assert not found(outcomes(4, 5, cancelled=5), "D003")  # cancellations do not fill the sample


def test_failures_separate_cancellations_and_cover_root_runs():
    (finding,) = found(outcomes(8, 2, cancelled=3), "D003")
    values = {m.name: m.value for m in finding.measurements}
    assert values["error_rate"] == Decimal("0.2") and values["cancelled"] == 3
    roots = [make_run(status="error" if i < 5 else "ok") for i in range(10)]
    assert found(roots, "D003")[0].operation == "answer"


# D004 ---------------------------------------------------------------------------------------------------


def timed(*seconds):
    return [make_run(spans=[make_span(duration_ns=int(s * 1e9))]) for s in seconds]


def test_slow_operation_boundaries():
    assert not found(timed(*[2.0] * 20), "D004")  # equal to the limit
    assert found(timed(*[2.1] * 20), "D004")[0].affected == 20
    assert not found(timed(*[2.1] * 19), "D004")  # too few observations
    assert not found(timed(*[0.1] * 19, 9), "D004")  # one outlier in 20 is above p95
    assert found(timed(*[0.1] * 18, 9, 9), "D004")[0].affected == 2
    assert not found(timed(*[2.1] * 20), "D004", thresholds=Thresholds(slow_p95_seconds=3))


# D005 ---------------------------------------------------------------------------------------------------


def test_input_growth_boundaries():
    def cohort(*tokens):
        return [make_run(spans=[model(t)]) for t in tokens]

    assert not found(cohort(*[100] * 9, 200), "D005")  # exactly twice the median
    (finding,) = found(cohort(*[100] * 9, 201), "D005")
    assert (finding.affected, finding.denominator) == (1, 10)
    assert not found(cohort(*[100] * 8, 201), "D005")  # nine calls
    assert not found(cohort(*[0] * 9, 500), "D005")  # median is zero
    mixed = [make_run(spans=[model(100)]) for _ in range(9)]
    mixed.append(make_run(spans=[model(900, model="other")]))
    assert not found(mixed, "D005")  # different models are not comparable


# D006 ---------------------------------------------------------------------------------------------------


def test_budget_uses_complete_costs_only():
    # 100 * 2 / 1e6 + 10 * 8 / 1e6 = 0.00028
    exact, unpriced = make_run(spans=[model()]), make_run(spans=[model(10**9), model(None)])
    budget = lambda x: Thresholds(run_budget=Decimal(x))  # noqa: E731
    assert not found([exact, unpriced], "D006", prices=table(), thresholds=budget("0.00028"))
    (finding,) = found([exact, unpriced], "D006", prices=table(), thresholds=budget("0.00027"))
    assert (finding.affected, finding.denominator) == (1, 1) and "1 runs have no complete cost" in finding.limitation
    assert not found([exact], "D006", prices=table())  # no budget was set
    euro = Thresholds(run_budget=Decimal(0), budget_currency="EUR")
    assert not found([exact], "D006", prices=table(), thresholds=euro)


# D007 and ordering --------------------------------------------------------------------------------------


def test_missing_evidence_names_each_gap():
    gaps = {f.title.split(": ")[1] for f in found([make_run(None, passed=None)], "D007")}
    assert gaps == {"quality", "token usage and cost", "case matching"}
    assert found([make_run(spans=[model(None)])], "D007")[0].title.endswith("token usage")
    assert found([make_run(spans=[model()])], "D007")[0].title.endswith("cost")
    assert found([make_run(spans=[model()], truncated=True)], "D007")[0].title.endswith("complete records")
    assert not found([make_run(spans=[model()])], "D007", prices=table())


def test_findings_are_ordered_and_deterministic():
    runs = [make_run(spans=[read(), read(), make_span("z", status="error", error_class="E")]) for _ in range(10)]
    ids = [f.rule_id for f in analyze(runs).findings]
    assert ids[:2] == ["D003", "D001"] and set(ids[2:]) == {"D007"}
    assert analyze(runs).findings == analyze(runs).findings
    assert analyze([]).findings == () and analyze([]).top_finding is None


def test_thresholds_and_rules_are_validated():
    for bad in (
        {"repeated_read_min_calls": 1}, {"failure_min_rate": 0}, {"failure_min_rate": 1.1}, {"slow_p95_seconds": -1},
        {"growth_factor": 1}, {"run_budget": Decimal(-1)}, {"budget_currency": "dollars"}, {"retry_min_attempts": True},
        {"slow_p95_seconds": float("nan")},
    ):  # fmt: skip
        with pytest.raises(ConfigurationError):
            Thresholds(**bad)
    with pytest.raises(ConfigurationError, match="unknown rule"):
        analyze([make_run()], rules=["D999"])


# Pricing ------------------------------------------------------------------------------------------------


def test_costs_are_exact_and_cached_tokens_are_not_charged_twice():
    # 700 plain * 2 + 300 cached * 0.5 + 50 out * 8 = 1950 per million
    cost = call_cost(model(1000, 50, cached_input_tokens=300).model, table())
    assert (cost.amount, cost.basis) == (Decimal("0.00195"), "estimated")
    thirds = table({"model": "m", "input": "0.1", "output": "0.2"})
    total = analyze([make_run(spans=[model(1, 1)]) for _ in range(10)], prices=thirds).metric("cost")
    assert total.value == Decimal("0.000003")  # binary floats would miss this


@pytest.mark.parametrize(
    ("span", "prices", "reason"),
    [
        (model(None), table(), "missing_usage"),
        (model(1, None), table(), "missing_usage"),
        (model(), None, "missing_prices"),
        (model(model="other"), table(), "model_not_priced"),
        (model(provider="other"), table(), "model_not_priced"),
        (model(10, 1, cached_input_tokens=11), table(), "ambiguous_token_categories"),
        (model(10, 1, cache_write_tokens=1), table(), "category_not_priced"),
    ],
)
def test_unknown_costs_state_a_reason(span, prices, reason):
    cost = call_cost(span.model, prices)
    assert (cost.amount, cost.reason) == (None, reason)


def test_zero_cost_model_is_known_and_differs_from_unknown():
    free = table({"model": "m", "input": "0", "output": "0"})
    assert call_cost(model().model, free).amount == 0
    assert run_cost(make_run(), free).amount is None


def test_recorded_charges_win_unless_repricing():
    span = model(charge=Decimal("9"), charge_currency="USD")
    assert (call_cost(span.model, table()).amount, call_cost(span.model, table()).basis) == (Decimal(9), "observed")
    assert call_cost(span.model, table(), reprice=True).amount == Decimal("0.00028")


def test_partial_and_mixed_currency_totals_are_withheld():
    partial = analyze([make_run(spans=[model(), model(None)])], prices=table()).metric("cost")
    assert partial.value is None and "0.00028" in partial.note and (partial.known, partial.total) == (1, 2)
    mixed = make_run(spans=[model(), model(charge=Decimal(1), charge_currency="EUR")])
    assert run_cost(mixed, table()).reasons == ("mixed_currencies",)
    cut = analyze([make_run(spans=[model()], truncated=True)], prices=table())
    assert cut.metric("cost").value is None and cut.metric("input_tokens").value is None


def test_nested_model_spans_count_once():
    parent = model(100)
    child = model(60, parent_id=parent.span_id)
    second = model(40, parent_id=parent.span_id)
    assert billable_calls(make_run(spans=[parent, child, second])) == (child, second)
    silent = model(None, None, parent_id=parent.span_id)
    assert billable_calls(make_run(spans=[parent, silent])) == (parent,)
    tool = make_span(parent_id=parent.span_id)
    deep = model(5, parent_id=tool.span_id)
    assert billable_calls(make_run(spans=[parent, tool, deep])) == (deep,)
    lonely = model(None, None)
    assert billable_calls(make_run(spans=[lonely])) == (lonely,)


def test_unnamed_provider_matches_only_an_unambiguous_model():
    both = table({"provider": "a", "model": "m", "input": "1", "output": "1"}, {"provider": "b", "model": "m", "input": "2", "output": "2"})  # fmt: skip
    assert both.find(model(provider=None).model) is None
    assert table().find(model(provider=None).model) is not None


@pytest.mark.parametrize(
    "change",
    [
        {"schema_version": "9"}, {"unit": "each"}, {"effective_date": "today"}, {"rates": []}, {"currency": "usd"},
        {"rates": [{"model": "m", "input": 0.1}]}, {"rates": [{"model": "m", "input": "-1"}]}, {"rates": [{"model": "m", "x": 1}]},
        {"rates": [{"model": "m"}, {"model": "m"}]}, {"synthetic": "yes"}, {"rates": [{"input": "1"}]},
    ],
)  # fmt: skip
def test_invalid_price_tables(change):
    base = {"schema_version": "1.0", "table_id": "t", "currency": "USD", "effective_date": "2026-01-01",
            "unit": "per_million_tokens", "rates": [{"model": "m", "input": "1", "output": "1"}]}  # fmt: skip
    parse_price_table(base)
    with pytest.raises(DataError):
        parse_price_table(base | change)
    with pytest.raises(DataError):
        parse_price_table([])


# Statistics ---------------------------------------------------------------------------------------------


def test_nearest_rank_definition():
    assert nearest_rank(range(1, 21), 95) == 19  # ceil(0.95 * 20) = 19
    assert nearest_rank(range(1, 22), 95) == 20  # ceil(19.95) = 20
    assert nearest_rank([7], 95) == 7 and nearest_rank([], 95) is None
    assert nearest_rank(range(1, 101), 95) == 95  # float 0.95 * 100 must not round up
    assert median([1, 2, 3, 10]) == 2.5 and median([]) is None


def test_workflow_view_finds_overlaps_without_claiming_dependencies():
    a = make_span("a", start_offset_ns=0, duration_ns=10)
    b = make_span("b", start_offset_ns=5, duration_ns=10)
    c = make_span("c", start_offset_ns=15, duration_ns=1)
    d = make_span("d", parent_id=a.span_id, start_offset_ns=1)
    view = workflow_view(make_run(spans=[a, b, c, d]))
    assert [(n.span.name, n.depth, len(n.concurrent_with)) for n in view.nodes] == [
        ("a", 0, 1), ("d", 1, 0), ("b", 0, 1), ("c", 0, 0),
    ]  # fmt: skip
    assert "Partial" in view.disclaimer
