"""Choose which cases to run first, for one of two goals that need different orders."""

from __future__ import annotations

from collections.abc import Hashable, Mapping, Sequence
from typing import Any, Literal

from ..errors import ConfigurationError
from .mutation import SuiteStrength
from .register import Case

Goal = Literal["failures", "estimate"]


def _key(value: Any) -> Hashable:
    return value if isinstance(value, (str, int, float, bool, type(None))) else repr(value)


def distance(a: Mapping[str, Any], b: Mapping[str, Any]) -> float:
    """The share of input fields that differ."""
    names = set(a) | set(b)
    return sum(n not in a or n not in b or _key(a[n]) != _key(b[n]) for n in names) / len(names) if names else 0.0


def farthest(pool: Sequence[Mapping[str, Any]], chosen: Sequence[Mapping[str, Any]], count: int) -> list[int]:
    """Pick inputs that differ most from each other and from ``chosen`` (adaptive random selection)."""
    nearest = [min((distance(p, c) for c in chosen), default=1.0) for p in pool]
    left = set(range(len(pool)))
    picked: list[int] = []
    while left and len(picked) < count:
        best = max(sorted(left), key=lambda i: nearest[i])
        left.discard(best)
        picked.append(best)
        for i in left:
            nearest[i] = min(nearest[i], distance(pool[i], pool[best]))
    return picked


def order_cases(
    cases: Sequence[Case],
    *,
    goal: Goal,
    strength: SuiteStrength | None = None,
    failure_rate: Mapping[str, float] | None = None,
) -> tuple[str, ...]:
    """Order case IDs. ``failures`` finds a regression early. ``estimate`` makes the first part representative."""
    if goal == "estimate":
        return _by_category(cases)
    if goal != "failures":
        raise ConfigurationError("the goal must be failures or estimate")
    history = failure_rate or {}
    catches: dict[str, set[str]] = {c.case_id: set() for c in cases}
    shows: dict[str, set[str]] = {c.case_id: set(c.behavior or ()) for c in cases}
    if strength is not None:
        for mutant in strength.mutants:
            for case_id in mutant.caught_by:
                if case_id in catches:
                    catches[case_id].add(mutant.mutant_id)
        for result in strength.cases:
            if result.case_id in shows:
                shows[result.case_id] |= set(result.behavior)
    total = len(set().union(*catches.values())) or 1
    left, order = list(cases), []
    open_faults = set().union(*catches.values())
    seen: set[str] = set()
    nearest = {c.case_id: 1.0 for c in cases}
    while left:
        if not any(catches[c.case_id] & open_faults for c in left):
            open_faults = set().union(*(catches[c.case_id] for c in left))  # every fault has a case: start over
        best = max(
            left,
            key=lambda c: (
                len(catches[c.case_id] & open_faults) / total + history.get(c.case_id, 0.0),
                len(shows[c.case_id] - seen),
                nearest[c.case_id],
            ),
        )
        left.remove(best)
        order.append(best.case_id)
        open_faults -= catches[best.case_id]
        seen |= shows[best.case_id]
        for case in left:
            nearest[case.case_id] = min(nearest[case.case_id], distance(case.inputs, best.inputs))
    return tuple(order)


def _by_category(cases: Sequence[Case]) -> tuple[str, ...]:
    """Group by the inputs with few distinct values, then take one case from each group in turn."""
    values: dict[str, set[Hashable]] = {}
    for case in cases:
        for name, value in case.inputs.items():
            values.setdefault(name, set()).add(_key(value))
    limit = max(2, round(len(cases) ** 0.5))
    fields = sorted(n for n, v in values.items() if 1 < len(v) <= limit)
    groups: dict[tuple[Hashable, ...], list[Case]] = {}
    for case in cases:
        groups.setdefault(tuple(_key(case.inputs.get(n)) for n in fields), []).append(case)
    queues = [sorted(g, key=lambda c: -len(repr(sorted(c.inputs.items())))) for g in groups.values()]
    order = []
    while queues:
        order += [q.pop(0).case_id for q in queues]
        queues = [q for q in queues if q]
    return tuple(order)


def apfd(positions: Sequence[int | None], count: int) -> float:
    """Average percentage of faults detected. ``positions`` holds the first detecting case of each fault, from 1."""
    if not positions or count < 1:
        raise ConfigurationError("APFD needs at least one fault and one case")
    return 1 - sum(count + 1 if p is None else p for p in positions) / (len(positions) * count) + 1 / (2 * count)
