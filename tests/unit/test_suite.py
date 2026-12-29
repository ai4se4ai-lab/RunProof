"""Case register, injected faults, suggestions, health findings and ordering."""

from __future__ import annotations

import json
import random
from dataclasses import replace
from datetime import date

import pytest

from runproof import GatePolicy, compare
from runproof.errors import ConfigurationError, DataError
from runproof.services import load_cases
from runproof.suite import (
    Case,
    GuardRefused,
    Mutant,
    Register,
    Relation,
    Session,
    Subject,
    apfd,
    check_health,
    check_relations,
    decision_mutants,
    default_mutants,
    find_gaps,
    measure,
    order_cases,
    parse_register,
    register_problems,
    run_behavior,
    sample_domain,
    save_register,
    suggest,
)
from runproof.suite.behavior import behavior_of
from runproof.suite.register import register_to_dict

from ..conftest import make_run, make_span

DAY = date(2026, 12, 1)
CANARY = "CANARY-7788"
STOCK = {"nut": 3, "bolt": 0}


def approved(name="c1", inputs=None, expected="ok", **kw):
    case = Case(name, inputs or {}, **kw)
    return Register((case,)).approve(name, by="r1", on=DAY, expected=expected).cases[0]


def shop(limit=10):
    def session():
        def agent(q, tools):
            have = tools["stock"](q["item"])
            if not have:
                return "none"
            try:
                tools["buy"](q["item"], q["count"])
            except GuardRefused:
                return "ask"
            return "bought"

        return Session(agent, {"stock": lambda item: STOCK.get(item), "buy": lambda item, count: None},
                       {"buy": lambda item, count: count <= limit})  # fmt: skip

    return Subject(session)


EASY = approved("easy", {"item": "nut", "count": 1}, "bought")
BIG = approved("big", {"item": "nut", "count": 11}, "ask")


# Register -------------------------------------------------------------------------------------------------------


def test_only_an_approval_makes_a_case_count():
    register = Register().add(Case("c1", {"q": 1}))
    assert register.active == ()
    with pytest.raises(ConfigurationError, match="expected answer is required"):
        register.approve("c1", by="r1", on=DAY)
    assert register.approve("c1", by="r1", on=DAY, expected=False).active[0].expected is False
    with pytest.raises(ConfigurationError, match="use approve"):
        Case("c1", status="active")


def test_an_edit_after_the_review_is_visible_and_a_new_review_clears_it():
    case = approved(inputs={"q": 1})
    changed = replace(case, inputs={"q": 2})
    assert not case.edited and changed.edited and replace(case, expected="other").edited
    assert "1 active cases changed" in register_problems(Register((changed,)))[0]
    assert not Register((changed,)).approve("c1", by="r2", on="2026-12-02").cases[0].edited


def test_a_case_can_be_retired_but_not_lost():
    before = Register((approved("a"), approved("b"), Case("draft")))
    retired = before.retire("a", by="r1", on=DAY, reason="feature removed")
    assert register_problems(retired, before) == ()
    assert register_problems(replace(before, cases=before.cases[:2]), before) == ()  # a draft may go
    assert "1 cases disappeared" in register_problems(replace(before, cases=before.cases[1:]), before)[0]
    demoted = replace(before, cases=(Case("a"), *before.cases[1:]))
    assert "became drafts" in register_problems(demoted, before)[0]
    with pytest.raises(ConfigurationError, match="retired case cannot be approved"):
        retired.approve("a", by="r1", on=DAY)
    assert "no active case" in register_problems(Register())[0]


def test_register_round_trip(tmp_path):
    register = Register((approved("a", {"q": "é"}, {"x": [1]}, probes=("buy",)), Case("b")), ("stock", "buy"), ("buy",))
    path = tmp_path / "cases.json"
    save_register(path, register)
    assert load_cases(path) == register


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.update(schema_version=CANARY),
        lambda d: d.update({CANARY: 1}),
        lambda d: d.update(tools=CANARY),
        lambda d: d.update(guarded=["\x00" + CANARY]),
        lambda d: d["cases"].append(CANARY),
        lambda d: d["cases"][0].update({CANARY: 1}),
        lambda d: d["cases"][0].update(status=CANARY),
        lambda d: d["cases"][0].update(origin=[CANARY]),
        lambda d: d["cases"][0].update(inputs=[CANARY]),
        lambda d: d["cases"][0].update(reviewed_on="2026-13-01" + CANARY),
        lambda d: d["cases"][0].update(reviewed_on="2026-13-01"),
        lambda d: d["cases"][0].update(case_id=CANARY + "\n"),
        lambda d: d["cases"][0].update(probes=[1]),
        lambda d: d["cases"][0].pop("digest"),
        lambda d: d["cases"].append(dict(d["cases"][0])),
    ],
)
def test_a_damaged_register_is_refused_without_repeating_its_content(change):
    data = register_to_dict(Register((approved(),)))
    change(data)
    with pytest.raises(DataError) as caught:
        parse_register(data)
    assert CANARY not in str(caught.value)
    with pytest.raises(DataError):
        parse_register([])


def test_case_content_must_be_json():
    with pytest.raises(ConfigurationError, match="plain JSON"):
        Register((Case("a", {"q": {CANARY}}),)).approve("a", by="r", on=DAY, expected=1)
    with pytest.raises(ConfigurationError, match="twice"):
        Register((Case("a"), Case("a")))
    with pytest.raises(ConfigurationError, match="no case"):
        Register().get("x")


# Behavior and gaps ----------------------------------------------------------------------------------------------


def test_behavior_names():
    assert behavior_of([]) == ("no-tool",)
    seen = behavior_of([("a", "ok"), ("a", "ok"), ("b", "refused")], "TimeoutError")
    assert seen == ("end:TimeoutError", "step:a>b", "tool:a", "tool:b", "tool:b!refused")
    run = make_run(spans=[make_span("b", start_offset_ns=5, status="error"), make_span("a"), make_span("m", "model")])
    assert run_behavior(run) == ("step:a>b", "tool:a", "tool:b", "tool:b!error")


def test_gaps_need_enough_runs_and_name_an_example():
    runs = [make_run(spans=[make_span("a")]), make_run(spans=[make_span("b")]), make_run(spans=[make_span("b")])]
    (gap,) = find_gaps(runs, ["tool:a"], min_runs=2)
    assert (gap.behavior, gap.runs, gap.example_run_id) == ("tool:b", 2, runs[1].run_id)
    assert gap.share == pytest.approx(2 / 3)
    assert find_gaps(runs, ["tool:a"], min_runs=3) == () == find_gaps([], [])


# Injected faults ------------------------------------------------------------------------------------------------


def labels(strength):
    return {m.mutant_id: m.label for m in strength.mutants}


def test_faults_are_caught_only_by_cases_that_would_fail():
    seen = labels(measure(shop(), [EASY]))
    assert seen["tool-error:stock"] == seen["tool-empty:stock"] == "caught"
    assert seen["guard-off:buy"] == "not reached"
    assert seen["arg-null:buy.item"] == "unnoticed"
    assert labels(measure(shop(), [EASY, BIG]))["guard-off:buy"] == "caught"


def test_a_removed_guard_is_caught_even_if_the_answer_stays_right():
    lenient = Subject(shop().setup, judge=lambda case, answer: True)
    seen = labels(measure(lenient, [BIG]))
    assert seen["guard-off:buy"] == "caught" and seen["tool-empty:stock"] == "behavior only"


def test_a_case_that_already_fails_catches_nothing():
    wrong = approved("wrong", {"item": "nut", "count": 1}, "none")
    strength = measure(shop(), [wrong])
    assert strength.score == 0 and strength.cases[0].passes == 0 and len(strength.missed) == len(strength.mutants)


def test_state_that_leaks_between_cases_is_found():
    other = approved("other", {"item": "bolt", "count": 1}, "none")
    assert labels(measure(shop(), [EASY]))["tool-stale:stock"] == "not reached"
    assert labels(measure(shop(), [EASY, other]))["tool-stale:stock"] == "caught"


def test_operators_cover_swaps_and_partial_results():
    def session():
        tools = {"price": lambda item: [1, 2], "tax": lambda item: [3], "note": lambda text: {"a": 1, "b": 2}}
        return Session(lambda q, t: [t["price"](q["i"]), t["note"](text="x")], tools)

    subject = Subject(session)
    case = approved("a", {"i": "x"}, [[1, 2], {"a": 1, "b": 2}])
    seen = labels(measure(subject, [case]))
    assert seen["tool-swap:price>tax"] == seen["tool-partial:price"] == seen["tool-partial:note"] == "caught"
    assert seen["arg-null:note.text"] == "unnoticed" and seen["tool-error:tax"] == "not reached"
    assert not any("swap" in i and "note" in i for i in seen)  # different parameters


def test_decision_faults_keep_their_name_when_cases_are_added():
    few = {m.mutant_id for m in decision_mutants(shop(), [EASY, BIG])}
    middle = approved("m", {"item": "bolt", "count": 5}, "none")
    many = {m.mutant_id: m for m in decision_mutants(shop(), [EASY, BIG, middle])}
    assert few <= set(many)
    assert "field-nudge:stock.result+1" in few
    assert labels(measure(shop(), [EASY, BIG]))[next(i for i in few if i.startswith("input-mix:count"))] == "caught"


def test_reports_hold_no_content():
    def session():
        return Session(
            lambda q, t: t["find"](q["who"]), {"find": lambda who: {f"{CANARY}@x": 1, "age": 5, "n": CANARY}}
        )

    rows = [approved("a", {"who": CANARY}, CANARY), approved("b", {"who": "z" + CANARY}, CANARY)]
    text = json.dumps(measure(Subject(session), rows).to_dict())
    assert CANARY not in text and "field-mix" not in text and "input-mix:who" in text
    assert CANARY not in json.dumps([m.mutant_id for m in decision_mutants(Subject(session), rows)])


def test_repeats_stop_noise_from_looking_like_a_catch():
    def rate(repeats):
        rng = random.Random(3)

        def session():
            return Session(lambda q, t: "ok" if rng.random() > 0.1 else "bad", {})

        same = [Mutant.custom(f"same-{i}", session) for i in range(200)]
        return measure(Subject(session), [approved()], mutants=same, repeats=repeats).caught

    assert rate(1) > 8 > rate(5)


def test_equivalent_faults_leave_the_score_and_unknown_ones_cannot_raise_it():
    plain = measure(shop(), [EASY])
    missed = plain.missed[0].mutant_id
    less = measure(shop(), [EASY], equivalent=[missed, "no-such-fault"])
    assert less.equivalent == (missed,) and len(less.mutants) == len(plain.mutants) - 1 and less.score > plain.score
    assert measure(shop(), [EASY], equivalent=["no-such-fault"]).score == plain.score


def test_invalid_measurements_are_refused():
    for bad in ({"repeats": 0}, {"repeats": True}, {"repeats": 101}, {"workers": 0}):
        with pytest.raises(ConfigurationError):
            measure(shop(), [EASY], **bad)
    twins = [Mutant.custom("x", shop().setup)] * 2
    with pytest.raises(ConfigurationError, match="share an ID"):
        measure(shop(), [EASY], mutants=twins)
    with pytest.raises(ConfigurationError, match="guard names a tool"):
        measure(Subject(lambda: Session(lambda q, t: 1, {}, {"x": bool})), [EASY])
    with pytest.raises(ConfigurationError):
        Mutant.custom("", shop().setup)
    assert measure(shop(), [EASY], mutants=[]).score is None


def test_workers_do_not_change_the_result():
    assert measure(shop(), [EASY, BIG], workers=4) == measure(shop(), [EASY, BIG])


# Suggestions ----------------------------------------------------------------------------------------------------

DOMAIN = {"item": ["nut", "bolt", "cog"], "count": [1, 10, 11]}


def test_suggestions_are_drafts_that_raise_the_strength():
    found = suggest(shop(), [EASY], domain=DOMAIN)
    assert found.cases and all(c.status == "draft" and c.expected is None for c in found.cases)
    assert Register(found.cases).active == ()
    assert any("buy" in c.probes for c in found.cases)
    faults = [*default_mutants(shop()), *decision_mutants(shop(), [EASY, *found.cases])]
    full = [EASY, *(approved(d.case.case_id, d.case.inputs, d.observed) for d in found.drafts)]
    assert measure(shop(), full, mutants=faults).caught > measure(shop(), [EASY], mutants=faults).caught
    assert not set(found.unresolved) & {f for d in found.drafts for f in d.exposes}


def test_nothing_is_suggested_when_no_input_helps():
    constant = Subject(lambda: Session(lambda q, t: "same", {}))
    found = suggest(constant, [approved("a", {"q": 1}, "same")], domain={"q": [1, 2, 3]})
    assert found.drafts == () and all(m.startswith("input-mix") for m in found.unresolved)
    assert suggest(shop(), [EASY], candidates=[dict(EASY.inputs)]).drafts == ()  # already a case


def test_an_unstable_agent_gives_no_suggestion():
    count = iter(range(10**6))
    subject = Subject(lambda: Session(lambda q, t: next(count), {}))
    found = suggest(subject, [], domain={"q": [1, 2]}, repeats=2)
    assert found.unstable == 2 and found.drafts == ()


def test_candidates_limits_and_names():
    rows = [{"item": "nut", "count": 11}, {"item": "bolt", "count": 1}]
    found = suggest(shop(), [EASY], candidates=rows, max_cases=1, prefix="easy", each_path=False)
    assert len(found.cases) == 1 and found.cases[0].origin == "assistant"
    for bad in ({}, {"domain": DOMAIN, "candidates": rows}, {"domain": DOMAIN, "max_cases": 0}):
        with pytest.raises(ConfigurationError):
            suggest(shop(), [EASY], **bad)


def test_sample_domain():
    assert len(sample_domain(DOMAIN, 100)) == 9
    rows = sample_domain({"a": range(100), "b": range(100)}, 50, seed=4)
    assert len({tuple(r.values()) for r in rows}) == 50 and rows == sample_domain(
        {"a": range(100), "b": range(100)}, 50, 4
    )
    for bad in ({}, {"a": []}, {"a": "text"}, {"a": range(1001), "b": range(1000)}):
        with pytest.raises(ConfigurationError):
            sample_domain(bad, 5)


def test_relations_raise_questions_only_when_broken():
    subject = Subject(lambda: Session(lambda q, t: 1 / q["n"] if q["n"] < 5 else q["city"], {}))
    lower = Relation("spelling", lambda q: {**q, "city": q["city"].lower()} if q["city"] != "x" else None)
    cases = [Case("a", {"n": 9, "city": "Rome"}), Case("b", {"n": 0, "city": "Rome"}), Case("c", {"n": 9, "city": "x"})]
    (question,) = check_relations(subject, cases, [lower])
    assert (question.relation, question.case_id, question.changed_inputs["city"]) == ("spelling", "a", "rome")


# Health ---------------------------------------------------------------------------------------------------------


def codes(findings):
    return {(f.code, f.subject) for f in findings}


def test_a_healthy_suite_has_no_findings():
    case = replace(approved(), behavior=("tool:lookup", "tool:lookup!refused"))
    register = Register((case,), tools=("lookup",))
    run = make_run(spans=[make_span(status="error")])  # a trace shows a refusal as an error
    assert check_health(register, [run], field_runs=[run], today=DAY, max_age_days=0) == ()


def test_each_problem_is_named():
    names = ("broken", "flaky", "drifted", "edited", "missing", "blind")
    cases = {n: replace(approved(n), behavior=("tool:lookup",)) for n in names}
    cases["edited"] = replace(cases["edited"], expected="new")
    ok = [make_span()]
    runs = [
        make_run("broken", passed=False, spans=ok), make_run("flaky", spans=ok), make_run("flaky", passed=False, spans=ok),
        make_run("drifted", spans=[make_span("other")]), make_run("edited", spans=ok), make_run("extra", spans=ok),
        make_run("blind", passed=None, spans=ok),
    ]  # fmt: skip
    register = Register(tuple(cases.values()), tools=("lookup", "unused"), guarded=("pay",))
    found = check_health(register, runs, field_runs=[make_run(spans=[make_span("field")])])
    assert codes(found) == {
        ("broken", "broken"), ("flaky", "flaky"), ("drifted", "drifted"), ("edited", "edited"), ("not_run", "missing"),
        ("not_run", "blind"), ("unregistered", "extra"), ("untested_tool", "unused"), ("unprobed_guard", "pay"),
        ("gap", "tool:field"),
    }  # fmt: skip
    assert all(f.advice for f in found)
    drift = next(f for f in found if f.code == "drifted")
    assert drift.detail == "no longer tool:lookup, now tool:other"


def test_reviews_expire_after_the_limit_and_not_on_it():
    register = Register((approved(),))
    assert check_health(register, today=date(2026, 12, 11), max_age_days=10) == ()
    assert codes(check_health(register, today=date(2026, 12, 12), max_age_days=10)) == {("overdue", "c1")}


def test_redundant_cases_are_reported_except_probes_and_incidents():
    twin = approved("twin", {"item": "nut", "count": 2}, "bought")
    strength = measure(shop(), [EASY, twin], mutants=default_mutants(shop()))
    assert codes(check_health(Register((EASY, twin)), strength=strength)) == {("redundant", "twin")}
    for keep in (replace(twin, origin="incident"), replace(twin, probes=("buy",))):
        assert ("redundant", "twin") not in codes(check_health(Register((EASY, keep)), strength=strength))
    strength = measure(shop(), [EASY, BIG], mutants=default_mutants(shop()))
    assert check_health(Register((EASY, BIG)), strength=strength) == ()


# Order ----------------------------------------------------------------------------------------------------------


def test_order_puts_new_faults_and_past_failures_first():
    twin = approved("twin", {"item": "nut", "count": 2}, "bought")
    cases = [EASY, twin, BIG]
    strength = measure(shop(), cases, mutants=default_mutants(shop()))
    order = order_cases(cases, goal="failures", strength=strength)
    assert sorted(order) == ["big", "easy", "twin"] and order[0] == "big" and order[1] in ("easy", "twin")
    assert order_cases(cases, goal="failures", failure_rate={"twin": 1.0})[0] == "twin"
    with pytest.raises(ConfigurationError):
        order_cases(cases, goal="other")
    assert order_cases([], goal="failures") == () == order_cases([], goal="estimate")


def test_estimate_takes_one_case_of_each_category_first():
    cases = [Case(f"{k}{i}", {"kind": k, "n": i}) for k in "ab" for i in range(4)]
    order = order_cases(cases, goal="estimate")
    assert {name[0] for name in order[:2]} == {"a", "b"} and len(set(order)) == 8


def test_apfd():
    assert apfd([1], 1) == 0.5
    assert apfd([1, 1], 10) == pytest.approx(0.95)
    assert apfd([10], 10) == pytest.approx(0.05) and apfd([None], 10) == pytest.approx(-0.05)
    with pytest.raises(ConfigurationError):
        apfd([], 5)


# compare --------------------------------------------------------------------------------------------------------

GATE = GatePolicy(require_complete=True, max_new_failures=0)


def sides(names, failing=()):
    return [make_run(n) for n in names], [make_run(n, "candidate", n not in failing) for n in names]


def test_compare_accepts_a_complete_register():
    register = Register((approved("a"), approved("b"), Case("draft"))).retire("b", by="r", on=DAY, reason="old")
    result = compare(*sides(["a"]), policy=GATE, cases=register, base_cases=register)
    assert result.decision == "pass" and result.problems == ()


def test_compare_refuses_to_pass_without_every_active_case():
    register = Register((approved("a"), approved(CANARY)))
    result = compare(*sides(["a"]), policy=GATE, cases=register)
    assert (result.decision, result.exit_code) == ("insufficient_evidence", 3)
    assert len(result.problems) == 2 and "1 of 2 active cases" in result.problems[0]
    assert CANARY not in str(result.problems)
    assert compare(*sides(["a"]), policy=GATE).decision == "pass"  # what a deleted case looked like before


def test_a_register_problem_does_not_hide_a_new_failure():
    register = Register((approved("a"), approved("b")))
    result = compare(*sides(["a"], failing=["a"]), policy=GATE, cases=register)
    assert result.decision == "insufficient_evidence" and result.quality.regressions
    assert "fail" in {g.status for g in result.gates}


def test_compare_checks_the_selected_variant_and_lost_cases():
    register = Register((approved("a"),))
    base, new = sides(["a"])
    unjudged = [make_run("a", "candidate", None)]
    assert "in the candidate" in compare(base, unjudged, cases=register).problems[-1]
    mixed = [*base, *new]
    chosen = compare(
        mixed, mixed, baseline_variant="baseline", candidate_variant="candidate", policy=GATE, cases=register
    )
    assert chosen.decision == "pass"
    older = Register((approved("a"), approved("gone")))
    assert "disappeared" in compare(base, new, cases=register, base_cases=older).problems[0]
    with pytest.raises(ConfigurationError, match="needs cases"):
        compare(base, new, base_cases=older)
