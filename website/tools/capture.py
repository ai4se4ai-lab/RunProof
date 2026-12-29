"""Record what the website shows, by running RunProof itself.

    python website/tools/capture.py            write website/data.js and website/tools/capture.json
    python website/tools/capture.py --report FILE   also save the HTML report for a screenshot
    python website/tools/capture.py --check    fail if the committed decisions no longer match

Needs the project environment with the `mcp` extra. Everything runs in a temporary directory.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import scenarios

SITE = Path(__file__).resolve().parent.parent
ROOT = SITE.parent
DEMO = "runproof-demo"
FAILURE_LIMITS = (0, 1, 2)
COST_GATES = ("none", "0.10", "0.25")
VERSIONS = ("candidate", "shortcut", "incomplete")


def run(*args: str, cwd: Path) -> tuple[str, int]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("RUNPROOF_")} | {"NO_COLOR": "1", "COLUMNS": "80"}
    result = subprocess.run(
        [sys.executable, "-m", "runproof", *args], cwd=cwd, env=env, capture_output=True, text=True, check=False
    )
    if result.returncode == 2:
        raise SystemExit(f"runproof {' '.join(args)}\n{result.stderr}")
    return result.stdout, result.returncode


def outcomes(cwd: Path) -> dict[str, Any]:
    """Every gate combination in the page's gate lab, decided by the CLI."""
    demo = cwd / DEMO
    lines = (demo / "candidate.jsonl").read_text(encoding="utf-8").splitlines(keepends=True)
    kept = [line for line in lines if json.loads(line).get("case_id") != "case-020"]
    (cwd / "incomplete.jsonl").write_text("".join(kept), encoding="utf-8")
    found: dict[str, Any] = {}
    for version in VERSIONS:
        path = "incomplete.jsonl" if version == "incomplete" else f"{DEMO}/{version}.jsonl"
        for limit in FAILURE_LIMITS:
            for cost in COST_GATES:
                args = ["compare", f"{DEMO}/baseline.jsonl", path, "--require-complete"]
                args += ["--max-new-failures", str(limit)]
                args += [] if cost == "none" else ["--min-cost-reduction", cost]
                text, code = run(*args, "--format", "json", cwd=cwd)
                result = json.loads(text)
                found[f"{version}|{limit}|{cost}"] = {
                    "decision": result["decision"],
                    "exit": code,
                    "gates": [{k: g[k] for k in ("name", "status", "reason")} for g in result["gates"]],
                }
    return found


def cases(cwd: Path) -> dict[str, list[bool]]:
    table = {}
    for name in ("baseline", "candidate", "shortcut"):
        runs = [json.loads(x) for x in (cwd / DEMO / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()]
        runs = sorted((r for r in runs if r.get("case_id")), key=lambda r: r["case_id"])
        table[name] = [r["quality"]["passed"] for r in runs]
    return table


def everyday(cwd: Path) -> dict[str, Any]:
    """What the page shows for each everyday change. Timings are left out: they differ on every machine."""
    shown = {}
    for key, result in scenarios.record(cwd / "scenarios", run).items():
        compared = result["compare"]
        findings = [f for f in result["report"]["findings"] if f["rule_id"] != "D007"]
        shown[key] = {
            "decision": compared["decision"],
            "exit": result["exit"],
            "metrics": {
                m["name"]: [m["baseline"], m["candidate"], m["relative_reduction"]]
                for m in compared["metrics"]
                if m["name"] in ("tool_calls", "input_tokens", "cost")
            },
            "failing": [r["key"]["case_id"] for r in compared["quality"]["regressions"]],
            "missing": [e["key"]["case_id"] for e in compared["excluded"]],
            "finding": [findings[0]["title"], findings[0]["summary"]] if findings else None,
            "gates": [{k: g[k] for k in ("name", "status", "reason")} for g in compared["gates"]],
        }
    return shown


async def tools(project: Path, *, compare_only: bool = False) -> list[dict[str, Any]]:
    """One real session with the stdio server: the playground's baseline and another version."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    args = ["-I", "-m", "runproof", "mcp", "serve", "--stdio", "--project-root", str(project)]
    log: list[dict[str, Any]] = []
    async with (
        stdio_client(StdioServerParameters(command=sys.executable, args=args)) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()

        async def call(name: str, **arguments: Any) -> dict[str, Any]:
            reply = json.loads((await session.call_tool(name, arguments)).model_dump_json(by_alias=True))
            body: dict[str, Any] = reply["structuredContent"]
            log.append({"tool": name, "arguments": arguments, "result": body})
            return body

        if compare_only:
            pair = (await call("runproof_discover"))["data"]["pairs"][0]
            await call("runproof_compare", baseline=pair["baseline"], candidate=pair["candidate"])
            return log
        await call("runproof_demo")
        found = await call("runproof_discover")
        pair = found["data"]["pairs"][0]
        await call("runproof_analyze", dataset=pair["baseline"])
        compared = await call("runproof_compare", baseline=pair["baseline"], candidate=pair["candidate"])
        case = next(r for r in compared["evidence_refs"] if str(r).startswith("case-"))
        await call("runproof_evidence", result=compared["result"], reference=case)
        await call("runproof_recipe", topic="ci")
    return log


def capture() -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as folder:
        cwd = Path(folder).resolve()
        run("demo", cwd=cwd)
        data: dict[str, Any] = {"outcomes": outcomes(cwd), "cases": cases(cwd), "scenarios": everyday(cwd)}
        gates = ("--require-complete", "--max-new-failures", "0")
        data["terminal"] = {
            name: run("compare", f"{DEMO}/baseline.jsonl", f"{DEMO}/{name}.jsonl", *gates, cwd=cwd)[0]
            for name in ("candidate", "shortcut")
        }
        html = [f"{DEMO}/baseline.jsonl", f"{DEMO}/shortcut.jsonl", *gates, "--format", "html"]
        data["report"] = run("compare", *html, cwd=cwd)[0]

        for version in ("shortcut", "candidate"):
            project = cwd / f"playground-{version}"
            shutil.copytree(ROOT / "examples/agent-playground", project, ignore=shutil.ignore_patterns(".runproof"))
            for name in ("baseline", version):
                subprocess.run([sys.executable, "app.py", name], cwd=project, check=True, capture_output=True)
            if version == "shortcut":
                data["mcp"] = asyncio.run(tools(project))
            else:
                data["fixed"] = asyncio.run(tools(project, compare_only=True))[-1]

        agent = cwd / "my-agent"
        (agent / ".git").mkdir(parents=True)
        for step in (("setup", "--apply"), ("check",)):
            text, _ = run("agent", step[0], "--host", "claude-code", *step[1:], cwd=agent)
            data["terminal"][step[0]] = text.replace(sys.executable, "python").replace(str(agent), ".")
    if re.search(r"/home/|/tmp/|/Users/", json.dumps(data)):
        raise SystemExit("The capture contains a local path.")
    return data


def main() -> None:
    data = capture()
    page = {key: data[key] for key in ("outcomes", "cases", "scenarios", "mcp", "fixed")}
    if "--check" in sys.argv:
        text = (SITE / "data.js").read_text(encoding="utf-8")
        committed = json.loads(text[text.index("{") : text.rindex("}") + 1])
        if any(committed[key] != page[key] for key in ("outcomes", "cases", "scenarios")):
            raise SystemExit("website/data.js is out of date. Run: python website/tools/capture.py")
        print("website/data.js matches RunProof")
        return
    header = "// Generated by website/tools/capture.py from real RunProof output. Do not edit.\n"
    (SITE / "data.js").write_text(f"{header}window.RUNPROOF = {json.dumps(page, indent=1)};\n", encoding="utf-8")
    (SITE / "tools/capture.json").write_text(json.dumps(data["terminal"], indent=1) + "\n", encoding="utf-8")
    if "--report" in sys.argv:  # the page's report screenshot is taken from this file
        Path(sys.argv[sys.argv.index("--report") + 1]).write_text(data["report"], encoding="utf-8")
    print("Wrote website/data.js and website/tools/capture.json")


if __name__ == "__main__":
    main()
