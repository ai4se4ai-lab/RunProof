"""The case register: a reviewed file that says which cases exist, who approved them and why some were retired."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Any, Literal, get_args

from ..domain.records import clean_label
from ..errors import ConfigurationError, DataError
from ..storage.files import atomic_write

REGISTER_FILE = "runproof-cases.json"
REGISTER_KIND = "runproof-cases"
REGISTER_VERSION = "1.0"
MAX_REGISTER_BYTES = 16 * 1024 * 1024

CaseStatus = Literal["draft", "active", "retired"]
Origin = Literal["manual", "incident", "mutation", "gap", "assistant"]
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}\Z")


def fingerprint(inputs: Any, expected: Any) -> str:
    """Identify the content of a case. Values that JSON cannot hold are refused."""
    try:
        text = json.dumps([inputs, expected], sort_keys=True, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError):
        raise ConfigurationError("case inputs and expected answers must be plain JSON values") from None
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()[:16]


@dataclass(frozen=True, slots=True)
class Case:
    """One test case. Only an active case counts, and only a person makes a case active."""

    case_id: str
    inputs: Mapping[str, Any] = field(default_factory=dict)
    expected: Any = None
    status: CaseStatus = "draft"
    origin: Origin = "manual"
    probes: tuple[str, ...] = ()
    behavior: tuple[str, ...] | None = None
    reviewed_by: str | None = None
    reviewed_on: str | None = None
    digest: str | None = None
    reason: str | None = None

    def __post_init__(self) -> None:
        try:
            clean_label(self.case_id, "case_id")
            for name in ("reviewed_by", "reason"):
                if getattr(self, name) is not None:
                    clean_label(getattr(self, name), name)
            for name in (*self.probes, *(self.behavior or ())):
                clean_label(name, "probe or behavior")
        except ValueError as exc:
            raise ConfigurationError(str(exc)) from None
        if self.status not in get_args(CaseStatus) or self.origin not in get_args(Origin):
            raise ConfigurationError("a case has an unknown status or origin")
        if not isinstance(self.inputs, Mapping):
            raise ConfigurationError("case inputs must be an object")
        if self.reviewed_on is not None:
            _day(self.reviewed_on)
        if self.status == "active" and not (self.reviewed_by and self.reviewed_on and self.digest):
            raise ConfigurationError("an active case needs a reviewer, a review date and a digest; use approve")
        if self.status == "retired" and not (self.reviewed_by and self.reason):
            raise ConfigurationError("a retired case needs a reviewer and a reason; use retire")

    @property
    def edited(self) -> bool:
        """Whether the content changed after a person approved it."""
        return self.digest is not None and self.digest != fingerprint(dict(self.inputs), self.expected)


def _day(text: object) -> date:
    if not isinstance(text, str) or not _DATE.match(text):
        raise ConfigurationError("dates must look like 2026-01-31")
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ConfigurationError("dates must look like 2026-01-31") from None


@dataclass(frozen=True, slots=True)
class Register:
    """Every known case, including the retired ones. ``guarded`` names tools with a permission check."""

    cases: tuple[Case, ...] = ()
    tools: tuple[str, ...] = ()
    guarded: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        identifiers = [c.case_id for c in self.cases]
        if len(set(identifiers)) != len(identifiers):
            raise ConfigurationError("the register lists a case ID twice")
        try:
            for name in (*self.tools, *self.guarded):
                clean_label(name, "tool name")
        except ValueError as exc:
            raise ConfigurationError(str(exc)) from None

    @property
    def active(self) -> tuple[Case, ...]:
        return tuple(c for c in self.cases if c.status == "active")

    def get(self, case_id: str) -> Case:
        for case in self.cases:
            if case.case_id == case_id:
                return case
        raise ConfigurationError("the register has no case with that ID")

    def add(self, *cases: Case) -> Register:
        """Append cases. An existing ID is never replaced."""
        return replace(self, cases=(*self.cases, *cases))

    def _swap(self, new: Case) -> Register:
        return replace(self, cases=tuple(new if c.case_id == new.case_id else c for c in self.cases))

    def approve(
        self,
        case_id: str,
        *,
        by: str,
        on: date | str,
        expected: Any = None,
        behavior: Sequence[str] | None = None,
    ) -> Register:
        """Record that a person checked the inputs and the expected answer. Also used to renew a review."""
        case = self.get(case_id)
        if case.status == "retired":
            raise ConfigurationError("a retired case cannot be approved; add a new case instead")
        answer = case.expected if expected is None else expected
        if answer is None:
            raise ConfigurationError("an expected answer is required; decide it without copying the agent's answer")
        return self._swap(
            replace(
                case,
                expected=answer,
                status="active",
                reviewed_by=by,
                reviewed_on=on.isoformat() if isinstance(on, date) else on,
                digest=fingerprint(dict(case.inputs), answer),
                behavior=case.behavior if behavior is None else tuple(behavior),
            )
        )

    def retire(self, case_id: str, *, by: str, on: date | str, reason: str) -> Register:
        """Stop using a case. It stays in the file, so that nobody can remove a failing case unseen."""
        day = on.isoformat() if isinstance(on, date) else on
        return self._swap(replace(self.get(case_id), status="retired", reviewed_by=by, reviewed_on=day, reason=reason))


_CASE_FIELDS = tuple(Case.__dataclass_fields__)


def register_to_dict(register: Register) -> dict[str, Any]:
    cases = []
    for case in register.cases:
        row = {name: getattr(case, name) for name in _CASE_FIELDS}
        row["inputs"] = dict(case.inputs)
        row["probes"] = list(case.probes)
        row["behavior"] = None if case.behavior is None else list(case.behavior)
        cases.append({k: v for k, v in row.items() if v is not None and v != []})
    return {
        "schema_version": REGISTER_VERSION,
        "kind": REGISTER_KIND,
        "tools": list(register.tools),
        "guarded": list(register.guarded),
        "cases": cases,
    }


def _names(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise DataError("the case register has a list of names that is not a list of text")
    return tuple(value)


def parse_register(data: Any) -> Register:
    if not isinstance(data, dict) or data.get("kind") != REGISTER_KIND:
        raise DataError("not a RunProof case register")
    if data.get("schema_version") != REGISTER_VERSION:
        raise DataError(f"unsupported case register version (this release reads {REGISTER_VERSION})")
    if set(data) - {"schema_version", "kind", "tools", "guarded", "cases"} or not isinstance(data.get("cases"), list):
        raise DataError("the case register has unknown or missing fields")
    cases = []
    for row in data["cases"]:
        if not isinstance(row, dict) or "case_id" not in row or set(row) - set(_CASE_FIELDS):
            raise DataError("a case has unknown or missing fields")
        values = dict(row)
        values["probes"] = _names(row.get("probes", []))
        values["behavior"] = None if row.get("behavior") is None else _names(row["behavior"])
        try:
            cases.append(Case(**values))
        except ConfigurationError as exc:
            raise DataError(str(exc)) from None
    try:
        return Register(tuple(cases), _names(data.get("tools", [])), _names(data.get("guarded", [])))
    except ConfigurationError as exc:
        raise DataError(str(exc)) from None


def save_register(path: str | Path, register: Register) -> None:
    """Write the register for review in version control. Unlike a trace, it is not hidden from git."""
    text = json.dumps(register_to_dict(register), indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    atomic_write(Path(path), text.encode("utf-8"), 0o644)


def register_problems(current: Register, previous: Register | None = None) -> tuple[str, ...]:
    """Reasons why a comparison with this register cannot be trusted. Counts only, never content."""
    problems = []
    if not current.active:
        problems.append("The case register has no active case.")
    if edited := sum(c.edited for c in current.active):
        problems.append(f"{edited} active cases changed after their review. Approve them again.")
    if previous is not None:
        known = {c.case_id: c for c in current.cases}
        if gone := sum(c.case_id not in known for c in previous.cases if c.status != "draft"):
            problems.append(f"{gone} cases disappeared from the register. Retire a case instead of deleting it.")
        demoted = sum(c.case_id in known and known[c.case_id].status == "draft" for c in previous.active)
        if demoted:
            problems.append(f"{demoted} active cases became drafts. Retire a case instead.")
    return tuple(problems)
