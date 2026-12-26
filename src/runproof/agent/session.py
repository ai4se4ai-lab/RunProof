"""One bounded session for an assistant.

The session reads only trace files inside directories approved at startup. It hands out random handles that
are bound to the session, the directory and the file's content, and returns redacted, size-limited results.
"""

from __future__ import annotations

import json
import os
import secrets
import threading
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from .._version import TOOL_SCHEMA_VERSION
from ..analysis.detectors import plural
from ..config import DEFAULT_DIRECTORY
from ..domain.records import RunRecord
from ..domain.results import CaseChange, Comparison, Delta, Finding, Measurement
from ..errors import ConfigurationError, DataError
from ..evaluation.policy import POLICY_FILE, GatePolicy
from ..reporting.format import change, value
from ..reporting.serialize import to_data
from ..services import analyze, compare, load_policy
from ..storage.reader import Dataset, read_dataset
from .assets import recipe_text
from .contracts import TOOLS, validate
from .labels import Labels

MAX_RESPONSE_BYTES = 16_000
MAX_SUMMARY_BYTES = 2_000
MAX_HANDLES = 256
MAX_FILES = 100
MAX_DATASET_BYTES = 64 * 1_048_576
MAX_TOTAL_BYTES = 256 * 1_048_576
MAX_SHOWN = 20
CONTEXT_WORDS = {"baseline": 0, "before": 0, "control": 0, "old": 0, "previous": 0, "main": 0, "a": 0,
                 "candidate": 1, "after": 1, "new": 1, "current": 1, "b": 1}  # fmt: skip
DEFAULT_GATES = GatePolicy(require_complete=True, max_new_failures=0)


class ToolFailure(Exception):
    """An expected failure with a stable code and one recovery step."""

    def __init__(self, code: str, message: str, recovery: str) -> None:
        super().__init__(message)
        self.code, self.message, self.recovery = code, message, recovery


@dataclass(frozen=True, slots=True)
class _DatasetHandle:
    path: Path
    root: Path
    variant: str | None
    fingerprint: str


@dataclass(frozen=True, slots=True)
class _ResultHandle:
    findings: tuple[Finding, ...] = ()
    changes: tuple[CaseChange, ...] = ()
    runs: dict[str, RunRecord] = field(default_factory=dict)
    synthetic: bool = False


@dataclass(frozen=True, slots=True)
class ToolResult:
    """A structured envelope and whether the call itself failed. A failed gate is not a failed call."""

    data: dict[str, Any]
    is_error: bool

    @property
    def text(self) -> str:
        """Compact text for hosts that ignore structured results."""
        d = self.data
        lines = [f"[{d['source_kind']}] decision: {d['decision']}", d["summary"]]
        lines += [f"- {m['display']}" for m in d["metrics"][:8]]
        lines += [f"Limit: {x}" for x in d["limitations"][:2]]
        lines.append(f"Next: {d['next_action']}")
        return "\n".join(lines)


class AgentSession:
    """The six RunProof tools. ``call`` never raises for bad input or data."""

    def __init__(
        self,
        project_root: str | os.PathLike[str] | None = None,
        evidence_dirs: Sequence[str | os.PathLike[str]] = (),
        *,
        expose_labels: bool = False,
    ) -> None:
        self._project = None if project_root is None else Path(os.path.realpath(project_root))
        self._roots: list[Path] = []
        if self._project is not None:
            default = self._project / DEFAULT_DIRECTORY
            if Path(os.path.realpath(default)) != default:
                raise ConfigurationError(
                    "the project's trace directory is a symbolic link; approve its target explicitly"
                )
            self._roots.append(default)
        for extra in evidence_dirs:
            resolved = Path(os.path.realpath(extra))
            if not resolved.is_dir():
                raise ConfigurationError("an evidence directory does not exist")
            if resolved not in self._roots:
                self._roots.append(resolved)
        self._labels = Labels(expose_labels)
        self._handles: OrderedDict[str, _DatasetHandle | _ResultHandle] = OrderedDict()
        self._lock = threading.RLock()
        self._tools: dict[str, Callable[..., dict[str, Any]]] = {
            "runproof_demo": self._demo,
            "runproof_discover": self._discover,
            "runproof_analyze": self._analyze,
            "runproof_compare": self._compare,
            "runproof_evidence": self._evidence,
            "runproof_recipe": self._recipe,
        }

    def call(self, name: str, arguments: dict[str, Any] | None = None) -> ToolResult:
        """Validate and run one tool."""
        fresh: dict[str, Any] = {}
        try:
            contract = next((t for t in TOOLS if t.name == name), None)
            if contract is None:
                raise ToolFailure(
                    "unknown_tool", "RunProof has no tool with that name.", "List the tools and use one of them."
                )
            try:
                validate(contract.input_schema, {} if arguments is None else arguments)
            except ConfigurationError as exc:
                raise ToolFailure(
                    "invalid_arguments", f"{exc}.", "Correct the arguments and call again once."
                ) from None
            with self._lock:
                return ToolResult(_bounded(self._tools[name](**(arguments or {}))), False)
        except ToolFailure as exc:
            failure = exc
            if exc.code in ("unknown_handle", "stale_handle") and name in ("runproof_analyze", "runproof_compare"):
                fresh = self._rediscover()
        except (DataError, ConfigurationError) as exc:
            # Library messages describe the rule that failed. They never contain trace contents or paths.
            text = str(exc) if self._labels.expose else _strip_file_name(str(exc))
            failure = ToolFailure(
                "invalid_data",
                f"The data could not be used: {text}.",
                "Fix or regenerate the file, then discover again.",
            )
        except Exception as exc:  # the assistant gets a class name, never a message or a traceback
            failure = ToolFailure(
                "internal_error",
                f"RunProof failed internally ({type(exc).__name__}).",
                "Run the same check with the runproof CLI.",
            )
        return ToolResult(
            _envelope(
                "none",
                "insufficient_evidence",
                failure.message,
                next_action=fresh.get("next_action", failure.recovery),
                data=fresh.get("data"),
                status="error",
                error={"code": failure.code, "message": failure.message, "recovery": failure.recovery},
            ),
            True,
        )

    # -- handles ---------------------------------------------------------------------------------------

    def _register(self, prefix: str, item: _DatasetHandle | _ResultHandle) -> str:
        if isinstance(item, _DatasetHandle):
            for key, existing in self._handles.items():
                if existing == item:
                    self._handles.move_to_end(key)
                    return key
        handle = f"{prefix}_{secrets.token_hex(8)}"
        self._handles[handle] = item
        while len(self._handles) > MAX_HANDLES:
            self._handles.popitem(last=False)
        return handle

    def _rediscover(self) -> dict[str, Any]:
        """Current handles for the reply to a bad handle, so that the assistant can continue in one step."""
        try:
            with self._lock:
                return self._discover()
        except (ToolFailure, DataError, ConfigurationError):
            return {}

    def _open(self, handle: str) -> Dataset:
        item = self._handles.get(handle)
        if not isinstance(item, _DatasetHandle):
            raise ToolFailure(
                "unknown_handle",
                "That dataset handle is not valid in this session.",
                "Use a handle from the data in this reply, or call runproof_discover once.",
            )
        self._contained(item.path, item.root)
        try:
            dataset = _read(item.path)
        except DataError:
            raise ToolFailure(
                "stale_handle", "The trace file is no longer readable.", "Use a handle from the data in this reply."
            ) from None
        if dataset.fingerprint != item.fingerprint:
            raise ToolFailure(
                "stale_handle",
                "The trace file changed after it was discovered.",
                "Use the new handle from the data in this reply.",
            )
        return dataset

    @staticmethod
    def _contained(path: Path, root: Path) -> None:
        real = Path(os.path.realpath(path))
        if real != path or not real.is_relative_to(root):
            raise ToolFailure(
                "not_allowed",
                "That location is outside the approved trace directories.",
                "Ask the developer to approve another directory when starting the server.",
            )

    def _variant_of(self, handle: str) -> str | None:
        item = self._handles[handle]
        return item.variant if isinstance(item, _DatasetHandle) else None

    # -- tools -----------------------------------------------------------------------------------------

    def _demo(self, scenario: str = "improvement") -> dict[str, Any]:
        from ..analysis.pricing import parse_price_table
        from ..demo.agent import record_variant
        from ..demo.fixtures import PRICES
        from ..demo.policy import BASELINE, CANDIDATE, SHORTCUT, policy_diff

        chosen = CANDIDATE if scenario == "improvement" else SHORTCUT
        before, after = record_variant(BASELINE), record_variant(chosen)
        result = compare(before, after, prices=parse_price_table(PRICES), policy=DEFAULT_GATES)
        cost, lookups = result.metric("cost"), result.metric("tool_calls")
        if result.quality is None or cost.relative_reduction is None or lookups.delta is None:
            raise DataError("the packaged fixture is damaged")
        saving = value(cost.relative_reduction, "fraction")
        fewer = value(-lookups.delta, "calls")
        if result.decision == "pass":
            summary = (
                f"The candidate passed all {result.quality.candidate_passed} synthetic cases and cut estimated cost by "
                f"{saving}. It used {fewer} fewer lookups by reusing one stable read per case. The smaller context also "
                "contributed to the cost reduction. These results cover only the bundled fixture."
            )
        else:
            failing = ", ".join(c.key.case_id for c in result.quality.regressions)
            summary = (
                f"The cheaper version fails the quality check. {result.quality.new_failing_cases} previously correct cases "
                f"now return the wrong status: {failing}. Estimated synthetic cost fell by {saving}, which does not make up "
                "for wrong answers."
            )
        data = self._comparison_data(result, before, after, packaged=True)
        data["summary"] = summary
        data["data"]["policy_change"] = policy_diff(BASELINE, chosen)
        data["next_action"] = (
            "To check your own agent, select two matched trace sets."
            if result.decision == "pass"
            else "Review those cases before merging. To check your own agent, select two matched trace sets."
        )
        return data

    def _discover(self, path: str | None = None) -> dict[str, Any]:
        if not self._roots:
            raise ToolFailure(
                "no_project",
                "This server was started without a project directory, so it cannot read project traces.",
                "Use the runproof CLI in the project, or register the server for it: runproof agent setup --host HOST "
                "--scope project --apply. The demo and the recipes work without a project.",
            )
        locations: list[tuple[Path, Path]] = []
        if path is None:
            locations = [(root, root) for root in self._roots]
        else:
            if os.path.isabs(path) or "\x00" in path or ".." in Path(path).parts or "\\" in path:
                raise ToolFailure(
                    "not_allowed",
                    "Use a relative path inside the approved trace directory.",
                    "Omit the path to search the approved directories.",
                )
            for root in self._roots:
                self._contained(root / path, root)
                locations.append((root / path, root))
        files: list[tuple[Path, Path]] = []
        for directory, root in locations:
            if directory.is_dir():
                bases = {_base_file(p) for p in directory.glob("*.jsonl") if p.is_file() and not p.is_symlink()}
                files += [(p, root) for p in sorted(bases)]
        total_files = len(files)
        entries: list[dict[str, Any]] = []
        cases: dict[str, set[tuple[str, str | None, str | None]]] = {}
        ages: dict[str, float] = {}
        unreadable, budget = 0, MAX_TOTAL_BYTES
        synthetic: list[bool] = []
        for file, root in files[:MAX_FILES]:
            try:
                budget -= _size(file)
                if budget < 0:
                    unreadable += 1
                    continue
                dataset = _read(file)
            except DataError:
                unreadable += 1
                continue
            unreadable += bool(dataset.issues) and not dataset.runs
            for variant in sorted({r.variant for r in dataset.runs}, key=lambda v: v or ""):
                runs = [r for r in dataset.runs if r.variant == variant]
                handle = self._register("ds", _DatasetHandle(file, root, variant, dataset.fingerprint))
                cases[handle] = {(r.project, r.case_id, r.repetition_id) for r in runs if r.case_id is not None}
                ages[handle] = max(r.started_at.timestamp() for r in runs)
                synthetic.append(any(r.synthetic for r in runs))
                entries.append(
                    {
                        "dataset": handle,
                        "project": self._labels.project(runs[0].project),
                        "variant": self._labels.variant(variant),
                        "runs": len(runs),
                        "cases": len({c[1] for c in cases[handle]}),
                        "evaluated_runs": sum(r.quality is not None for r in runs),
                        "runs_with_model_usage": sum(any(s.model and s.model.has_usage for s in r.spans) for r in runs),
                        "synthetic": synthetic[-1],
                        "skipped_lines": len(dataset.issues),
                    }
                )
        pairs = self._pairs(entries, cases, ages)
        coverage = {"files": total_files, "datasets": len(entries), "unreadable_files": unreadable}
        if total_files > MAX_FILES:
            coverage["files_not_checked"] = total_files - MAX_FILES
        kind = "synthetic" if synthetic and all(synthetic) else ("project" if entries else "none")
        if not entries:
            summary = "No RunProof traces were found in the approved directories."
            if unreadable:
                summary = f"{unreadable} trace files were found, but none could be read."
            next_action = "Offer runproof_recipe with topic instrumentation. Do not substitute demo data."
        elif len(pairs) == 1:
            p = pairs[0]
            summary = f"Found {len(entries)} datasets and one matching pair that shares {p['shared_cases']} cases."
            next_action = f"Call runproof_compare with baseline {p['baseline']} and candidate {p['candidate']}."
            if p["order"] == "assumed_from_age":
                next_action += " The older dataset is assumed to be the baseline; say so in the answer."
        elif pairs:
            summary = f"Found {len(entries)} datasets and {len(pairs)} possible pairs, so the baseline is ambiguous."
            next_action = "Ask the developer which baseline and candidate to compare. Do not choose for them."
        elif len(entries) == 1:
            summary = f"Found one dataset with {entries[0]['runs']} runs. There is no second version to compare."
            next_action = f"Call runproof_analyze with dataset {entries[0]['dataset']}."
        else:
            summary = f"Found {len(entries)} datasets, but no two share case IDs under different variants."
            next_action = "Analyze the relevant dataset, or ask which one matters."
        return _envelope(
            kind,
            "descriptive_only",
            summary,
            coverage=coverage,
            next_action=next_action,
            limitations=["Labels that might be sensitive are replaced by placeholders."],
            data={"datasets": entries[:MAX_SHOWN], "pairs": pairs[:MAX_SHOWN]},
        )

    @staticmethod
    def _pairs(
        entries: list[dict[str, Any]],
        cases: dict[str, set[tuple[str, str | None, str | None]]],
        ages: dict[str, float],
    ) -> list[dict[str, Any]]:
        pairs = []
        for i, first in enumerate(entries):
            for second in entries[i + 1 :]:
                shared = cases[first["dataset"]] & cases[second["dataset"]]
                if not shared or first["variant"] == second["variant"]:
                    continue
                ranks = [CONTEXT_WORDS.get(e["variant"].rstrip("0123456789.-_"), -1) for e in (first, second)]
                left, right, order = first, second, "from_labels"
                if ranks == [1, 0]:
                    left, right = second, first
                elif ranks != [0, 1]:
                    order = "assumed_from_age"
                    if 0 in ranks or 1 in ranks:  # one side is known, which settles the order
                        order = "from_labels"
                        if ranks[1] == 0 or ranks[0] == 1:
                            left, right = second, first
                    elif ages[first["dataset"]] > ages[second["dataset"]]:
                        left, right = second, first
                pairs.append(
                    {
                        "baseline": left["dataset"],
                        "candidate": right["dataset"],
                        "shared_cases": len(shared),
                        "order": order,
                    }
                )
        return pairs

    def _analyze(self, dataset: str, rules: list[str] | None = None) -> dict[str, Any]:
        source = self._open(dataset)
        variant = self._variant_of(dataset)
        runs = tuple(r for r in source.runs if r.variant == variant)
        whole = len(runs) == len(source.runs)
        report = analyze(source if whole else runs, rules=rules)
        ranked = report.findings
        shown = ranked[:3]
        operations, models = _names(runs)
        findings: list[dict[str, Any]] = [
            {
                "reference": f"F{i}",
                "rule_id": f.rule_id,
                "title": f.title,
                "severity": f.severity,
                "operation": f.operation if f.rule_id == "D007" else self._labels.operation(f.operation),
                "summary": self._labels.scrub(f.summary, operations, models),
                "affected": f.affected,
                "denominator": f.denominator,
                "denominator_label": f.denominator_label,
                "measurements": [_measurement(m) for m in f.measurements],
                "limitation": f.limitation,
                "suggested_change": f.suggested_change,
            }
            for i, f in enumerate(shown, start=1)
        ]
        handle = self._register(
            "rs",
            _ResultHandle(
                shown, (), {r.run_id: r for r in runs if _cited(r, shown)}, report.source_kind == "synthetic"
            ),
        )
        problems = [f for f in shown if f.severity != "info"]
        if problems:
            summary = f"{plural(len(runs), 'run')} analyzed. {findings[0]['summary']}"
            next_action = f"Report the finding now, with this suggestion. {problems[0].suggested_change}"
        elif shown:
            summary = f"{plural(len(runs), 'run')} analyzed. No problem was detected, but some evidence is missing: {findings[0]['summary']}"
            next_action = f"Say what is unknown, with this suggestion. {shown[0].suggested_change}"
        else:
            summary = f"{plural(len(runs), 'run')} analyzed. The selected rules found nothing."
            next_action = "Report that nothing was found. The next useful step is to compare a changed version."
        quality = report.metric("quality_passed")
        return _envelope(
            report.source_kind,
            "descriptive_only",
            summary,
            metrics=[_measurement(m) for m in report.metrics],
            coverage={
                "runs": len(runs),
                "evaluated_runs": quality.known,
                "skipped_lines": len(source.issues),
                "findings_total": len(ranked),
                "findings_shown": len(shown),
            },
            limitations=list(dict.fromkeys([*[f.limitation for f in shown[:1]], *report.limitations])),
            evidence_refs=[f["reference"] for f in findings],
            next_action=next_action,
            result=handle,
            data={"findings": findings},
        )

    def _compare(
        self,
        baseline: str,
        candidate: str,
        policy_id: str | None = None,
        max_new_failures: int | None = None,
        min_cost_reduction: float | None = None,
    ) -> dict[str, Any]:
        policy = DEFAULT_GATES
        if policy_id is not None:
            if max_new_failures is not None or min_cost_reduction is not None:
                raise ToolFailure(
                    "invalid_arguments", "Use either policy_id or thresholds, not both.", "Remove one of them."
                )
            location = None if self._project is None else self._project / POLICY_FILE
            if location is None or not location.is_file():
                raise ToolFailure(
                    "missing_policy",
                    "The project has no runproof-policy.json.",
                    "Omit policy_id, or offer runproof_recipe with topic ci.",
                )
            policy = load_policy(location)
        elif max_new_failures is not None or min_cost_reduction is not None:
            policy = GatePolicy(True, 0 if max_new_failures is None else max_new_failures, min_cost_reduction)
        if baseline == candidate:
            raise ToolFailure(
                "invalid_arguments", "Baseline and candidate are the same dataset.", "Choose two datasets."
            )
        left, right = self._open(baseline), self._open(candidate)
        if left.issues or right.issues:
            raise ToolFailure(
                "invalid_data",
                f"{len(left.issues) + len(right.issues)} lines are unreadable, so a gate cannot be evaluated reliably.",
                "Record the affected cases again.",
            )
        result = compare(
            left,
            right,
            policy=policy,
            baseline_variant=self._variant_of(baseline),
            candidate_variant=self._variant_of(candidate),
        )
        return self._comparison_data(result, left.runs, right.runs)

    def _comparison_data(
        self, c: Comparison, before: Sequence[RunRecord], after: Sequence[RunRecord], *, packaged: bool = False
    ) -> dict[str, Any]:
        """``packaged`` shows case names. A trace file's own synthetic flag must not, because anyone can set it."""
        synthetic = c.source_kind == "synthetic"
        quality = c.quality
        changes = (*quality.regressions, *quality.improvements) if quality else ()
        used = {i for change_ in changes for i in (change_.baseline_run, change_.candidate_run)}
        handle = self._register(
            "rs", _ResultHandle((), changes, {r.run_id: r for r in (*before, *after) if r.run_id in used}, synthetic)
        )
        regressions: list[dict[str, str]] = [
            {"reference": r.ref, **({"case_id": r.key.case_id} if packaged else {})}
            for r in (quality.regressions if quality else ())
        ]
        return _envelope(
            c.source_kind,
            c.decision,
            _comparison_summary(c),
            metrics=[_delta(m) for m in c.metrics if m.name != "cost_per_case"],
            coverage={
                "matched_pairs": c.matched_pairs,
                "matched_cases": c.matched_cases,
                "excluded": len(c.excluded),
                "evaluated_pairs": 0 if quality is None else quality.evaluated_pairs,
            },
            limitations=[*c.problems, *c.confounders, *c.limitations],
            evidence_refs=[r["reference"] for r in regressions[:MAX_SHOWN]],
            next_action=_comparison_next(c),
            result=handle,
            data={
                "gates": [
                    {
                        "name": g.name,
                        "status": g.status,
                        "threshold": g.threshold,
                        "observed": to_data(g.observed),
                        "unit": g.unit,
                        "reason": g.reason,
                    }
                    for g in c.gates
                ],
                "newly_failing_cases": 0 if quality is None else quality.new_failing_cases,
                "regressions": regressions[:MAX_SHOWN],
                "newly_passing_pairs": 0 if quality is None else len(quality.improvements),
                "policy_fingerprint": c.policy_fingerprint,
                "price_basis": None
                if c.price_basis is None
                else {
                    "currency": c.price_basis.currency,
                    "effective_date": c.price_basis.effective_date,
                    "fingerprint": c.price_basis.fingerprint[:16],
                    "synthetic": c.price_basis.synthetic,
                },
            },
        )

    def _evidence(self, result: str, reference: str) -> dict[str, Any]:
        item = self._handles.get(result)
        if not isinstance(item, _ResultHandle):
            raise ToolFailure(
                "unknown_handle",
                "That result handle is not valid in this session.",
                "Repeat the analysis or comparison once and use the new rs_ handle.",
            )
        excerpts: list[dict[str, Any]] = []
        if reference.startswith("F"):
            index = int(reference[1:]) - 1
            if not 0 <= index < len(item.findings):
                raise ToolFailure(
                    "unknown_reference", "The result has no such finding.", "Use a reference listed in evidence_refs."
                )
            finding = item.findings[index]
            title = f"Evidence for {reference} ({finding.rule_id}, {finding.title.lower()})."
            for example in finding.examples:
                run = item.runs.get(example.run_id)
                if run is not None:
                    excerpts.append(self._excerpt(run, None, set(example.span_ids)))
        else:
            found = next((c for c in item.changes if c.ref == reference), None)
            if found is None:
                raise ToolFailure(
                    "unknown_reference", "The result has no such case.", "Use a reference listed in evidence_refs."
                )
            title = f"Evidence for {reference}."
            for side, run_id in (("baseline", found.baseline_run), ("candidate", found.candidate_run)):
                excerpts.append(self._excerpt(item.runs[run_id], side, set()))
        return _envelope(
            "synthetic" if item.synthetic else "project",
            "descriptive_only",
            f"{title} {len(excerpts)} recorded runs.",
            coverage={"runs_shown": len(excerpts)},
            evidence_refs=[reference],
            limitations=["Records hold names, timings and counters. Inputs and outputs were never collected."],
            next_action="Reproduce the case locally to see its inputs and outputs.",
            data={"runs": excerpts},
        )

    def _excerpt(self, run: RunRecord, side: str | None, cited: set[str]) -> dict[str, Any]:
        order = sorted(run.spans, key=lambda s: s.span_id not in cited)[:10]
        chosen = {s.span_id for s in order}
        return {
            **({"side": side} if side else {}),
            "run": run.run_id[:12],
            "status": run.status,
            "quality": None if run.quality is None else ("passed" if run.quality.passed else "failed"),
            "spans_total": len(run.spans),
            "spans": [
                {
                    "operation": self._labels.operation(s.name),
                    "kind": s.kind,
                    "status": s.status,
                    "duration_ms": round(s.duration_ns / 1e6, 3),
                    **({"cited": True} if s.span_id in cited else {}),
                    **({"same_operation_number": s.tool.operation} if s.tool and s.tool.operation is not None else {}),
                    **({"attempt": s.tool.attempt} if s.tool and s.tool.attempt is not None else {}),
                    **(
                        {"input_tokens": s.model.input_tokens, "output_tokens": s.model.output_tokens}
                        if s.model
                        else {}
                    ),
                }
                for s in run.spans
                if s.span_id in chosen
            ],
        }

    def _recipe(self, topic: str) -> dict[str, Any]:
        text = recipe_text(topic)
        return _envelope(
            "none",
            "descriptive_only",
            f"Static example for {topic.replace('_', ' ')}. Nothing was changed.",
            limitations=["This is general guidance, not a measurement of the developer's agent."],
            next_action="Show the example to the developer now. Change files only after they approve a diff.",
            data={"topic": topic, "content": text},
        )


def _strip_file_name(text: str) -> str:
    return "line " + text.split(" line ", 1)[1] if ".jsonl line " in text else text


def _base_file(path: Path) -> Path:
    stem, marker, _ = path.stem.partition(".shard-")
    return path.with_name(stem + path.suffix) if marker else path


def _size(path: Path) -> int:
    shards = path.parent.glob("*.shard-*")
    related = [p for p in shards if _base_file(p) == path]
    size = sum(p.stat().st_size for p in (path, *related) if p.is_file())
    if size > MAX_DATASET_BYTES:
        raise DataError("the dataset is too large for an assistant; use the CLI")
    return size


def _read(path: Path) -> Dataset:
    _size(path)
    return read_dataset(path)


def _names(runs: Sequence[RunRecord]) -> tuple[set[str], set[str]]:
    operations = {r.name for r in runs} | {s.name for r in runs for s in r.spans}
    return operations, {s.model.model for r in runs for s in r.spans if s.model}


def _cited(run: RunRecord, findings: Sequence[Finding]) -> bool:
    return any(e.run_id == run.run_id for f in findings for e in f.examples)


def _number(number: Any) -> Any:
    return to_data(number) if isinstance(number, Decimal) else number


def _measurement(m: Measurement) -> dict[str, Any]:
    text = f"{m.label}: {value(m.value, m.unit)}"
    if m.known is not None and m.total is not None and m.known != m.total:
        text += f" (reported for {m.known} of {m.total})"
    return {"name": m.name, "value": _number(m.value), "unit": m.unit, "basis": m.basis, "display": text}


def _delta(m: Delta) -> dict[str, Any]:
    text = f"{m.label}: {value(m.baseline, m.unit)} -> {value(m.candidate, m.unit)}, {change(m)}"
    if m.reason and m.delta is None:
        text = f"{m.label}: unknown, {m.reason}"
    percent = None if m.relative_reduction is None else float(round(Decimal(str(m.relative_reduction)) * 100, 4))
    return {
        "name": m.name, "baseline": _number(m.baseline), "candidate": _number(m.candidate), "delta": _number(m.delta),
        "reduction_percent": percent, "unit": m.unit, "basis": m.basis, "display": text,
    }  # fmt: skip


def _comparison_summary(c: Comparison) -> str:
    if c.problems:
        return f"The versions cannot be compared. {c.problems[0]}"
    cost = c.metric("cost")
    if cost.delta is None:
        money = "The cost change is unknown."
    elif not cost.delta:
        money = "Cost is unchanged."
    else:
        word = "fell" if cost.delta < 0 else "rose"
        size = (
            ""
            if cost.relative_reduction is None
            else f" by {value(abs(Decimal(str(cost.relative_reduction))), 'fraction')}"
        )
        money = f"{'Estimated cost' if cost.basis == 'estimated' else 'Recorded cost'} {word}{size}."
    q = c.quality
    failed = [g for g in c.gates if g.status == "fail"]
    missing = [g for g in c.gates if g.status == "insufficient_evidence"]
    if missing:
        return f"There is not enough evidence for a decision: {missing[0].reason}. {money}"
    if q is not None and q.regressions and any(g.name == "max_new_failures" for g in failed):
        return (
            f"The candidate fails the quality check. {q.new_failing_cases} previously correct cases now fail, "
            f"out of {c.matched_cases} matched cases. {money}"
        )
    if failed:
        return f"The candidate fails a gate: {failed[0].reason}. {money}"
    if q is None or not q.evaluated_pairs:
        return f"{c.matched_cases} cases matched, but correctness is unknown. {money}"
    allowed = f"{q.new_failing_cases} newly failing cases" if q.regressions else "no newly failing cases"
    return f"The candidate has {allowed} in {c.matched_cases} matched cases. {money}"


def _comparison_next(c: Comparison) -> str:
    if c.decision == "fail":
        if c.quality and c.quality.regressions:
            return (
                "Tell the developer that the check fails, and to review these cases before merging. Use "
                "runproof_evidence only if they want details of one case."
            )
        return "Tell the developer which gate failed, and to review it before merging."
    if c.decision == "insufficient_evidence":
        return (
            "Tell the developer which evidence is missing. They need to record both versions on the same cases, with "
            "a quality check, and compare again."
        )
    return "Report the result now. If the developer wants this check on every change, offer a CI gate."


def _envelope(
    source_kind: str, decision: str, summary: str, *, metrics: list[dict[str, Any]] | None = None,
    coverage: dict[str, Any] | None = None, limitations: list[str] | None = None,
    evidence_refs: list[str] | None = None, next_action: str, result: str | None = None,
    data: dict[str, Any] | None = None, status: str = "ok", error: dict[str, str] | None = None,
) -> dict[str, Any]:  # fmt: skip
    envelope: dict[str, Any] = {
        "schema_version": TOOL_SCHEMA_VERSION, "status": status, "source_kind": source_kind, "decision": decision,
        "summary": summary.encode()[:MAX_SUMMARY_BYTES].decode(errors="ignore"), "metrics": metrics or [],
        "coverage": coverage or {}, "limitations": limitations or [], "evidence_refs": evidence_refs or [],
        "next_action": next_action, "result": result, "data": data or {}, "truncated": False,
    }  # fmt: skip
    if error is not None:
        envelope["error"] = error
    return envelope


def _bounded(envelope: dict[str, Any]) -> dict[str, Any]:
    """Drop examples from the longest list until the response fits. Decisions and limits always stay."""

    def size() -> int:
        return len(json.dumps(envelope, ensure_ascii=False).encode())

    while size() > MAX_RESPONSE_BYTES:
        lists = [v for v in envelope["data"].values() if isinstance(v, list) and v]
        lists += [r["spans"] for r in envelope["data"].get("runs", []) if r["spans"]]
        if not lists:
            break
        max(lists, key=lambda v: len(json.dumps(v))).pop()
        envelope["truncated"] = True
    return envelope
