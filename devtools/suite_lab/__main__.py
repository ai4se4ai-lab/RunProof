"""Run the evaluation in docs/test-suite-design.md: python -m devtools.suite_lab [--seeds 30] [--out FILE]"""

from __future__ import annotations

import argparse
import functools
import itertools
import json
import random
import statistics
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any

from runproof.domain.records import QualityOutcome, RunRecord, SpanRecord, ToolInfo
from runproof.suite import (
    Case,
    Mutant,
    Register,
    Session,
    Subject,
    apfd,
    check_health,
    decision_mutants,
    default_mutants,
    measure,
    order_cases,
    sample_domain,
    suggest,
)
from runproof.suite.mutation import observe
from runproof.suite.order import farthest

from .confirm import NEW_LABS
from .subjects import LABS, Lab

METHODS = ("random", "diverse", "coverage", "tools_only", "guided")
SETS = {"development": LABS, "confirmation": NEW_LABS}
ALL_LABS = {lab.name: lab for labs in SETS.values() for lab in labs}


def subject(lab: Lab, fault: str = "") -> Subject:
    def setup() -> Session:
        return Session(*lab.build(fault))

    return Subject(setup, judge=lambda case, answer: bool(answer == lab.oracle(case.inputs)))


def make(lab: Lab, rows: list[Any], prefix: str) -> list[Case]:
    return [Case(f"{prefix}-{i:03d}", dict(r), lab.oracle(r)) for i, r in enumerate(rows)]


@functools.cache
def exposable(name: str) -> tuple[str, ...]:
    """The held-out faults that at least one input in the whole domain exposes."""
    lab = ALL_LABS[name]
    rows = [dict(zip(lab.domain, r, strict=True)) for r in itertools.product(*lab.domain.values())]
    cases = make(lab, rows, "all")
    right = [lab.oracle(r) for r in rows]
    assert [o.answer for o in observe(subject(lab), cases)] == right, "the agent must be correct without a fault"
    return tuple(f for f in lab.faults if [o.answer for o in observe(subject(lab, f), cases)] != right)


@functools.cache
def common_faults(name: str) -> tuple[Mutant, ...]:
    """One list of injected faults per agent, so that the strength of two suites can be compared."""
    lab = ALL_LABS[name]
    return (
        *default_mutants(subject(lab)),
        *decision_mutants(subject(lab), make(lab, sample_domain(lab.domain, 60), "d")),
    )


def detected(lab: Lab, cases: list[Case]) -> dict[str, list[int]]:
    """For each held-out fault, the positions (from 1) of the cases that fail."""
    found = {}
    for fault in exposable(lab.name):
        seen = observe(subject(lab, fault), cases)
        found[fault] = [
            i for i, (c, o) in enumerate(zip(cases, seen, strict=True), 1) if o.answer != lab.oracle(c.inputs)
        ]
    return found


def extras(lab: Lab, seed: int) -> dict[str, list[dict[str, Any]]]:
    """The added inputs of each method. All draw from the same sampled pool and add the same number."""
    smoke = make(lab, lab.smoke, "smoke")
    drafts = suggest(subject(lab), smoke, domain=lab.domain, seed=seed).cases
    count = len(drafts)
    # Ablation: the first version of the method, with tool faults only, filled up with random inputs.
    tools = default_mutants(subject(lab))
    first = suggest(subject(lab), smoke, domain=lab.domain, seed=seed, mutants=tools, each_path=False).cases[:count]
    pool = [r for r in sample_domain(lab.domain, 600, seed) if r not in lab.smoke]
    rng = random.Random(seed)
    rng.shuffle(pool)
    shows = {}
    plain = make(lab, pool, "p")
    for case in plain:  # one fresh session each: behavior that does not depend on neighbours
        shows[case.case_id] = set(observe(subject(lab), [case])[0].behavior)
    seen = {b for o in observe(subject(lab), smoke) for b in o.behavior}
    covering: list[Case] = []
    while len(covering) < count:
        best = max((c for c in plain if c not in covering), key=lambda c: len(shows[c.case_id] - seen))
        covering.append(best)
        seen |= shows[best.case_id]
    return {
        "random": pool[:count],
        "diverse": [pool[i] for i in farthest(pool, lab.smoke, count)],
        "coverage": [dict(c.inputs) for c in covering],
        "tools_only": [dict(c.inputs) for c in first] + pool[: count - len(first)],
        "guided": [dict(c.inputs) for c in drafts],
    }


def one(job: tuple[str, int]) -> dict[str, Any]:
    name, seed = job
    lab = ALL_LABS[name]
    row: dict[str, Any] = {"agent": lab.name, "seed": seed, "faults": len(exposable(lab.name))}
    added = extras(lab, seed)
    row["added"] = len(added["guided"])
    for method, rows in added.items():
        cases = make(lab, [*lab.smoke, *rows], "c")
        hits = detected(lab, cases)
        row[method] = sum(bool(h) for h in hits.values())
        row[f"{method}_missed"] = sorted(f for f, h in hits.items() if not h)
        row[f"{method}_score"] = measure(subject(lab), cases, mutants=common_faults(lab.name)).score
    # Ordering: a realistic suite of smoke, guided and twelve ordinary cases, in a random starting order.
    rng = random.Random(1000 + seed)
    ordinary = rng.sample([r for r in sample_domain(lab.domain, 600, seed) if r not in lab.smoke], 12)
    cases = make(lab, [*lab.smoke, *added["guided"], *ordinary], "c")
    rng.shuffle(cases)
    strength = measure(subject(lab), cases, mutants=common_faults(lab.name))
    by_id = {c.case_id: c for c in cases}

    def score(order: list[Case]) -> float:
        hits = detected(lab, order)
        return apfd([h[0] if h else None for h in hits.values()], len(order))

    row["apfd_ordered"] = score([by_id[i] for i in order_cases(cases, goal="failures", strength=strength)])
    row["apfd_no_faults"] = score([by_id[i] for i in order_cases(cases, goal="failures")])  # diversity only
    row["apfd_random"] = statistics.mean(score(rng.sample(cases, len(cases))) for _ in range(20))
    return row


def interval(values: list[float], seed: int = 1) -> tuple[float, float, float]:
    """Mean with a 95% percentile bootstrap interval."""
    rng = random.Random(seed)
    means = sorted(statistics.mean(rng.choices(values, k=len(values))) for _ in range(5000))
    return statistics.mean(values), means[124], means[4874]


def ranks(values: list[float]) -> list[float]:
    order = sorted(values)
    return [(order.index(v) + len(order) - 1 - order[::-1].index(v)) / 2 for v in values]


def noise(lab: Lab, seeds: int) -> dict[str, Any]:
    """H5: a mutant that changes nothing must not be caught, although the agent is sometimes wrong at random."""
    rows = {}
    for rate in (0.02, 0.05, 0.1):
        for repeats in (1, 3, 5):
            false = total = real = checked = 0
            for seed in range(seeds):
                rng = random.Random(f"{seed}-{rate}-{repeats}")

                def noisy(fault: str = "", rng: random.Random = rng, rate: float = rate) -> Session:
                    agent, tools, guards = lab.build(fault)
                    return Session(lambda q, t: "garbled" if rng.random() < rate else agent(q, t), tools, guards)

                cases = make(lab, extras_cache[seed], "c")
                twins = [Mutant.custom(f"same-{i}", noisy) for i in range(10)]
                faults = [Mutant.custom(f, lambda f=f: noisy(f)) for f in exposable(lab.name)]
                judge = subject(lab).judge
                strength = measure(Subject(noisy, judge), cases, mutants=[*twins, *faults], repeats=repeats)
                false += sum(m.label == "caught" for m in strength.mutants[:10])
                total += 10
                real += sum(m.label == "caught" for m in strength.mutants[10:])
                checked += len(exposable(lab.name))
            rows[f"noise {rate:.0%}, {repeats} repeats"] = {"false": false / total, "real": real / checked}
    return rows


extras_cache: dict[int, list[Any]] = {}


def record(case: Case, answer_ok: bool, calls: list[tuple[str, str]], number: int) -> RunRecord:
    from datetime import datetime, timezone

    spans = tuple(
        SpanRecord(f"{number:08x}{i:08x}", None, n, "tool", i, 1, status, tool=ToolInfo())  # type: ignore[arg-type]
        for i, (n, status) in enumerate(calls)
    )
    return RunRecord(
        f"{number:032x}", "lab", "answer", datetime(2026, 1, 1, tzinfo=timezone.utc), 1, "ok", case_id=case.case_id,
        repetition_id=str(number), variant="baseline", quality=QualityOutcome(answer_ok), spans=spans,
    )  # fmt: skip


def health(labs: tuple[Lab, ...], seeds: int) -> dict[str, Any]:
    """H6: plant one problem in some cases of a healthy register, and see what is reported."""
    kinds = ("broken", "flaky", "drifted", "edited", "overdue", "not_run", "unregistered", "none")
    hits = dict.fromkeys(kinds, 0)
    planted = dict.fromkeys(kinds, 0)
    wrong = reported = 0
    for seed in range(seeds):
        for lab in labs:
            rng = random.Random(f"{lab.name}-{seed}")
            rows = rng.sample(sample_domain(lab.domain, 600, 0), 24)
            cases, runs, truth = [], [], {}
            for number, row in enumerate(rows):
                kind = rng.choice(kinds)
                draft = Case(f"case-{number:03d}", row)
                shown = observe(subject(lab), [draft])[0].behavior
                calls: list[tuple[str, str]] = []
                agent, tools, guards = lab.build("")
                session = Session(agent, {n: _named(calls, n, t, guards.get(n)) for n, t in tools.items()})
                observe(Subject(lambda s=session: s), [draft])
                kept = shown
                if kind == "unregistered":
                    runs.append(record(draft, True, calls, seed * 1000 + number * 10))
                    planted[kind] += 1
                    truth[draft.case_id] = kind
                    continue
                day = date(2025, 1, 1) if kind == "overdue" else date(2026, 12, 1)
                register = Register((draft,)).approve(
                    draft.case_id, by="r", on=day, expected=lab.oracle(row), behavior=kept
                )
                case = register.cases[0]
                if kind == "edited":
                    from dataclasses import replace

                    case = replace(case, expected="another answer")
                cases.append(case)
                planted[kind] += 1
                truth[case.case_id] = kind
                if kind == "not_run":
                    continue
                if kind == "drifted":
                    calls = [*calls, ("new_tool", "ok")]
                results = {"broken": [False] * 3, "flaky": [True, False, True]}.get(kind, [True] * 3)
                runs += [record(case, ok, calls, seed * 1000 + number * 10 + i) for i, ok in enumerate(results)]
            found = check_health(Register(tuple(cases)), runs, today=date(2026, 12, 28), max_age_days=180)
            for finding in found:
                reported += 1
                if truth.get(finding.subject) == finding.code:
                    hits[finding.code] += 1
                else:
                    wrong += 1
    real = [k for k in kinds if k != "none"]
    return {
        "recall": {k: hits[k] / planted[k] for k in real},
        "precision": 1 - wrong / reported,
        "healthy_cases": planted["none"],
        "planted": sum(planted[k] for k in real),
    }


def _named(calls: list[tuple[str, str]], name: str, tool: Any, guard: Any) -> Any:
    def call(*args: Any) -> Any:
        refused = guard is not None and not guard(*args)
        calls.append((name, "error" if refused else "ok"))
        if refused:
            raise PermissionError
        return tool(*args)

    return call


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m devtools.suite_lab", description=__doc__)
    parser.add_argument("--seeds", type=int, default=30)
    parser.add_argument("--set", choices=list(SETS), default="confirmation")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    labs = SETS[args.set]
    jobs = [(lab.name, s) for lab in labs for s in range(args.seeds)]
    with ProcessPoolExecutor(args.workers) as pool:
        rows = list(pool.map(one, jobs))
    result: dict[str, Any] = {"set": args.set, "seeds": args.seeds, "agents": {}, "rows": rows}
    for lab in labs:
        mine = [r for r in rows if r["agent"] == lab.name]
        smoke = make(lab, lab.smoke, "s")
        result["agents"][lab.name] = {
            "faults": len(exposable(lab.name)), "injected": len(common_faults(lab.name)),
            "smoke": sum(bool(h) for h in detected(lab, smoke).values()),
            "smoke_score": measure(subject(lab), smoke, mutants=common_faults(lab.name)).score,
            "added": statistics.mean(r["added"] for r in mine),
            **{m: statistics.mean(r[m] / r["faults"] for r in mine) for m in METHODS},
            **{f"{m}_score": statistics.mean(r[f"{m}_score"] for r in mine) for m in METHODS},
        }  # fmt: skip
    # Pair by seed over all four agents, so that one agent's many seeds do not look like independent agents.
    by_seed = [[r for r in rows if r["seed"] == s] for s in range(args.seeds)]
    share = {m: [sum(r[m] for r in g) / sum(r["faults"] for r in g) for g in by_seed] for m in METHODS}
    result["overall"] = {m: interval(v) for m, v in share.items()}
    result["guided_minus"] = {
        m: interval([a - b for a, b in zip(share["guided"], share[m], strict=True)]) for m in METHODS[:-1]
    }
    x = [r[f"{m}_score"] for r in rows for m in METHODS]
    y = [r[m] / r["faults"] for r in rows for m in METHODS]
    result["rank_correlation"] = statistics.correlation(ranks(x), ranks(y))
    result["rank_correlation_by_agent"] = {
        lab.name: statistics.correlation(
            ranks([r[f"{m}_score"] for r in rows if r["agent"] == lab.name for m in METHODS]),
            ranks([r[m] / r["faults"] for r in rows if r["agent"] == lab.name for m in METHODS]),
        )
        for lab in labs
    }
    for name in ("random", "no_faults"):
        gain = [statistics.mean(r["apfd_ordered"] - r[f"apfd_{name}"] for r in g) for g in by_seed]
        result[f"apfd_gain_over_{name}"] = interval(gain)
    result["apfd"] = {n: statistics.mean(r[f"apfd_{n}"] for r in rows) for n in ("ordered", "no_faults", "random")}
    missed: dict[str, int] = {}
    for r in rows:
        for fault in r["guided_missed"]:
            missed[f"{r['agent']}.{fault}"] = missed.get(f"{r['agent']}.{fault}", 0) + 1
    result["guided_missed"] = dict(sorted(missed.items(), key=lambda kv: -kv[1]))
    for seed in range(args.seeds):
        extras_cache[seed] = [*labs[0].smoke, *extras(labs[0], seed)["guided"]]
    result["noise"] = noise(labs[0], args.seeds)
    result["health"] = health(labs, args.seeds)
    if args.out:
        args.out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    json.dump({k: v for k, v in result.items() if k != "rows"}, sys.stdout, indent=1)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
