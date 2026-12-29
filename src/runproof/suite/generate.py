"""Find inputs that expose the faults which the current cases miss. The result is always a draft."""

from __future__ import annotations

import itertools
import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import ConfigurationError
from .mutation import (
    Failed,
    Mutant,
    Observation,
    Subject,
    SuiteStrength,
    decision_mutants,
    default_mutants,
    measure,
    observe_all,
)
from .order import farthest
from .register import Case, Origin, fingerprint

MAX_DOMAIN = 1_000_000
Inputs = Mapping[str, Any]
Goal = tuple[str, tuple[str, ...]]  # a fault, and the tool path on which it must be exposed


@dataclass(frozen=True, slots=True)
class Suggestion:
    """A draft case. ``observed`` is what the agent answers today. It may be wrong, so it is not an expected answer."""

    case: Case
    exposes: tuple[str, ...]
    observed: Any


@dataclass(frozen=True, slots=True)
class Suggestions:
    drafts: tuple[Suggestion, ...]
    before: SuiteStrength
    unresolved: tuple[str, ...]
    unstable: int  # candidates whose answer changed between repeats, so nothing can be concluded from them

    @property
    def cases(self) -> tuple[Case, ...]:
        return tuple(d.case for d in self.drafts)


def sample_domain(domain: Mapping[str, Sequence[Any]], count: int, seed: int = 0) -> list[dict[str, Any]]:
    """Different combinations of the values, all of them if they fit in ``count``."""
    if not domain or any(isinstance(v, (str, bytes)) or not len(v) for v in domain.values()):
        raise ConfigurationError("a domain needs a non-empty list of values for every input")
    size = 1
    for values in domain.values():
        size *= len(values)
    if size > MAX_DOMAIN:
        raise ConfigurationError("the domain has more than a million combinations; give fewer values")
    names = list(domain)
    if size <= count:
        return [dict(zip(names, row, strict=True)) for row in itertools.product(*domain.values())]
    rows = []
    for number in random.Random(seed).sample(range(size), count):  # noqa: S311
        row = {}
        for name in names:
            number, index = divmod(number, len(domain[name]))
            row[name] = domain[name][index]
        rows.append(row)
    return rows


def suggest(
    subject: Subject,
    cases: Sequence[Case],
    *,
    domain: Mapping[str, Sequence[Any]] | None = None,
    candidates: Sequence[Inputs] | None = None,
    mutants: Sequence[Mutant] | None = None,
    equivalent: Sequence[str] = (),
    pool_size: int = 60,
    max_cases: int = 12,
    each_path: bool = True,
    repeats: int = 1,
    workers: int = 1,
    seed: int = 0,
    prefix: str = "draft",
    same: Callable[[Any, Any], bool] = lambda a, b: bool(a == b),
) -> Suggestions:
    """Search ``candidates`` or ``domain`` for inputs on which a missed fault changes the answer.

    No expected answer is needed, because the original and the faulty agent are compared with each other. Pass ``same``
    when two different texts can mean the same answer. With ``each_path``, a fault must be exposed on every tool path
    on which it can be, because the same mistake can sit in two branches of an agent. Without it, once is enough, and
    fewer runs are needed.
    """
    if (domain is None) == (candidates is None):
        raise ConfigurationError("give either a domain or a list of candidates")
    if pool_size < 1 or max_cases < 1:
        raise ConfigurationError("pool_size and max_cases must be at least 1")
    known = {fingerprint(dict(c.inputs), None) for c in cases}
    offered: list[Inputs] = []
    for row in candidates if candidates is not None else sample_domain(domain or {}, pool_size * 10, seed):
        if (mark := fingerprint(dict(row), None)) not in known:
            known.add(mark)
            offered.append(dict(row))
    taken = {c.case_id for c in cases}
    names = (n for i in itertools.count(1) if (n := f"{prefix}-{i:03d}") not in taken)
    origin: Origin = "assistant" if candidates is not None else "mutation"
    pool = [
        Case(next(names), offered[i], origin=origin) for i in farthest(offered, [c.inputs for c in cases], pool_size)
    ]

    if mutants is None:
        chosen = (*default_mutants(subject), *decision_mutants(subject, [*cases, *pool]))
    else:
        chosen = tuple(mutants)
    before = measure(subject, cases, mutants=chosen, equivalent=equivalent, repeats=repeats, workers=workers)
    by_id = {m.mutant_id: m for m in chosen if m.mutant_id not in equivalent}
    path = {c.case_id: c.behavior if each_path else () for c in before.cases}
    caught = {(m.mutant_id, path[c]) for m in before.mutants for c in m.caught_by}
    done = {m for m, _ in caught}
    tried = [m for m in by_id.values() if each_path or m.mutant_id not in done]

    def search(extra: Sequence[Case]) -> tuple[dict[str, set[Goal]], int, dict[str, Any]]:
        found, shaky, seen = _exposed(subject, cases, extra, tried, repeats, workers, same)
        goals = {
            c: {(m, seen[c].behavior if each_path else ()) for m in faults} - caught for c, faults in found.items()
        }
        return goals, shaky, {c: o.answer for c, o in seen.items()}

    goals, unstable, _ = search(pool) if pool and tried else ({}, 0, {})
    # State carries over between cases, so check again with only the picked ones in place.
    order = _cover(goals, max_cases)
    by_name = {c.case_id: c for c in pool}
    final = [by_name[c] for c in order]
    goals, _, answers = search(final) if final else ({}, 0, {})
    drafts = []
    for case_id in _cover(goals, max_cases):
        faults = tuple(sorted({m for m, _ in goals[case_id]}))
        done |= set(faults)
        probes = tuple(sorted({by_id[f].tool or "" for f in faults if by_id[f].operator == "guard-off"}))
        case = Case(case_id, by_name[case_id].inputs, origin=origin, probes=probes)
        drafts.append(Suggestion(case, faults, answers[case_id]))
    return Suggestions(tuple(drafts), before, tuple(m for m in by_id if m not in done), unstable)


def _exposed(
    subject: Subject,
    base: Sequence[Case],
    pool: Sequence[Case],
    mutants: Sequence[Mutant],
    repeats: int,
    workers: int,
    same: Callable[[Any, Any], bool],
) -> tuple[dict[str, set[str]], int, dict[str, Observation]]:
    """For each candidate, the faults that change its answer in most repeats."""
    original, *changed = observe_all(subject, [*base, *pool], [None, *mutants], repeats, workers)

    def equal(a: Any, b: Any) -> bool:
        return bool(a == b) if isinstance(a, Failed) or isinstance(b, Failed) else same(a, b)

    found: dict[str, set[str]] = {}
    seen_first = {}
    shaky = 0
    for offset, case in enumerate(pool, start=len(base)):
        first = original[0][offset].answer
        seen_first[case.case_id] = original[0][offset]
        found[case.case_id] = set()
        if not all(equal(first, s[offset].answer) for s in original[1:]):
            shaky += 1
            continue

        def differs(seen: Observation, answer: Any = first) -> bool:
            return seen.violated or not equal(answer, seen.answer)

        for mutant, sessions in zip(mutants, changed, strict=True):
            if sum(differs(s[offset]) for s in sessions) > repeats // 2:
                found[case.case_id].add(mutant.mutant_id)
    return found, shaky, seen_first


def _cover(exposes: Mapping[str, set[Goal]], limit: int) -> list[str]:
    """The fewest candidates that expose the most faults, chosen greedily, the most useful first."""
    left: set[Goal] = set().union(*exposes.values()) if exposes else set()
    chosen: list[str] = []
    while left and len(chosen) < limit:
        best = max(exposes, key=lambda c: len(exposes[c] & left))  # the first one wins a tie
        chosen.append(best)
        left -= exposes[best]
    return chosen


@dataclass(frozen=True, slots=True)
class Relation:
    """A rule between two answers, for example: another spelling must not change the price."""

    name: str
    change: Callable[[dict[str, Any]], dict[str, Any] | None]
    holds: Callable[[Any, Any], bool] = lambda a, b: bool(a == b)


@dataclass(frozen=True, slots=True)
class Question:
    """A broken relation. About 40% of such alarms were false in a large study, so a person must look."""

    relation: str
    case_id: str
    changed_inputs: Mapping[str, Any]


def check_relations(subject: Subject, cases: Sequence[Case], relations: Sequence[Relation]) -> tuple[Question, ...]:
    """Run each case and its changed version, each in a fresh session."""
    questions = []
    for relation in relations:
        for case in cases:
            changed = relation.change(dict(case.inputs))
            if changed is None:
                continue
            (a,), (b,) = (observe_all(subject, [Case("x", row)], [None], 1)[0][0] for row in (case.inputs, changed))
            if isinstance(a.answer, Failed) or isinstance(b.answer, Failed):
                broken = a.answer != b.answer
            else:
                broken = not relation.holds(a.answer, b.answer)
            if broken:
                questions.append(Question(relation.name, case.case_id, changed))
    return tuple(questions)
