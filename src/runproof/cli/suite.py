"""``runproof suite`` commands: the parts of a test suite that can be checked from files."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

from ..errors import ConfigurationError
from ..reporting.format import clean
from ..services import load_cases, load_source
from ..suite.behavior import run_behavior
from ..suite.health import check_health
from ..suite.order import order_cases
from ..suite.register import REGISTER_FILE, Case, Register, register_to_dict, save_register

MARKS = {"breaking": "BROKEN", "stale": "STALE", "missing": "MISSING", "redundant": "REDUNDANT"}


def _today() -> date:
    return date.today()


def _behavior(path: str) -> dict[str, tuple[str, ...]]:
    """What each case did in its recorded runs."""
    shown: dict[str, set[str]] = {}
    for run in load_source(path).runs:
        if run.case_id is not None:
            shown.setdefault(run.case_id, set()).update(run_behavior(run))
    return {k: tuple(sorted(v)) for k, v in shown.items()}


def cmd_init(args: argparse.Namespace) -> int:
    path = Path(args.cases)
    if path.exists() or path.is_symlink():
        raise ConfigurationError("the case register exists; edit it instead")
    shown = _behavior(args.runs)
    tools = sorted({b[5:] for names in shown.values() for b in names if b.startswith("tool:") and "!" not in b})
    register = Register(tuple(Case(name, behavior=shown[name]) for name in sorted(shown)), tools=tuple(tools))
    if not register.cases:
        raise ConfigurationError("the runs have no case IDs")
    if args.apply:
        save_register(path, register)
    verb = "Wrote" if args.apply else "Would write"
    print(f"{verb} {args.cases} with {len(register.cases)} drafts. A draft does not count until a person approves it.")
    print("Next: add the inputs, list the guarded tools, then use runproof suite approve."
          if args.apply else "Apply it with --apply.")  # fmt: skip
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    register = load_cases(args.cases)
    found = check_health(
        register,
        load_source(args.runs).runs if args.runs else None,
        field_runs=load_source(args.field).runs if args.field else None,
        today=_today(),
        max_age_days=args.max_age_days,
        min_gap_runs=args.min_gap_runs,
    )
    if args.format == "json":
        rows = [
            {"code": f.code, "kind": f.kind, "subject": f.subject, "detail": f.detail, "advice": f.advice}
            for f in found
        ]
        data = {"schema_version": "1.0", "kind": "runproof-suite-health", "active": len(register.active)}
        print(json.dumps({**data, "findings": rows}, indent=2))
    else:
        drafts = sum(c.status == "draft" for c in register.cases)
        print(f"{len(register.active)} active cases, {drafts} drafts, {len(found)} findings")
        for finding in found:
            print(f"\n{MARKS[finding.kind]}  {clean(finding.subject)}: {clean(finding.detail)}  [{finding.code}]")
            print(f"  Next: {finding.advice}")
    return 1 if found or not register.active else 0


def cmd_order(args: argparse.Namespace) -> int:
    register = load_cases(args.cases)
    judged: dict[str, list[bool]] = {}
    for run in load_source(args.history).runs if args.history else ():
        if run.case_id is not None and run.quality is not None:
            judged.setdefault(run.case_id, []).append(not run.quality.passed)
    rate = {name: sum(failed) / len(failed) for name, failed in judged.items()}
    if args.limit is not None and args.limit < 1:
        raise ConfigurationError("--limit must be at least 1")
    for case_id in order_cases(register.active, goal=args.goal, failure_rate=rate)[: args.limit]:
        print(clean(case_id))
    print("For quick feedback only. Run every active case before a merge.", file=sys.stderr)
    return 0


def _save(args: argparse.Namespace, register: Register, done: str) -> int:
    if args.apply:
        save_register(args.cases, register)
        print(f"{done}. Commit {args.cases} so that the change is reviewed.")
    else:
        row = next(c for c in register_to_dict(register)["cases"] if c["case_id"] == args.case_id)
        print(json.dumps(row, indent=2, ensure_ascii=False))
        print("\nPreview, nothing written. Apply it with --apply.")
    return 0


def cmd_approve(args: argparse.Namespace) -> int:
    expected: Any = None
    if args.expected is not None:
        try:
            expected = json.loads(args.expected)
        except ValueError:
            raise ConfigurationError(
                "--expected must be JSON; put text in double quotes, such as '\"denied\"'"
            ) from None
    behavior = None
    if args.runs:
        behavior = _behavior(args.runs).get(args.case_id)
        if behavior is None:
            raise ConfigurationError("the runs do not contain this case")
    register = load_cases(args.cases).approve(
        args.case_id, by=args.by, on=_today(), expected=expected, behavior=behavior
    )
    return _save(args, register, "Approved")


def cmd_retire(args: argparse.Namespace) -> int:
    register = load_cases(args.cases).retire(args.case_id, by=args.by, on=_today(), reason=args.reason)
    return _save(args, register, "Retired")


def add_suite_commands(
    commands: argparse._SubParsersAction[argparse.ArgumentParser], common: argparse.ArgumentParser
) -> None:
    suite = commands.add_parser("suite", help="Keep the test cases complete and up to date.", parents=[common])
    actions = suite.add_subparsers(dest="action", required=True)

    def add(name: str, help_text: str, run: Any) -> argparse.ArgumentParser:
        sub = actions.add_parser(name, help=help_text, description=help_text, parents=[common])
        sub.add_argument("--cases", default=REGISTER_FILE, metavar="PATH", help=f"case register ({REGISTER_FILE})")
        sub.set_defaults(run=run)
        return sub

    init = add("init", "Start a case register from recorded runs. Every case starts as a draft.", cmd_init)
    init.add_argument("--runs", required=True, metavar="PATH")
    init.add_argument("--apply", action="store_true", help="write the file; the default is a preview")

    check = add("check", "Find broken, stale and missing cases. Exits with 1 if there are any.", cmd_check)
    check.add_argument("--runs", metavar="PATH", help="recorded results of the current version")
    check.add_argument("--field", metavar="PATH", help="recorded runs from real use, to find behavior without a case")
    check.add_argument("--max-age-days", type=int, metavar="N", help="report reviews older than this")
    check.add_argument("--min-gap-runs", type=int, default=1, metavar="N", help="ignore rarer behavior (default 1)")
    check.add_argument("--format", choices=("terminal", "json"), default="terminal")

    order = add("order", "Print the active cases in a useful order.", cmd_order)
    order.add_argument("--goal", choices=("failures", "estimate"), required=True)
    order.add_argument("--history", metavar="PATH", help="recorded runs; cases that failed before come first")
    order.add_argument("--limit", type=int, metavar="N")

    approve = add("approve", "Record that a person checked a case and its expected answer.", cmd_approve)
    approve.add_argument("case_id")
    approve.add_argument("--by", required=True, metavar="LABEL", help="an opaque reviewer label, not an email address")
    approve.add_argument("--expected", metavar="JSON", help="the right answer, decided without copying the agent")
    approve.add_argument("--runs", metavar="PATH", help="recorded runs whose behavior is approved too")
    approve.add_argument("--apply", action="store_true", help="write the file; the default is a preview")

    retire = add("retire", "Stop using a case. It stays in the file with the reason.", cmd_retire)
    retire.add_argument("case_id")
    retire.add_argument("--by", required=True, metavar="LABEL")
    retire.add_argument("--reason", required=True, metavar="TEXT")
    retire.add_argument("--apply", action="store_true", help="write the file; the default is a preview")
