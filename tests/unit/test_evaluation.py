"""Matching, paired deltas, intervals and gates."""

from __future__ import annotations

import json
import random
from decimal import Decimal
from pathlib import Path

import pytest

from runproof import ConfigurationError, DataError, GatePolicy, compare
from runproof.evaluation.manifest import parse_manifest
from runproof.evaluation.policy import parse_policy
from runproof.services import manifest_template

from ..conftest import make_run, make_span
from .test_analysis import model, table
from .test_storage import write

QUALITY = GatePolicy(require_complete=True, max_new_failures=0)


def side(variant, verdicts, tokens=100, **kw):
    return [make_run(f"c{i}", variant, v, spans=[model(tokens)], **kw) for i, v in enumerate(verdicts)]


def gate(result, name):
    return next(g for g in result.gates if g.name == name)


def test_cheaper_and_correct_passes_even_when_shuffled():
    before, after = side("baseline", [True] * 5), side("candidate", [True] * 5, 50)
    random.Random(1).shuffle(after)
    result = compare(before, after, prices=table(), policy=GatePolicy(True, 0, 0.3))
    # before 100*2 + 10*8 = 280 per million, after 50*2 + 80 = 180: 35.71% less
    assert result.decision == "pass" and result.exit_code == 0
    assert result.metric("cost").delta == Decimal("-0.0005")
    assert round(result.metric("cost").relative_reduction, 4) == Decimal("0.3571")


def test_cheaper_but_wrong_fails_and_names_the_cases():
    result = compare(
        side("baseline", [True, True, False]), side("candidate", [True, False, True], 1), prices=table(), policy=QUALITY
    )
    assert (result.decision, result.exit_code) == ("fail", 1)
    q = result.quality
    assert [c.key.case_id for c in q.regressions] == ["c1"] and [c.key.case_id for c in q.improvements] == ["c2"]
    assert (q.baseline_passed, q.candidate_passed, q.both_passed, q.both_failed) == (2, 2, 1, 0)
    assert result.metric("cost").delta < 0


def test_worse_on_both_reports_both():
    result = compare(
        side("baseline", [True]), side("candidate", [False], 500), prices=table(), policy=GatePolicy(True, 0, 0.0)
    )
    assert [g.status for g in result.gates] == ["pass", "fail", "fail"]


def test_gate_thresholds_are_inclusive():
    before, after = side("baseline", [True, True]), side("candidate", [False, True])
    assert compare(before, after, policy=GatePolicy(max_new_failures=1)).decision == "pass"
    exact = [make_run("c0", "candidate", spans=[model(charge=Decimal("0.9"), charge_currency="USD")])]
    base = [make_run("c0", "baseline", spans=[model(charge=Decimal("1.0"), charge_currency="USD")])]
    assert compare(base, exact, policy=GatePolicy(min_cost_reduction=0.1)).decision == "pass"
    assert compare(base, exact, policy=GatePolicy(min_cost_reduction=0.1001)).decision == "fail"


@pytest.mark.parametrize(
    ("before", "after", "text"),
    [
        (side("baseline", [True, True]), side("candidate", [True]), "unmatched"),
        (side("baseline", [True]), side("candidate", [None]), "no quality outcome"),
        (side("baseline", [True]), side("candidate", [True], truncated=True), "incomplete"),
        (side("baseline", [True]), side("candidate", [True], status="incomplete"), "incomplete"),
        (side("baseline", [True]), [], "no runs"),
        (side("baseline", [True]), side("baseline", [True]), "same variant"),
        (side("baseline", [True]), side(None, [True]), "without a variant"),
        (side("baseline", [True]), [make_run(None, "candidate")], "without a case ID"),
        (side("baseline", [True]), side("candidate", [True]) * 2, "repeats 1 case"),
        (side("baseline", [True]), [make_run("other", "candidate")], "share no case"),
        (side("baseline", [True]), side("candidate", [True]) + side("x", [True]), "mixes several"),
    ],
)
def test_insufficient_evidence_never_passes(before, after, text):
    result = compare(before, after, policy=QUALITY)
    assert (result.decision, result.exit_code) == ("insufficient_evidence", 3)
    assert text in " ".join([*result.problems, *(g.reason for g in result.gates), *(e.reason for e in result.excluded)])
    assert all(g.status != "pass" for g in result.gates if g.name == "max_new_failures")


def test_missing_evidence_outranks_a_violation_and_still_shows_it():
    result = compare(side("baseline", [True, True]), side("candidate", [False, None]), policy=QUALITY)
    assert (
        result.exit_code == 3 and "1 newly failing cases were already seen" in gate(result, "max_new_failures").reason
    )


def test_unknown_price_blocks_only_the_cost_gate():
    before, after = side("baseline", [True] * 2), side("candidate", [True] * 2)
    assert compare(before, after, policy=QUALITY).exit_code == 0
    result = compare(before, after, policy=GatePolicy(True, 0, 0.1))
    assert result.exit_code == 3 and gate(result, "max_new_failures").status == "pass"
    assert result.metric("cost").delta is None and result.metric("input_tokens").delta == 0


def test_incompatible_cost_bases_are_refused():
    charge = {"charge": Decimal("0.001"), "charge_currency": "USD"}
    before = [make_run("c0", "baseline", spans=[model(**charge)])]
    after = [make_run("c0", "candidate", spans=[model()])]
    assert "mixed" in compare(before, after, prices=table()).metric("cost").reason
    assert compare(before, after, prices=table(), reprice=True).metric("cost").delta == 0
    euro = [make_run("c0", "candidate", spans=[model(charge=Decimal(1), charge_currency="EUR")])]
    assert "currencies" in compare(before, euro).metric("cost").reason


def test_zero_baseline_has_no_relative_change():
    result = compare([make_run("a", "baseline")], [make_run("a", "candidate", spans=[make_span()])])
    calls = result.metric("tool_calls")
    assert (calls.delta, calls.relative_reduction) == (1, None) and "zero baseline" in calls.reason


def test_errors_and_missing_quality_stay_visible():
    before = side("baseline", [True, True])
    after = [make_run("c0", "candidate", None, status="error", error_class="E"), *side("candidate", [True, True])[1:]]
    result = compare(before, after, policy=QUALITY)
    assert result.execution_regressions == 1 and result.metric("errors").delta == 1 and result.exit_code == 3


def test_repetitions_are_averaged_within_cases_first():
    def runs(variant, costs):
        return [
            make_run(
                case, variant, passed, repetition_id=str(i), spans=[model(charge=Decimal(c), charge_currency="USD")]
            )
            for case, i, c, passed in costs
        ]

    before = runs("baseline", [("a", 1, 10, True), ("a", 2, 10, True), ("a", 3, 10, True), ("b", 1, 2, True)])
    after = runs("candidate", [("a", 1, 4, False), ("a", 2, 4, False), ("a", 3, 4, True), ("b", 1, 2, True)])
    result = compare(before, after, policy=GatePolicy(max_new_failures=0))
    assert (result.matched_pairs, result.matched_cases) == (4, 2)
    assert (result.metric("cost").baseline, result.metric("cost").candidate) == (32, 14)
    assert (result.metric("cost_per_case").baseline, result.metric("cost_per_case").candidate) == (6, 3)
    assert result.quality.new_failing_cases == 1 and len(result.quality.regressions) == 2


def test_interval_needs_thirty_cases_and_is_reproducible():
    def pair(n):
        rng = random.Random(3)
        before = [make_run(f"c{i}", "baseline", True, spans=[model(100 + rng.randrange(50))]) for i in range(n)]
        after = [make_run(f"c{i}", "candidate", i % 10 != 0, spans=[model(60 + rng.randrange(50))]) for i in range(n)]
        return before, after

    few = compare(*pair(29), prices=table())
    assert few.intervals == () and "29 matched cases" in few.interval_note
    data = pair(30)
    first, second = compare(*data, prices=table()), compare(*data, prices=table())
    assert first.intervals == second.intervals != compare(*data, prices=table(), seed=1).intervals
    cost, quality = first.intervals
    assert cost.low < float(first.metric("cost_per_case").delta) < cost.high < 0
    assert quality.low <= -0.1 <= quality.high and (quality.cases, quality.resamples) == (30, 2000)
    # Independent resampling of the same per-case differences gives nearly the same interval.
    diffs = [
        (b.spans[0].model.input_tokens - a.spans[0].model.input_tokens) * 2 / 1e6 for a, b in zip(*data, strict=True)
    ]
    rng = random.Random(99)
    means = sorted(sum(rng.choice(diffs) for _ in diffs) / 30 for _ in range(4000))
    assert cost.low == pytest.approx(means[100], rel=0.08) and cost.high == pytest.approx(means[3899], rel=0.08)


def test_model_change_is_a_confounder():
    before, after = side("baseline", [True]), [make_run("c0", "candidate", spans=[model(model="other")])]
    assert any("different models" in c for c in compare(before, after).confounders)


def test_variant_filter_selects_from_a_mixed_file():
    mixed = side("baseline", [True]) + side("candidate", [True])
    write("t.jsonl", *mixed)
    assert compare("t.jsonl", "t.jsonl").exit_code == 3
    result = compare("t.jsonl", "t.jsonl", baseline_variant="baseline", candidate_variant="candidate", policy=QUALITY)
    assert result.decision == "pass"


def test_gated_comparison_rejects_corrupt_input():
    write("a.jsonl", *side("baseline", [True]), b"{\n")
    write("b.jsonl", *side("candidate", [True]))
    assert "unreadable" in compare("a.jsonl", "b.jsonl").limitations[-1]
    with pytest.raises(DataError):
        compare("a.jsonl", "b.jsonl", policy=QUALITY)


# Policies and manifests ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad",
    [{"max_new_failures": -1}, {"max_new_failures": True}, {"min_cost_reduction": 1.5}, {"min_cost_reduction": float("nan")},
     {"min_cost_reduction": True}, {"require_complete": 1}],
)  # fmt: skip
def test_policy_validation(bad):
    with pytest.raises(ConfigurationError):
        GatePolicy(**bad)


def test_policy_round_trip_and_rejections():
    policy = GatePolicy(True, 0, 0.1)
    assert parse_policy(json.loads(json.dumps(policy.to_dict()))) == policy
    assert policy.fingerprint != GatePolicy(True, 1, 0.1).fingerprint
    good = policy.to_dict()
    for bad in (
        [],
        good | {"kind": "x"},
        good | {"schema_version": "2"},
        good | {"extra": 1},
        good | {"gates": {"x": 1}},
        good | {"gates": {}},
    ):
        with pytest.raises(ConfigurationError):
            parse_policy(bad)


def manifest(name, **changes):
    data = json.loads(manifest_template()) | {"changed_settings": ["prompt"]}
    data["variants"]["baseline"]["configuration"] = {"prompt": "1", "temperature": "0"}
    data["variants"]["candidate"]["configuration"] = {"prompt": "2", "temperature": "0"}
    for key, value in changes.items():
        if key == "temperature":
            data["variants"]["candidate"]["configuration"]["temperature"] = value
        else:
            data[key] = value
    Path(name).mkdir()
    (Path(name) / "manifest.json").write_text(json.dumps(data))
    write(f"{name}/baseline.jsonl", *side("baseline", [True]))
    write(f"{name}/candidate.jsonl", *side("candidate", [True]))
    return name


def test_undeclared_settings_become_confounders():
    d = manifest("a", temperature="1")
    result = compare(f"{d}/baseline.jsonl", f"{d}/candidate.jsonl")
    assert len(result.confounders) == 1 and "'temperature'" in result.confounders[0]
    assert result.intervention == "Describe the one change you made"


def test_different_dataset_versions_are_incomparable():
    a, b = manifest("a"), manifest("b", dataset_version="cases-v2")
    result = compare(f"{a}/baseline.jsonl", f"{b}/candidate.jsonl", policy=QUALITY)
    assert result.exit_code == 3 and "dataset versions" in result.problems[0]


def test_changed_trace_or_foreign_manifest():
    d = manifest("a")
    data = json.loads(Path("a/manifest.json").read_text())
    data["variants"]["baseline"]["sha256"] = "0" * 64
    Path("a/manifest.json").write_text(json.dumps(data))
    with pytest.raises(DataError, match="changed after"):
        compare(f"{d}/baseline.jsonl", f"{d}/candidate.jsonl")
    Path("a/manifest.json").write_text('{"name": "a web app"}')
    assert compare(f"{d}/baseline.jsonl", f"{d}/candidate.jsonl").matched_pairs == 1
    Path("a/manifest.json").write_text("not json")
    assert compare(f"{d}/baseline.jsonl", f"{d}/candidate.jsonl").matched_pairs == 1


@pytest.mark.parametrize(
    "change",
    [{"schema_version": "2"}, {"variants": {}}, {"variants": {"a": 1}}, {"variants": {"a": {"path": "../x"}}},
     {"variants": {"a": {"path": "x", "sha256": "no"}}}, {"variants": {"a": {"path": "x", "seed": "1"}}},
     {"variants": {"a": {"path": "x", "configuration": [1]}}}, {"intervention": None}, {"price_table": {"path": "/etc/passwd"}}],
)  # fmt: skip
def test_invalid_manifests(change):
    with pytest.raises(DataError):
        parse_manifest(json.loads(manifest_template()) | change)
