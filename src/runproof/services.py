"""Library equivalents of the CLI: read, analyze and compare without printing or exiting."""

from __future__ import annotations

import hashlib
import json
import os
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Union

from .analysis.aggregate import operation_stats, summarize
from .analysis.detectors import Context, Thresholds, run_rules
from .analysis.pricing import PriceTable, parse_price_table
from .domain.records import RunRecord, encode_run
from .domain.results import Comparison, DataIssue, Report
from .errors import ConfigurationError, DataError
from .evaluation.compare import DEFAULT_SEED, Cohort, compare_runs
from .evaluation.manifest import Manifest, compare_manifests, parse_manifest
from .evaluation.policy import GatePolicy, parse_policy
from .storage.reader import Dataset, load_json, open_regular, read_dataset
from .suite.register import MAX_REGISTER_BYTES, Register, parse_register, register_problems

Source = Union[str, "os.PathLike[str]", Dataset, Iterable[RunRecord]]
MAX_CONFIG_BYTES = 1_048_576


def _read_small(path: Path, limit: int = MAX_CONFIG_BYTES) -> bytes:
    with open_regular(path, limit) as handle:
        return handle.read(limit + 1)


def _load_document(path: Path, what: str, limit: int = MAX_CONFIG_BYTES) -> object:
    try:
        return load_json(_read_small(path, limit))
    except DataError as exc:
        raise DataError(f"{what}: {exc}") from None
    except (ValueError, RecursionError):
        raise DataError(f"{what} is not valid JSON") from None


def load_prices(path: str | os.PathLike[str]) -> PriceTable:
    """Read a price table. Rates should be strings or integers, so that no precision is lost."""
    return parse_price_table(_load_document(Path(path), "price table"))


def load_policy(path: str | os.PathLike[str]) -> GatePolicy:
    return parse_policy(_load_document(Path(path), "gate policy"))


def load_cases(path: str | os.PathLike[str]) -> Register:
    """Read a case register."""
    return parse_register(_load_document(Path(path), "case register", MAX_REGISTER_BYTES))


def _unproven_cases(register: Register, sides: Sequence[tuple[str, Dataset, str | None]]) -> list[str]:
    """Active cases without an evaluated, complete run. Counts only, because case IDs can say too much."""
    problems = []
    for side, dataset, variant in sides:
        judged = {
            r.case_id
            for r in dataset.runs
            if r.quality is not None and r.complete and (variant is None or r.variant == variant)
        }
        if missing := sum(c.case_id not in judged for c in register.active):
            problems.append(f"{missing} of {len(register.active)} active cases have no evaluated run in the {side}.")
    return problems


def load_source(source: Source, *, strict: bool = False) -> Dataset:
    if isinstance(source, Dataset):
        return source
    if isinstance(source, (str, os.PathLike)):
        return read_dataset(source, strict=strict)
    runs = tuple(source)
    if not all(isinstance(r, RunRecord) for r in runs):
        raise DataError("expected a path, a Dataset or RunRecord objects")
    digest = hashlib.sha256(b"".join(encode_run(r) for r in runs)).hexdigest()
    return Dataset(runs, (), digest, ())


def find_manifest(dataset: Dataset) -> tuple[Manifest, str] | None:
    """The manifest next to a trace file, if it lists that file. Recorded hashes must still match."""
    if len(dataset.files) != 1:
        return None
    file = dataset.files[0]
    location = file.with_name("manifest.json")
    if not location.is_file():
        return None
    try:
        raw = load_json(_read_small(location))
    except (DataError, ValueError, RecursionError):
        return None  # some other tool's manifest.json
    if not isinstance(raw, dict) or raw.get("kind") != "runproof-manifest":
        return None
    manifest = parse_manifest(raw)
    entry = manifest.variant_for(file.name)
    if entry is None:
        return None
    if entry[1].sha256 is not None and entry[1].sha256 != dataset.fingerprint:
        raise DataError(f"{file.name} changed after its manifest was written; regenerate the manifest")
    return manifest, file.name


def _manifest_prices(dataset: Dataset, manifest: tuple[Manifest, str] | None) -> PriceTable | None:
    if manifest is None or manifest[0].price_path is None:
        return None
    path = dataset.files[0].with_name(manifest[0].price_path)
    expected = manifest[0].price_sha256
    if expected is not None and hashlib.sha256(_read_small(path)).hexdigest() != expected:
        raise DataError("the price table changed after its manifest was written; pass --prices explicitly")
    return load_prices(path)


def _issues(dataset: Dataset) -> tuple[DataIssue, ...]:
    grouped = Counter((i.code, i.detail) for i in dataset.issues)
    first = {(i.code, i.detail): i for i in reversed(dataset.issues)}
    return tuple(
        DataIssue(code, count, detail, f"{first[(code, detail)].file} line {first[(code, detail)].line}")
        for (code, detail), count in sorted(grouped.items())
    )


def analyze(
    source: Source,
    *,
    prices: PriceTable | None = None,
    thresholds: Thresholds | None = None,
    rules: Sequence[str] | None = None,
    strict: bool = False,
    reprice: bool = False,
) -> Report:
    """Summarize one dataset and return ranked findings.

    ``source`` is a trace file, a directory of shards, a ``Dataset`` or ``RunRecord`` objects. Without
    ``prices``, a price table listed in the manifest next to the trace file is used.
    """
    dataset = load_source(source, strict=strict)
    manifest = find_manifest(dataset)
    table = prices or _manifest_prices(dataset, manifest)
    runs = dataset.runs
    synthetic = any(r.synthetic for r in runs) or bool(table and table.synthetic)
    metrics = summarize(runs, table, reprice=reprice)
    limitations = ["Finishing without an error does not show that a result is correct."]
    if synthetic:
        limitations.insert(0, "Synthetic data: units, rates and savings are simulated.")
    if dataset.issues:
        limitations.append(f"{len(dataset.issues)} unreadable lines were skipped, so totals may be incomplete.")
    uses_table = next(m for m in metrics if m.name == "cost").basis in ("estimated", "mixed")
    return Report(
        source_kind="synthetic" if synthetic else "project",
        fingerprint=dataset.fingerprint,
        projects=tuple(sorted({r.project for r in runs})),
        variants=tuple(sorted({r.variant for r in runs if r.variant is not None})),
        run_count=len(runs),
        metrics=metrics,
        operations=operation_stats(runs),
        findings=run_rules(Context(runs, table, thresholds or Thresholds(), reprice), rules),
        price_basis=table.basis(reprice) if table and uses_table else None,
        data_issues=_issues(dataset),
        limitations=tuple(limitations),
        input_path=os.fspath(source) if isinstance(source, (str, os.PathLike)) else None,
    )


def compare(
    baseline: Source,
    candidate: Source,
    *,
    prices: PriceTable | None = None,
    policy: GatePolicy | None = None,
    baseline_variant: str | None = None,
    candidate_variant: str | None = None,
    reprice: bool = False,
    seed: int = DEFAULT_SEED,
    strict: bool | None = None,
    cases: Register | None = None,
    base_cases: Register | None = None,
) -> Comparison:
    """Pair two variants by project, case and repetition, and apply the gates in ``policy``.

    Unreadable lines raise ``DataError`` whenever a gate is active, unless ``strict=False`` is explicit.
    With ``cases``, every active case must have run on both sides. ``base_cases`` is the register before the change, and
    shows cases that disappeared. Such a problem gives insufficient evidence, but never hides a new failure.
    """
    if base_cases is not None and cases is None:
        raise ConfigurationError("base_cases needs cases")
    strict = bool(policy and policy.active) if strict is None else strict
    left, right = load_source(baseline, strict=strict), load_source(candidate, strict=strict)
    left_manifest, right_manifest = find_manifest(left), find_manifest(right)
    problems, confounders = compare_manifests(left_manifest, right_manifest)
    table = prices
    if table is None:
        table, other = _manifest_prices(left, left_manifest), _manifest_prices(right, right_manifest)
        if table and other and table.fingerprint != other.fingerprint:
            problems.append("The manifests use different price tables. Choose one with --prices.")
        table = table or other
    intervention = None
    if left_manifest and right_manifest:
        intervention = right_manifest[0].intervention_for(right_manifest[1])
    result = compare_runs(
        Cohort(left.runs, left.fingerprint, baseline_variant),
        Cohort(right.runs, right.fingerprint, candidate_variant),
        prices=table,
        reprice=reprice,
        policy=policy,
        seed=seed,
        problems=problems,
        confounders=confounders,
        intervention=intervention,
    )
    if cases is not None:
        sides = (("baseline", left, baseline_variant), ("candidate", right, candidate_variant))
        unproven = (*register_problems(cases, base_cases), *_unproven_cases(cases, sides))
        if unproven:
            result = replace(result, problems=(*result.problems, *unproven), decision="insufficient_evidence")
    skipped = len(left.issues) + len(right.issues)
    if skipped:
        note = f"{skipped} unreadable lines were skipped, so cases may be missing."
        result = replace(result, limitations=(*result.limitations, note))
    return replace(
        result,
        baseline_path=os.fspath(baseline) if isinstance(baseline, (str, os.PathLike)) else None,
        candidate_path=os.fspath(candidate) if isinstance(candidate, (str, os.PathLike)) else None,
    )


def manifest_template() -> str:
    """A starting point for describing how two trace files were produced."""
    variant: dict[str, object] = {
        "path": "baseline.jsonl",
        "sha256": None,
        "model": "your-model",
        "seed": None,
        "configuration": {},
    }
    return json.dumps(
        {
            "schema_version": "1.0",
            "kind": "runproof-manifest",
            "synthetic": False,
            "dataset_version": "cases-v1",
            "oracle_version": "oracle-v1",
            "intervention": "Describe the one change you made",
            "changed_settings": [],
            "price_table": None,
            "variants": {"baseline": variant, "candidate": {**variant, "path": "candidate.jsonl"}},
        },
        indent=2,
    )
