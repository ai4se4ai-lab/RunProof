"""``runproof agent`` and ``runproof mcp`` commands."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from .._version import __version__
from ..agent.contracts import SCENARIOS
from ..agent.session import AgentSession
from ..errors import ConfigurationError
from ..hosts import installer
from ..hosts.profiles import HOST_IDS, PROFILES

_BINARIES = {"claude-code": "claude", "codex": "codex", "gemini-cli": "gemini", "cursor": "cursor",
             "copilot-vscode": "code", "windsurf": "windsurf", "cline": "cline", "opencode": "opencode"}  # fmt: skip


def _show_plan(plan: installer.Plan, verb: str) -> None:
    state = (
        "Applied"
        if plan.applied
        else ("Preview, nothing written" if plan.changes or plan.manual else "No changes needed")
    )
    print(f"{plan.host.name}, {plan.scope} scope: {state}")
    for change in plan.changes:
        print(f"  * {change}")
    if plan.manual:
        print("\nAdd this to the host configuration by hand:\n" + plan.manual)
    for note in plan.notes:
        print(f"  - {note}")
    if plan.changes and not plan.applied:
        print(f"\nApply with: runproof agent {verb} --host {plan.host.id} --scope {plan.scope} --apply")
    elif plan.applied and verb == "setup":
        print(f"\nNext: runproof agent check --host {plan.host.id}")
        print('Then ask your assistant: "Show me RunProof."')


def cmd_setup(args: argparse.Namespace) -> int:
    _show_plan(installer.setup(args.host, args.scope, Path(args.project_root), apply=args.apply), "setup")
    return 0


def cmd_remove(args: argparse.Namespace) -> int:
    _show_plan(installer.remove(args.host, args.scope, Path(args.project_root), apply=args.apply), "remove")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    results = installer.check(args.host, args.scope, Path(args.project_root))
    for item in results:
        print(f"  {'ok  ' if item.ok else 'FAIL'}  {item.name}: {item.detail}")
    healthy = all(r.ok for r in results)
    if healthy:
        print("\nThe local components work. This does not prove that the host loaded them. To confirm, restart the")
        print('host and ask: "Show me RunProof." The answer should mention 20 synthetic cases and 22.22%.')
    return 0 if healthy else 2


def cmd_list(args: argparse.Namespace) -> int:
    print(f"{'Host ID':<16}{'Scopes':<16}{'On PATH':<9}Native package")
    for p in PROFILES:
        scopes = ", ".join(s for s, loc in (("project", p.project), ("user", p.user)) if loc)
        found = "yes" if shutil.which(_BINARIES[p.id]) else "no"
        native = "none verified" if p.native.startswith("none") else "available"
        print(f"{p.id:<16}{scopes:<16}{found:<9}{native}")
    print("\nTested versions and pending checks: docs/hosts/compatibility.md")
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    """The same call the MCP tool makes, without a server, files or optional packages."""
    result = AgentSession().call("runproof_demo", {"scenario": args.scenario})
    if args.format == "json":
        print(json.dumps(result.data, indent=2))
    else:
        print(result.data["summary"])
        for metric in result.data["metrics"][:5]:
            print(f"  - {metric['display']}")
        print(f"\nThe change:\n{result.data['data']['policy_change']}\n\n{result.data['next_action']}")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    if sys.version_info < (3, 11) or importlib.util.find_spec("mcp") is None:
        raise ConfigurationError(
            "the MCP server needs Python 3.11 or later and the mcp extra. Install it with: "
            'python -m pip install "PATH_TO_RUNPROOF[mcp]"'
        )
    from ..mcp_server.server import serve_stdio

    root: Path | None = Path(args.project_root) if args.project_root else Path.cwd()
    if root is not None and not root.is_dir():
        raise ConfigurationError("the project root does not exist")
    plugin = os.environ.get("PLUGIN_ROOT")
    if not args.project_root and plugin and Path.cwd().is_relative_to(plugin):
        root = None  # a portable plugin starts in its own directory, which is not the developer's project
    serve_stdio(root, args.evidence_dir, args.expose_labels)
    return 0


def add_agent_commands(commands: Any, common: argparse.ArgumentParser) -> None:
    agent = commands.add_parser("agent", help="Connect RunProof to a coding assistant.", parents=[common])
    actions = agent.add_subparsers(dest="action", required=True)

    def add_host_command(name: str, text: str, run: Any, writes: bool) -> None:
        sub = actions.add_parser(name, help=text, description=text, parents=[common])
        sub.add_argument("--host", required=True, choices=HOST_IDS)
        sub.add_argument("--scope", choices=("project", "user"), default="project")
        sub.add_argument("--project-root", default=".", metavar="DIR")
        if writes:
            mode = sub.add_mutually_exclusive_group()
            mode.add_argument("--dry-run", action="store_true", help="show the changes without writing (default)")
            mode.add_argument("--apply", action="store_true")
        sub.set_defaults(run=run)

    add_host_command("setup", "Preview or apply a registration for one host.", cmd_setup, True)
    add_host_command("remove", "Preview or apply the removal of a registration.", cmd_remove, True)
    add_host_command("check", "Verify the registered server, tools and skill files.", cmd_check, False)
    listing = actions.add_parser("list", help="Show supported hosts.", parents=[common])
    listing.set_defaults(run=cmd_list)
    demo = actions.add_parser("demo", help="Run the assistant demo in memory.", parents=[common])
    demo.add_argument("--scenario", choices=SCENARIOS, default="improvement")
    demo.add_argument("--format", choices=("terminal", "json"), default="terminal")
    demo.set_defaults(run=cmd_demo)

    mcp = commands.add_parser("mcp", help="Run the local MCP server.", parents=[common])
    servers = mcp.add_subparsers(dest="action", required=True)
    serve = servers.add_parser("serve", help=f"Serve RunProof {__version__} over stdio.", parents=[common])
    serve.add_argument("--stdio", action="store_true", required=True, help="the only supported transport")
    serve.add_argument("--project-root", metavar="DIR", help="approve DIR/.runproof (default: current directory)")
    serve.add_argument("--evidence-dir", action="append", default=[], metavar="DIR", help="approve one more directory")
    serve.add_argument("--expose-labels", action="store_true", help="show project and variant names to the assistant")
    serve.set_defaults(run=cmd_serve)
