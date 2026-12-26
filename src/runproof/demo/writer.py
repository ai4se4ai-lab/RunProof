"""Write the demo to a directory without ever replacing files it does not recognize."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from ..domain.results import Comparison, Report
from ..errors import ConfigurationError
from ..evaluation.policy import GatePolicy
from ..reporting.html import comparison_html
from ..reporting.serialize import to_json
from ..services import analyze, compare
from ..storage.files import atomic_write
from ..storage.jsonl import JsonlSink
from ..storage.reader import load_json
from .agent import run_retry_fixture, run_variant
from .fixtures import DATASET_VERSION, MODEL, ORACLE_VERSION, PRICES
from .policy import BASELINE, CANDIDATE, SHORTCUT, policy_diff

STRICT_GATES = GatePolicy(require_complete=True, max_new_failures=0, min_cost_reduction=0.10)
TRACES = ("baseline.jsonl", "candidate.jsonl", "shortcut.jsonl", "retry.jsonl")
OUTPUTS = (
    *TRACES,
    "prices.json",
    "change.diff",
    "demo-comparison.json",
    "demo-negative-control.json",
    "demo-report.html",
    "comparison.html",
    "manifest.json",
)
INTERVENTION = "Reuse one stable read per run and send the order record once"
SHORTCUT_INTERVENTION = "Share lookups across all runs without checking the tenant"


@dataclass(frozen=True, slots=True)
class DemoResult:
    directory: Path
    baseline: Report
    comparison: Comparison
    negative_control: Comparison
    diff: str


def _prepare(directory: Path, force: bool) -> None:
    if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
        raise ConfigurationError("the demo destination is not a plain directory")
    existing = {p.name for p in directory.iterdir()} if directory.exists() else set()
    if not existing:
        directory.mkdir(parents=True, exist_ok=True)
        return
    if not force:
        raise ConfigurationError("the demo directory is not empty; choose another one or pass --force")
    try:
        manifest = load_json((directory / "manifest.json").read_bytes())
        recognized = manifest.get("kind") == "runproof-manifest" and manifest.get("dataset_version") == DATASET_VERSION
    except (OSError, ValueError, AttributeError):
        recognized = False
    if not recognized:
        raise ConfigurationError("refusing to overwrite: this directory was not written by runproof demo")
    if existing - set(OUTPUTS):
        raise ConfigurationError("refusing to overwrite: the directory contains files that RunProof did not write")
    for name in existing:
        (directory / name).unlink()


def write_demo(directory: Path, *, force: bool = False) -> DemoResult:
    """Run every variant through the SDK, then analyze the files it wrote."""
    _prepare(directory, force)
    policies = {"baseline": BASELINE, "candidate": CANDIDATE, "shortcut": SHORTCUT}
    for name, policy in policies.items():
        run_variant(policy, JsonlSink(directory / f"{name}.jsonl"))
    run_retry_fixture(JsonlSink(directory / "retry.jsonl"))
    prices = json.dumps(PRICES, indent=2).encode() + b"\n"
    atomic_write(directory / "prices.json", prices)
    diff = policy_diff(BASELINE, CANDIDATE)
    atomic_write(directory / "change.diff", diff.encode() + b"\n")
    manifest = {
        "schema_version": "1.0",
        "kind": "runproof-manifest",
        "synthetic": True,
        "dataset_version": DATASET_VERSION,
        "oracle_version": ORACLE_VERSION,
        "intervention": INTERVENTION,
        "changed_settings": ["policy_id", "lookup_reuse", "context_copies", "policy_fingerprint"],
        "price_table": {"path": "prices.json", "sha256": hashlib.sha256(prices).hexdigest()},
        "variants": {
            name: {
                "path": f"{name}.jsonl",
                "sha256": hashlib.sha256((directory / f"{name}.jsonl").read_bytes()).hexdigest(),
                "model": MODEL,
                "seed": None,
                **({"intervention": SHORTCUT_INTERVENTION} if name == "shortcut" else {}),
                "configuration": {**policy.to_dict(), "policy_fingerprint": policy.fingerprint},
            }
            for name, policy in policies.items()
        },
    }
    atomic_write(directory / "manifest.json", json.dumps(manifest, indent=2).encode() + b"\n")
    baseline = directory / "baseline.jsonl"
    comparison = compare(baseline, directory / "candidate.jsonl", policy=STRICT_GATES)
    negative = compare(baseline, directory / "shortcut.jsonl", policy=STRICT_GATES)
    report = analyze(baseline)
    atomic_write(directory / "demo-comparison.json", to_json(comparison).encode())
    atomic_write(directory / "demo-negative-control.json", to_json(negative).encode())
    atomic_write(directory / "demo-report.html", comparison_html(comparison, report).encode())
    return DemoResult(directory, report, comparison, negative, diff)
