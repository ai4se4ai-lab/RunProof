"""Argument parsing and exit codes. Results go to stdout, diagnostics to stderr.

Exit codes: 0 success, 1 a gate was violated, 2 invalid input, 3 insufficient evidence.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import json
import os
import platform
import sys
import tempfile
import textwrap
from collections.abc import Callable, Sequence
from pathlib import Path

from .._version import TRACE_SCHEMA_VERSION, __version__
from ..analysis.detectors import RULES, Thresholds
from ..config import project_trace_path, trace_directory, validate_project
from ..domain.records import clean_money
from ..domain.results import Comparison, Report
from ..errors import ConfigurationError, RunProofError
from ..evaluation.compare import DEFAULT_SEED
from ..evaluation.policy import POLICY_FILE, GatePolicy
from ..reporting.format import quote
from ..reporting.html import comparison_html, report_html
from ..reporting.serialize import to_json
from ..reporting.terminal import comparison_text, headline, inspect_text, report_text
from ..services import analyze, compare, load_cases, load_policy, load_prices, manifest_template
from ..storage.files import atomic_write
from ..storage.jsonl import JsonlSink
from ..storage.reader import open_regular, read_dataset

EXIT_HELP = "exit codes: 0 success, 1 gate violated, 2 invalid input, 3 insufficient evidence"


def _color(args: argparse.Namespace) -> bool:
    return not args.no_color and "NO_COLOR" not in os.environ and sys.stdout.isatty()


def _write_output(path: str, text: str, force: bool) -> None:
    """Create a report. An existing file is replaced only with --force, and only if RunProof wrote it."""
    destination = Path(path)
    if destination.exists() or destination.is_symlink():
        if not force:
            raise ConfigurationError("the output file exists; pass --force to replace a RunProof report")
        with open_regular(destination) as handle:
            head = handle.read(4096)
        if not any(marker in head for marker in (b'"report_type":', b'content="RunProof"', b'"runproof-gate-policy"')):
            raise ConfigurationError("refusing to replace a file that is not a RunProof report")
    if not destination.parent.is_dir():
        raise ConfigurationError("the output directory does not exist")
    atomic_write(destination, text.encode("utf-8"))


def _emit(args: argparse.Namespace, result: Report | Comparison) -> None:
    if args.format == "json":
        text = to_json(result)
    elif args.format == "html":
        text = report_html(result) if isinstance(result, Report) else comparison_html(result)
    elif isinstance(result, Report):
        text = report_text(result, color=_color(args) and not args.out)
    else:
        text = comparison_text(result, color=_color(args) and not args.out)
    if args.out:
        _write_output(args.out, text, args.force)
        print(f"Wrote {args.out}", file=sys.stderr)
        if isinstance(result, Comparison):
            print(f"{result.decision}: {headline(result)}", file=sys.stderr)
    else:
        sys.stdout.write(text)


def cmd_demo(args: argparse.Namespace) -> int:
    from ..demo.writer import write_demo

    result = write_demo(Path(args.out), force=args.force)
    where = args.out.rstrip("/\\") or args.out
    print("RunProof by SRVMIND demo: all data, token units and prices are synthetic.\n")
    print(comparison_text(result.comparison, color=_color(args)).split("\nLimits")[0].rstrip())
    top = result.baseline.top_finding
    if top is not None:
        print("\n" + textwrap.fill(f"Most useful finding: {top.summary}", 80, subsequent_indent="  "))
        print(
            f"Evidence: runproof inspect --input {quote(where + '/baseline.jsonl')} --run-id {top.examples[0].run_id}"
        )
    print(f"\nThe exact change ({where}/change.diff):\n{result.diff}")
    negative = result.negative_control
    text = f"Negative control ({negative.candidate.variant}): {negative.decision.upper()}. {headline(negative)}"
    print("\n" + textwrap.fill(text, 80, subsequent_indent="  "))
    print(f"\nReport: {where}/demo-report.html")
    print(f"Next:   runproof report --input {quote(where + '/baseline.jsonl')}")
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    source = args.input if args.input is not None else str(project_trace_path(args.project))
    budget = None
    if args.run_budget is not None:
        try:
            budget = clean_money(args.run_budget, "--run-budget")
        except ValueError as exc:
            raise ConfigurationError(str(exc)) from None
    result = analyze(
        source,
        prices=load_prices(args.prices) if args.prices else None,
        thresholds=Thresholds(slow_p95_seconds=args.slow_p95, run_budget=budget, budget_currency=args.budget_currency),
        rules=args.rule or None,
        strict=args.strict,
        reprice=args.reprice,
    )
    _emit(args, result)
    return 0


def _gate_policy(args: argparse.Namespace) -> GatePolicy:
    """Explicit flags override the matching fields of --policy."""
    base = load_policy(args.policy) if args.policy else GatePolicy()
    return GatePolicy(
        require_complete=args.require_complete or base.require_complete,
        max_new_failures=base.max_new_failures if args.max_new_failures is None else args.max_new_failures,
        min_cost_reduction=base.min_cost_reduction if args.min_cost_reduction is None else args.min_cost_reduction,
    )


def cmd_compare(args: argparse.Namespace) -> int:
    result = compare(
        args.baseline,
        args.candidate,
        prices=load_prices(args.prices) if args.prices else None,
        policy=_gate_policy(args),
        baseline_variant=args.baseline_variant,
        candidate_variant=args.candidate_variant,
        reprice=args.reprice,
        seed=args.seed,
        strict=True if args.strict else None,
        cases=load_cases(args.cases) if args.cases else None,
        base_cases=load_cases(args.base_cases) if args.base_cases else None,
    )
    _emit(args, result)
    return result.exit_code


def cmd_inspect(args: argparse.Namespace) -> int:
    if len(args.run_id) < 8:
        raise ConfigurationError("--run-id needs at least 8 characters")
    matches = [r for r in read_dataset(args.input).runs if r.run_id.startswith(args.run_id)]
    if len(matches) != 1:
        raise ConfigurationError("no run has that ID" if not matches else "several runs match; use the full ID")
    sys.stdout.write(inspect_text(matches[0], color=_color(args)))
    return 0


def _installed(name: str) -> str:
    if importlib.util.find_spec(name) is None:
        return "not installed"
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return "installed"


def cmd_check(args: argparse.Namespace) -> int:
    """Local checks only. Prints whether settings are present, never their values."""
    ok = True
    directory = trace_directory()
    parent = directory if directory.is_dir() else directory.absolute().parent
    try:
        with tempfile.TemporaryFile(dir=parent):
            writable = "yes"
    except OSError:
        writable, ok = "no", False
    print(f"runproof {__version__} (trace schema {TRACE_SCHEMA_VERSION})")
    print(f"python {platform.python_version()} on {platform.system()} {platform.machine()}")
    print(f"recording disabled: {'yes' if os.environ.get('RUNPROOF_DISABLED') else 'no'}")
    print(f"custom trace directory: {'yes (RUNPROOF_DIR)' if os.environ.get('RUNPROOF_DIR') else 'no'}")
    print(f"trace location writable: {writable}")
    for extra in ("mcp", "openai", "langgraph"):
        note = " (needs Python 3.11 or later)" if extra != "openai" and sys.version_info < (3, 11) else ""
        print(f"optional {extra}: {_installed(extra)}{note}")
    if Path(POLICY_FILE).is_file():
        try:
            print(f"gate policy: valid ({load_policy(POLICY_FILE).fingerprint})")
        except RunProofError as exc:
            print(f"gate policy: invalid ({exc})")
            ok = False
    else:
        print("gate policy: none (create one with: runproof policy init --dry-run)")
    print("network: not used")
    return 0 if ok else 2


def cmd_policy_init(args: argparse.Namespace) -> int:
    policy = GatePolicy(True, args.max_new_failures, args.min_cost_reduction)
    text = json.dumps(policy.to_dict(), indent=2) + "\n"
    if args.apply:
        _write_output(args.path, text, args.force)
        print(f"Wrote {args.path} ({policy.fingerprint}). Commit it so that CI and assistants use the same gates.")
    else:
        print(f"Would write {args.path} ({policy.fingerprint}):\n{text}\nApply it with: runproof policy init --apply")
    return 0


def cmd_manifest(args: argparse.Namespace) -> int:
    print(manifest_template())
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    from ..adapters.otlp import import_otlp

    with open_regular(Path(args.input)) as handle:
        result = import_otlp(handle.read(), project=validate_project(args.project), variant=args.variant)
    destination = Path(args.out)
    if destination.exists() or destination.is_symlink():
        raise ConfigurationError("the output file exists; choose a new name")
    sink = JsonlSink(destination)
    for run in result.runs:
        sink.write(run)
    sink.close()
    print(f"Imported {len(result.runs)} runs into {args.out}", file=sys.stderr)
    for code, count in result.notes:
        print(f"  {code}: {count}", file=sys.stderr)
    return 0 if result.runs else 3


def _add_output(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--format", choices=("terminal", "json", "html"), default="terminal")
    parser.add_argument("--out", metavar="PATH", help="write to a file instead of stdout")
    parser.add_argument("--force", action="store_true", help="replace an existing RunProof report at --out")
    parser.add_argument("--prices", metavar="PATH", help="local price table (JSON)")
    parser.add_argument(
        "--reprice", action="store_true", help="ignore recorded charges and price every call with --prices"
    )
    parser.add_argument("--strict", action="store_true", help="reject the input if any line is invalid")


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--no-color", action="store_true", default=argparse.SUPPRESS, help="plain output (also: NO_COLOR)"
    )
    parser = argparse.ArgumentParser(
        prog="runproof",
        description="Find an expensive or unreliable part of an AI agent, change it, and check the results. Offline.",
        epilog=EXIT_HELP,
        parents=[common],
    )
    parser.set_defaults(no_color=False)
    parser.add_argument("--version", action="version", version=f"runproof {__version__}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def add(name: str, help_text: str, run: Callable[[argparse.Namespace], int]) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=help_text, description=help_text, epilog=EXIT_HELP, parents=[common])
        sub.set_defaults(run=run)
        return sub

    demo = add("demo", "Run the offline demonstration with synthetic data.", cmd_demo)
    demo.add_argument("--out", default="./runproof-demo", metavar="DIR")
    demo.add_argument("--force", action="store_true", help="replace a previous demo in the same directory")

    report = add("report", "Analyze one trace file or a directory of traces.", cmd_report)
    source = report.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", metavar="PATH")
    source.add_argument("--project", metavar="NAME", help="read the default location of this project")
    _add_output(report)
    report.add_argument("--rule", action="append", choices=tuple(RULES), help="run only this rule (repeatable)")
    report.add_argument("--slow-p95", type=float, default=2.0, metavar="SECONDS", help="limit for D004 (default 2)")
    report.add_argument("--run-budget", metavar="AMOUNT", help="maximum cost per run for D006, for example 0.05")
    report.add_argument("--budget-currency", default="USD", metavar="CODE")

    comparison = add("compare", "Compare two variants on the same cases and apply gates.", cmd_compare)
    comparison.add_argument("baseline")
    comparison.add_argument("candidate")
    _add_output(comparison)
    comparison.add_argument("--policy", metavar="PATH", help=f"gate policy file, for example {POLICY_FILE}")
    comparison.add_argument("--require-complete", action="store_true", help="every case must be matched and evaluated")
    comparison.add_argument(
        "--max-new-failures", type=int, metavar="N", help="allowed cases that passed before and fail now"
    )
    comparison.add_argument(
        "--min-cost-reduction", type=float, metavar="FRACTION", help="0 to 1; 0.10 means at least 10%% cheaper"
    )
    comparison.add_argument("--cases", metavar="PATH", help="case register; every active case must have run")
    comparison.add_argument("--base-cases", metavar="PATH", help="the register before the change, to notice lost cases")
    comparison.add_argument("--baseline-variant", metavar="LABEL", help="select one variant from a mixed file")
    comparison.add_argument("--candidate-variant", metavar="LABEL")
    comparison.add_argument("--seed", type=int, default=DEFAULT_SEED, help="bootstrap seed")

    inspect = add("inspect", "Show the redacted span tree of one run.", cmd_inspect)
    inspect.add_argument("--input", required=True, metavar="PATH")
    inspect.add_argument("--run-id", required=True, metavar="ID", help="full ID or a unique prefix")

    add("check", "Verify the local setup without using the network.", cmd_check)

    policy = commands.add_parser("policy", help="Manage the shared gate policy.", parents=[common])
    actions = policy.add_subparsers(dest="action", required=True)
    init = actions.add_parser("init", help="Preview or create a gate policy.", parents=[common])
    mode = init.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="show the file without writing it (default)")
    mode.add_argument("--apply", action="store_true")
    init.add_argument("--path", default=POLICY_FILE)
    init.add_argument("--max-new-failures", type=int, default=0, metavar="N")
    init.add_argument("--min-cost-reduction", type=float, metavar="FRACTION")
    init.add_argument("--force", action="store_true", help="replace an existing policy")
    init.set_defaults(run=cmd_policy_init)

    add("manifest", "Print a template that describes how a trace pair was produced.", cmd_manifest)

    otlp = add("import-otlp", "Convert an OTLP/JSON trace export into a RunProof trace file.", cmd_import)
    otlp.add_argument("--input", required=True, metavar="PATH")
    otlp.add_argument("--out", required=True, metavar="PATH")
    otlp.add_argument("--project", required=True, metavar="NAME")
    otlp.add_argument("--variant", metavar="LABEL")

    from .agent import add_agent_commands
    from .suite import add_suite_commands

    add_agent_commands(commands, common)
    add_suite_commands(commands, common)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run one command and return its exit code."""
    args = build_parser().parse_args(argv)
    try:
        code: int = args.run(args)
        return code
    except RunProofError as exc:
        print(f"runproof: error: {exc}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        # The reader went away, for example `| head`. Avoid a second error at interpreter shutdown.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
    except OSError as exc:
        print(f"runproof: error: file operation failed ({type(exc).__name__})", file=sys.stderr)
        return 2


def entrypoint() -> None:
    sys.exit(main())
