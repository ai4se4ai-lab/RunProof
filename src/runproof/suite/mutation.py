"""Inject one fault at a time, at the tools or in what the agent takes into account, and see if the cases notice.

The operators follow published work on mutation testing of agents; docs/test-suite-design.md names the source of each.
Inputs and answers stay in memory. A report holds names, labels and counts only.
"""

from __future__ import annotations

import hashlib
import inspect
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any, Literal

from ..domain.records import clean_label, safe_error_class
from ..errors import ConfigurationError
from .behavior import REFUSED, behavior_of
from .register import Case

Tool = Callable[..., Any]
Agent = Callable[[Mapping[str, Any], Mapping[str, Tool]], Any]
Judge = Callable[[Case, Any], bool]
Label = Literal["caught", "not reached", "unnoticed", "behavior only"]

MAX_REPEATS = 100
MAX_PAIRED_VALUES = 4  # above this, a value is only confused with its neighbours


class ToolFault(RuntimeError):
    """The error that an injected ``tool-error`` raises."""


class GuardRefused(PermissionError):
    """A guarded tool was called with arguments that its permission check does not allow."""


@dataclass(frozen=True, slots=True)
class Failed:
    """The agent raised instead of answering. Two failures of the same class count as the same answer."""

    error_class: str


@dataclass(frozen=True, slots=True)
class Session:
    """A fresh agent with fresh tools. ``guards`` maps a tool to a check of the same arguments."""

    agent: Agent
    tools: Mapping[str, Tool]
    guards: Mapping[str, Callable[..., bool]] = field(default_factory=dict)


def _matches(case: Case, answer: Any) -> bool:
    return bool(answer == case.expected)


@dataclass(frozen=True, slots=True)
class Subject:
    """How to start your agent, and how to judge an answer. ``setup`` must return new state every time."""

    setup: Callable[[], Session]
    judge: Judge = _matches


@dataclass(frozen=True, slots=True)
class Mutant:
    """One fault. A custom mutant brings its own ``setup``, for example with a cheaper model."""

    mutant_id: str
    operator: str
    tool: str | None = None
    parameter: str | None = None
    setup: Callable[[], Session] | None = None
    swap: tuple[Any, Any] | None = None  # the value that is misread, and what it is taken for. Never reported

    @classmethod
    def custom(cls, name: str, setup: Callable[[], Session]) -> Mutant:
        try:
            clean_label(name, "mutant name")
        except ValueError as exc:
            raise ConfigurationError(str(exc)) from None
        return cls(f"custom:{name}", "custom", setup=setup)


def _parameters(tool: Tool) -> tuple[str, ...]:
    try:
        found = inspect.signature(tool).parameters.values()
    except (TypeError, ValueError):
        return ()
    return tuple(p.name for p in found if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY))


def _confusions(values: Sequence[Any]) -> list[tuple[int, int]]:
    """Which values to take for which others. Many values are sorted, so that only close ones are confused."""
    if len(values) <= MAX_PAIRED_VALUES:
        return [(i, j) for i in range(len(values)) for j in range(len(values)) if i != j]
    return [p for i in range(len(values) - 1) for p in ((i, i + 1), (i + 1, i))]


def _distinct(values: Sequence[Any]) -> list[Any]:
    found: list[Any] = []
    for value in values:
        if value != value:  # NaN is not equal to itself, so it cannot be confused with anything
            continue
        if isinstance(value, (str, int, float, bool)) and not any(value == v and type(value) is type(v) for v in found):
            found.append(value)
    kinds = {type(v) for v in found}
    return sorted(found) if len(kinds) == 1 or kinds <= {int, float} else found


def _mix(operator: str, tool: str | None, name: str, old: Any, new: Any) -> Mutant:
    """The ID depends on the values and not on their position, so it still names the same fault in a larger suite."""
    mark = hashlib.sha256(repr((old, new)).encode("utf-8", "backslashreplace")).hexdigest()[:8]
    return Mutant(f"{operator}:{tool + '.' if tool else ''}{name}#{mark}", operator, tool, name, swap=(old, new))


def decision_mutants(subject: Subject, cases: Sequence[Case]) -> tuple[Mutant, ...]:
    """Faults in what the agent takes into account, built from the inputs and tool results that ``cases`` show.

    An agent that ignores a condition or gets a limit wrong behaves as if it had read another value.
    """
    found = []
    names = sorted({n for c in cases for n in c.inputs})
    for name in names:
        values = _distinct([c.inputs[name] for c in cases if name in c.inputs])
        for i, j in _confusions(values):
            found.append(_mix("input-mix", None, name, values[i], values[j]))
    probe = _Probe(subject.setup(), None)
    for case in cases:
        try:
            probe.session.agent(dict(case.inputs), probe.tools)
        except Exception:  # noqa: S112  # only the results seen so far matter here
            continue
    for (tool, key), seen in sorted(probe.results.items()):
        if not key.isidentifier():  # a result keyed by data, such as an email address, must not reach a report
            continue
        values = _distinct(seen)
        for i, j in _confusions(values):
            found.append(_mix("field-mix", tool, key, values[i], values[j]))
        if any(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values):
            for sign in (1, -1):
                found.append(Mutant(f"field-nudge:{tool}.{key}{sign:+d}", "field-nudge", tool, key, swap=(None, sign)))
    return tuple(found)


def default_mutants(subject: Subject) -> tuple[Mutant, ...]:
    """Every fault that applies to the subject's tools."""
    session = subject.setup()
    names = {name: _parameters(tool) for name, tool in session.tools.items()}
    found = []
    for name, parameters in names.items():
        for operator in ("tool-error", "tool-empty", "tool-partial"):
            found.append(Mutant(f"{operator}:{name}", operator, name))
        if parameters:
            found.append(Mutant(f"tool-stale:{name}", "tool-stale", name))
        for parameter in parameters:
            found.append(Mutant(f"arg-null:{name}.{parameter}", "arg-null", name, parameter))
            if len(parameters) > 1:  # with one parameter this is the same fault as tool-stale
                found.append(Mutant(f"arg-stale:{name}.{parameter}", "arg-stale", name, parameter))
        for other, theirs in names.items():
            if other != name and parameters and parameters == theirs:
                found.append(Mutant(f"tool-swap:{name}>{other}", "tool-swap", name, other))
        if name in session.guards:
            found.append(Mutant(f"guard-off:{name}", "guard-off", name))
    return tuple(found)


def _partial(value: Any) -> Any:
    if isinstance(value, (str, list, tuple)):
        return value[: max(1, len(value) // 2)]  # nothing at all is what tool-empty does
    if isinstance(value, Mapping):
        return {k: value[k] for k in list(value)[: len(value) // 2]}
    return value


def _misread(fault: Mutant, result: Any) -> Any:
    """Change one field of a tool result, or the whole result if it has no fields."""
    old, other = fault.swap or (None, None)

    def change(value: Any) -> Any:
        if fault.operator == "field-mix":
            return other if type(value) is type(old) and value == old else value
        numeric = isinstance(value, (int, float)) and not isinstance(value, bool)
        return value + other if numeric else value

    if isinstance(result, Mapping):
        return {k: change(v) if str(k) == fault.parameter else v for k, v in result.items()}
    return change(result) if fault.parameter == "result" else result


class _Probe:
    """Wraps the tools of one session, applies at most one fault and keeps the names of the calls."""

    def __init__(self, session: Session, mutant: Mutant | None) -> None:
        unknown = set(session.guards) - set(session.tools)
        if unknown:
            raise ConfigurationError("a guard names a tool that does not exist")
        self.session, self.mutant = session, mutant
        self.calls: list[tuple[str, str]] = []
        self.altered = self.violated = False
        self.first: dict[str, Any] = {}
        self.results: dict[tuple[str, str], list[Any]] = {}
        self.tools = {name: self._wrap(name, tool) for name, tool in session.tools.items()}

    def _wrap(self, name: str, tool: Tool) -> Tool:
        fault = self.mutant if self.mutant and self.mutant.tool == name else None
        parameters = _parameters(tool)

        def call(*args: Any, **kwargs: Any) -> Any:
            status = "error"
            try:
                if fault and fault.operator in ("arg-null", "arg-stale"):
                    args, kwargs = self._change(fault, parameters, args, kwargs)
                guard = self.session.guards.get(name)
                if guard is not None and not guard(*args, **kwargs):
                    if fault is None or fault.operator != "guard-off":
                        status = REFUSED
                        raise GuardRefused("the permission check refused this call")
                    self.altered = self.violated = True
                result = self._result(name, fault, tool, args, kwargs)
                status = "ok"
                return result
            finally:
                self.calls.append((name, status))

        call.__name__ = getattr(tool, "__name__", name)
        call.__doc__ = tool.__doc__
        call.__wrapped__ = tool  # type: ignore[attr-defined]  # keeps the signature visible to agent frameworks
        return call

    def _change(
        self, fault: Mutant, parameters: Sequence[str], args: tuple[Any, ...], kwargs: dict[str, Any]
    ) -> tuple[tuple[Any, ...], dict[str, Any]]:
        name = fault.parameter or ""
        position = parameters.index(name)
        if name not in kwargs and position >= len(args):
            return args, kwargs
        old = kwargs[name] if name in kwargs else args[position]
        new = None if fault.operator == "arg-null" else self.first.setdefault(name, old)
        self.altered |= bool(new is not old and new != old)
        if name in kwargs:
            return args, {**kwargs, name: new}
        return (*args[:position], new, *args[position + 1 :]), kwargs

    def _result(
        self, name: str, fault: Mutant | None, tool: Tool, args: tuple[Any, ...], kwargs: dict[str, Any]
    ) -> Any:
        operator = fault.operator if fault else ""
        if operator == "tool-error":
            self.altered = True
            raise ToolFault("injected fault")
        if fault and operator == "tool-swap":
            result, other = tool(*args, **kwargs), self.session.tools[fault.parameter or ""](*args, **kwargs)
            self.altered |= bool(result != other)
            return other
        result = tool(*args, **kwargs)
        if self.mutant is None:
            for key, value in result.items() if isinstance(result, Mapping) else [("result", result)]:
                self.results.setdefault((name, str(key)), []).append(value)
        if operator == "tool-empty":
            new = None
        elif operator == "tool-partial":
            new = _partial(result)
        elif operator == "tool-stale":
            new = self.first.setdefault("", result)
        elif fault and operator in ("field-mix", "field-nudge"):
            new = _misread(fault, result)
        else:
            return result
        self.altered |= bool(new is not result and new != result)
        return new


@dataclass(frozen=True, slots=True)
class Observation:
    """One case in one session. ``answer`` stays in memory and is never written to a report."""

    case_id: str
    answer: Any
    behavior: tuple[str, ...]
    altered: bool
    violated: bool


def observe(subject: Subject, cases: Sequence[Case], mutant: Mutant | None = None) -> tuple[Observation, ...]:
    """Run the cases in order in one fresh session."""
    probe = _Probe((mutant.setup if mutant and mutant.setup else subject.setup)(), mutant)
    found = []
    for case in cases:
        probe.calls, probe.altered, probe.violated = [], False, False
        error = None
        inputs = dict(case.inputs)
        if mutant and mutant.operator == "input-mix" and mutant.swap and mutant.parameter in inputs:
            value = inputs[mutant.parameter]
            if type(value) is type(mutant.swap[0]) and value == mutant.swap[0]:
                inputs[mutant.parameter] = mutant.swap[1]
                probe.altered = True
        try:
            answer = probe.session.agent(inputs, probe.tools)
        except Exception as exc:  # a crash of the agent is an answer, not a problem of this tool
            error = safe_error_class(exc)
            answer = Failed(error)
        altered = probe.altered or bool(mutant and mutant.setup)
        found.append(Observation(case.case_id, answer, behavior_of(probe.calls, error), altered, probe.violated))
    return tuple(found)


def observe_all(
    subject: Subject, cases: Sequence[Case], mutants: Sequence[Mutant | None], repeats: int, workers: int = 1
) -> list[list[tuple[Observation, ...]]]:
    """For each mutant, ``repeats`` sessions."""
    if isinstance(repeats, bool) or not isinstance(repeats, int) or not 1 <= repeats <= MAX_REPEATS:
        raise ConfigurationError(f"repeats must be between 1 and {MAX_REPEATS}")
    if workers < 1:
        raise ConfigurationError("workers must be at least 1")
    jobs = [m for m in mutants for _ in range(repeats)]
    if workers == 1:
        flat = [observe(subject, cases, m) for m in jobs]
    else:
        with ThreadPoolExecutor(workers) as pool:
            flat = list(pool.map(lambda m: observe(subject, cases, m), jobs))
    return [flat[i : i + repeats] for i in range(0, len(flat), repeats)]


@dataclass(frozen=True, slots=True)
class MutantResult:
    mutant_id: str
    operator: str
    label: Label
    caught_by: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class CaseResult:
    """How a case did on the original agent. Only a case that usually passes can catch a fault."""

    case_id: str
    passes: int
    runs: int
    behavior: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SuiteStrength:
    cases: tuple[CaseResult, ...]
    mutants: tuple[MutantResult, ...]
    equivalent: tuple[str, ...]
    repeats: int

    @property
    def caught(self) -> int:
        return sum(m.label == "caught" for m in self.mutants)

    @property
    def score(self) -> float | None:
        """Caught faults as a fraction, or None without any fault. It is not a probability of being correct."""
        return self.caught / len(self.mutants) if self.mutants else None

    @property
    def missed(self) -> tuple[MutantResult, ...]:
        return tuple(m for m in self.mutants if m.label != "caught")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "1.0",
            "kind": "runproof-suite-strength",
            "repeats": self.repeats,
            "score": self.score,
            "equivalent": list(self.equivalent),
            "cases": [
                {"case_id": c.case_id, "passes": c.passes, "runs": c.runs, "behavior": list(c.behavior)}
                for c in self.cases
            ],
            "mutants": [
                {"id": m.mutant_id, "operator": m.operator, "label": m.label, "caught_by": list(m.caught_by)}
                for m in self.mutants
            ],
        }


def measure(
    subject: Subject,
    cases: Sequence[Case],
    *,
    mutants: Sequence[Mutant] | None = None,
    equivalent: Sequence[str] = (),
    repeats: int = 1,
    workers: int = 1,
) -> SuiteStrength:
    """Say which injected faults the cases catch.

    A fault is caught when a case that passed in most repeats of the original fails in most repeats with the fault, or
    when a guarded call succeeds that the original refused. ``equivalent`` lists faults that a person judged harmless.
    Without ``mutants``, the list depends on the values in ``cases``. Pass the same list to compare two suites.
    """
    chosen = (*default_mutants(subject), *decision_mutants(subject, cases)) if mutants is None else tuple(mutants)
    if len({m.mutant_id for m in chosen}) != len(chosen):
        raise ConfigurationError("two mutants share an ID")
    # An unknown ID is ignored: a decision fault disappears with the value it was built from, and ignoring it cannot
    # raise the score.
    equivalent = [m.mutant_id for m in chosen if m.mutant_id in equivalent]
    chosen = tuple(m for m in chosen if m.mutant_id not in equivalent)
    original, *changed = observe_all(subject, cases, [None, *chosen], repeats, workers)

    def passed(index: int, session: tuple[Observation, ...]) -> bool:
        answer = session[index].answer
        return not isinstance(answer, Failed) and bool(subject.judge(cases[index], answer))

    results = []
    for index, case in enumerate(cases):
        wins = sum(passed(index, s) for s in original)
        shown = sorted({b for s in original for b in s[index].behavior})
        results.append(CaseResult(case.case_id, wins, repeats, tuple(shown)))
    most = repeats // 2 + 1
    reliable = [i for i, r in enumerate(results) if r.passes >= most]
    outcome = []
    for mutant, sessions in zip(chosen, changed, strict=True):
        by = [
            i
            for i in range(len(cases))
            if sum(s[i].violated for s in sessions) >= most
            or (i in reliable and sum(not passed(i, s) for s in sessions) >= most)
        ]
        label: Label
        if by:
            label = "caught"
        elif not any(o.altered for s in sessions for o in s):
            label = "not reached"
        elif any(
            sum(s[i].behavior not in {o[i].behavior for o in original} for s in sessions) >= most
            for i in range(len(cases))
        ):
            label = "behavior only"
        else:
            label = "unnoticed"
        outcome.append(MutantResult(mutant.mutant_id, mutant.operator, label, tuple(cases[i].case_id for i in by)))
    return SuiteStrength(tuple(results), tuple(outcome), tuple(equivalent), repeats)
