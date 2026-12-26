"""The packaged demonstration, checked against totals computed only from the written specification."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from runproof import ConfigurationError, analyze, compare, load_prices, read_dataset
from runproof.demo import policy as P
from runproof.demo.agent import record_variant
from runproof.demo.fixtures import CASES, ORDERS, check_answer
from runproof.demo.writer import OUTPUTS, write_demo

# Specification of the fixture, repeated here instead of imported.
CASE_COUNT, CONTEXT, QUESTION, ANSWER = 20, 80, 40, 40
INPUT_RATE, OUTPUT_RATE = Decimal(2) / 10**6, Decimal(8) / 10**6


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    return write_demo(tmp_path_factory.mktemp("demo") / "out")


def raw(demo, name):
    """Totals read straight from the JSON lines, without RunProof's reader or aggregation."""
    runs = [json.loads(line) for line in (demo.directory / name).read_text().splitlines()]
    spans = [s for r in runs for s in r["spans"]]
    models = [s["model"] for s in spans if s["kind"] == "model"]
    return {
        "correct": sum(r["quality"]["passed"] for r in runs), "runs": len(runs),
        "tools": sum(s["kind"] == "tool" for s in spans), "models": len(models),
        "input": sum(m["input_tokens"] for m in models), "output": sum(m["output_tokens"] for m in models),
    }  # fmt: skip


def test_expected_table(demo):
    base_in, new_in = CASE_COUNT * (2 * CONTEXT + QUESTION), CASE_COUNT * (CONTEXT + QUESTION)
    out = CASE_COUNT * ANSWER
    assert (base_in, new_in, out) == (4000, 2400, 800)
    assert raw(demo, "baseline.jsonl") == {
        "correct": 20,
        "runs": 20,
        "tools": 40,
        "models": 20,
        "input": base_in,
        "output": out,
    }
    assert raw(demo, "candidate.jsonl") == {
        "correct": 20,
        "runs": 20,
        "tools": 20,
        "models": 20,
        "input": new_in,
        "output": out,
    }
    before, after = base_in * INPUT_RATE + out * OUTPUT_RATE, new_in * INPUT_RATE + out * OUTPUT_RATE
    assert (before, after) == (Decimal("0.0144"), Decimal("0.0112"))
    c = demo.comparison
    assert (c.metric("cost").baseline, c.metric("cost").candidate, c.metric("cost").delta) == (
        before,
        after,
        Decimal("-0.0032"),
    )
    assert round(c.metric("cost").relative_reduction * 100, 2) == Decimal("22.22")
    assert c.metric("input_tokens").relative_reduction == Decimal("0.4") and c.metric("tool_calls").delta == -20
    assert c.decision == "pass" and c.source_kind == "synthetic"


def test_fixture_shape():
    assert len({c.case_id for c in CASES}) == 20 and {c.tenant for c in CASES} == {"north", "south"}
    assert {c.expected_status for c in CASES} == {"delivered", "in_transit", "cancelled", "not_found"}
    by_tenant = [{c.order_id for c in CASES if c.tenant == t} for t in ("north", "south")]
    assert len(by_tenant[0] & by_tenant[1]) == 5
    for case in CASES:  # the hand-written expectations agree with the store
        assert ORDERS.get((case.tenant, case.order_id), "not_found") == case.expected_status


def test_oracle_checks_tenant_order_and_status():
    case = CASES[0]
    assert check_answer(case, "tenant=north order=A-1001 status=delivered . .")
    for wrong in ("tenant=south order=A-1001 status=delivered", "tenant=north order=A-1002 status=delivered",
                  "tenant=north order=A-1001 status=cancelled", "status=delivered", ""):  # fmt: skip
        assert not check_answer(case, wrong)


def test_negative_control_fails_exactly_two_cases(demo):
    c = demo.negative_control
    assert c.exit_code == 1 and [r.key.case_id for r in c.quality.regressions] == ["case-011", "case-012"]
    assert c.metric("cost").delta < 0 and "tenant" in c.intervention


def test_top_finding_points_to_real_evidence(demo):
    finding = demo.baseline.top_finding
    assert (finding.rule_id, finding.affected) == ("D001", 20)
    run = next(
        r for r in read_dataset(demo.directory / "baseline.jsonl").runs if r.run_id == finding.examples[0].run_id
    )
    assert finding.examples[0].span_ids[0] in {s.span_id for s in run.spans}


def test_retry_fixture_is_separate(demo):
    report = analyze(demo.directory / "retry.jsonl")
    assert report.top_finding.rule_id == "D002" and "1 recovered" in report.top_finding.summary


def test_other_prices_change_estimates_but_not_counts(demo):
    table = json.loads((demo.directory / "prices.json").read_text())
    table["rates"][0]["input"] = "20"
    Path("alt.json").write_text(json.dumps(table))
    result = compare(
        demo.directory / "baseline.jsonl", demo.directory / "candidate.jsonl", prices=load_prices("alt.json")
    )
    assert result.metric("cost").baseline == Decimal("0.0864")
    for name in ("tool_calls", "model_calls", "input_tokens"):
        assert result.metric(name) == demo.comparison.metric(name)
    assert result.price_basis.fingerprint != demo.comparison.price_basis.fingerprint


def test_reads_are_never_shared_across_runs():
    for run in record_variant(P.CANDIDATE):
        assert sum(s.kind == "tool" for s in run.spans) == 1


def test_overwrite_rules():
    out = Path("demo")
    write_demo(out)
    assert {p.name for p in out.iterdir()} == set(OUTPUTS) - {"comparison.html"}
    with pytest.raises(ConfigurationError, match="not empty"):
        write_demo(out)
    write_demo(out, force=True)
    (out / "mine.txt").write_text("keep")
    with pytest.raises(ConfigurationError, match="did not write"):
        write_demo(out, force=True)
    assert (out / "mine.txt").read_text() == "keep"
    other = Path("other")
    other.mkdir()
    (other / "baseline.jsonl").write_text("mine")
    with pytest.raises(ConfigurationError, match="not written by"):
        write_demo(other, force=True)
    assert (other / "baseline.jsonl").read_text() == "mine"
    Path("file").write_text("x")
    with pytest.raises(ConfigurationError, match="plain directory"):
        write_demo(Path("file"))


def test_transformation_preconditions():
    ok = {"operation": "lookup_order", "scope": "run", "block": "order-record"}
    assert P.reuse_read_and_trim_context(P.BASELINE, **ok) == P.CANDIDATE
    for change, text in (
        ({"operation": "unknown"}, "unknown operation"), ({"operation": "issue_refund"}, "read-only"),
        ({"scope": "process"}, "within one run"), ({"block": "other"}, "known duplicated"),
    ):  # fmt: skip
        with pytest.raises(ConfigurationError, match=text):
            P.reuse_read_and_trim_context(P.BASELINE, **(ok | change))
    with pytest.raises(ConfigurationError, match="nothing to improve"):
        P.reuse_read_and_trim_context(P.CANDIDATE, **ok)
