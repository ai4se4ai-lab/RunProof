"""Immutable analysis and comparison results. Renderers read these and never recalculate anything."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

from .._version import REPORT_SCHEMA_VERSION

Number = int | float | Decimal
Basis = Literal["observed", "estimated", "mixed", "unknown"]
Severity = Literal["high", "medium", "low", "info"]
GateStatus = Literal["pass", "fail", "insufficient_evidence"]
Decision = Literal["pass", "fail", "insufficient_evidence", "descriptive_only"]

SEVERITY_ORDER: dict[str, int] = {"high": 0, "medium": 1, "low": 2, "info": 3}


@dataclass(frozen=True, slots=True)
class Measurement:
    """One observed quantity. ``value`` is None when it is unknown, which is never shown as zero."""

    name: str
    label: str
    value: Number | None
    unit: str
    basis: Basis = "observed"
    known: int | None = None
    total: int | None = None
    note: str | None = None


@dataclass(frozen=True, slots=True)
class EvidenceRef:
    run_id: str
    span_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Finding:
    rule_id: str
    rule_version: int
    title: str
    severity: Severity
    evidence_strength: Literal["strong", "moderate", "weak"]
    operation: str
    summary: str
    affected: int
    denominator: int
    denominator_label: str
    measurements: tuple[Measurement, ...]
    examples: tuple[EvidenceRef, ...]
    limitation: str
    suggested_change: str
    verification: str


@dataclass(frozen=True, slots=True)
class PriceBasis:
    table_id: str
    fingerprint: str
    currency: str
    effective_date: str
    synthetic: bool
    repriced: bool = False


@dataclass(frozen=True, slots=True)
class OperationStats:
    name: str
    kind: str
    calls: int
    errors: int
    cancelled: int
    median_ns: int | None
    p95_ns: int | None
    cumulative_ns: int


@dataclass(frozen=True, slots=True)
class DataIssue:
    code: str
    count: int
    detail: str
    location: str


@dataclass(frozen=True, slots=True)
class Report:
    """Analysis of one dataset."""

    source_kind: Literal["synthetic", "project"]
    fingerprint: str
    projects: tuple[str, ...]
    variants: tuple[str, ...]
    run_count: int
    metrics: tuple[Measurement, ...]
    operations: tuple[OperationStats, ...]
    findings: tuple[Finding, ...]
    price_basis: PriceBasis | None
    data_issues: tuple[DataIssue, ...]
    limitations: tuple[str, ...]
    input_path: str | None = None
    schema_version: str = REPORT_SCHEMA_VERSION

    @property
    def top_finding(self) -> Finding | None:
        return self.findings[0] if self.findings else None

    def metric(self, name: str) -> Measurement:
        return next(m for m in self.metrics if m.name == name)


@dataclass(frozen=True, slots=True)
class Delta:
    """Matched values. ``delta`` is candidate minus baseline. ``relative_reduction`` is a fraction."""

    name: str
    label: str
    unit: str
    baseline: Number | None
    candidate: Number | None
    delta: Number | None
    relative_reduction: Number | None
    basis: Basis = "observed"
    known_pairs: int = 0
    total_pairs: int = 0
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class CaseKey:
    project: str
    case_id: str
    repetition_id: str | None = None


@dataclass(frozen=True, slots=True)
class ExcludedCase:
    side: Literal["baseline", "candidate", "both"]
    key: CaseKey | None
    reason: str


@dataclass(frozen=True, slots=True)
class CaseChange:
    """A paired case whose verdict changed, with the runs that prove it."""

    ref: str
    key: CaseKey
    baseline_run: str
    candidate_run: str


@dataclass(frozen=True, slots=True)
class QualityTransitions:
    evaluated_pairs: int
    total_pairs: int
    baseline_passed: int
    candidate_passed: int
    both_passed: int
    both_failed: int
    regressions: tuple[CaseChange, ...]
    improvements: tuple[CaseChange, ...]

    @property
    def new_failing_cases(self) -> int:
        """Distinct cases with at least one repetition that passed before and fails now."""
        return len({(c.key.project, c.key.case_id) for c in self.regressions})


@dataclass(frozen=True, slots=True)
class GateDecision:
    name: str
    status: GateStatus
    threshold: Number | None
    observed: Number | None
    unit: str
    reason: str


@dataclass(frozen=True, slots=True)
class Interval:
    """Percentile bootstrap over independent cases."""

    metric: str
    unit: str
    low: float
    high: float
    cases: int
    resamples: int
    seed: int


@dataclass(frozen=True, slots=True)
class Side:
    variant: str | None
    run_count: int
    fingerprint: str
    models: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Comparison:
    source_kind: Literal["synthetic", "project"]
    baseline: Side
    candidate: Side
    matched_pairs: int
    matched_cases: int
    excluded: tuple[ExcludedCase, ...]
    problems: tuple[str, ...]
    metrics: tuple[Delta, ...]
    quality: QualityTransitions | None
    gates: tuple[GateDecision, ...]
    decision: Decision
    intervals: tuple[Interval, ...]
    interval_note: str
    price_basis: PriceBasis | None
    confounders: tuple[str, ...]
    limitations: tuple[str, ...]
    execution_regressions: int = 0
    intervention: str | None = None
    policy_fingerprint: str | None = None
    baseline_path: str | None = None
    candidate_path: str | None = None
    matching_keys: tuple[str, ...] = field(default=("project", "case_id", "repetition_id"))
    schema_version: str = REPORT_SCHEMA_VERSION

    @property
    def exit_code(self) -> int:
        """0 pass or descriptive, 1 gate violation, 3 insufficient evidence. Invalid input raises instead."""
        return {"pass": 0, "descriptive_only": 0, "fail": 1, "insufficient_evidence": 3}[self.decision]

    def metric(self, name: str) -> Delta:
        return next(m for m in self.metrics if m.name == name)
