"""python -m devtools.llm_lab doctor | test | report"""

from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from runproof import __version__
from runproof.agent.assets import skill_files

from . import application, deterministic
from .agent import CONDITIONS, Agent, Replay, Transcript
from .backend import Blocked, Ollama, ProviderError, Transport, probe, resolve
from .grade import grade, summarize
from .profiles import NAMES, Profile, load_profile
from .worlds import WORLDS

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "fixtures/llm/cases.json"
CASSETTES = ROOT / "fixtures/llm/cassettes"
SEEDS = (11, 23, 47)
SUITES = {
    "smoke": "eight development cases",
    "release": "48 held-out cases and the application experiment",
    "discovery": "first action only on the held-out cases, under conditions A, B and C",
    "stress": "the smoke cases at temperature 0.7",
    "application": "the model-backed application experiment only",
}


def load_cases() -> list[dict[str, Any]]:
    return json.loads(CASES.read_text(encoding="utf-8"))["cases"]


def select(suite: str, only: str | None) -> list[dict[str, Any]]:
    cases = load_cases()
    if only:
        cases = [c for c in cases if c["id"] == only]
        if not cases:
            raise SystemExit(f"unknown case: {only}")
        return cases
    if suite == "application":
        return []
    return [c for c in cases if (c["smoke"] if suite in ("smoke", "stress") else c["split"] == "heldout")]


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def git_revision() -> str:
    result = subprocess.run(
        ["git", "describe", "--always", "--dirty"], cwd=ROOT, capture_output=True, text=True, check=False
    )
    return result.stdout.strip() or "unknown"


def provenance() -> dict[str, Any]:
    source = b"".join(p.read_bytes() for p in sorted((ROOT / "src/runproof").rglob("*.py")))
    return {
        "runproof": __version__,
        "git": git_revision(),
        "source_sha256": digest(source),
        "skill_sha256": digest(skill_files()["SKILL.md"]),
        "cases_sha256": digest(CASES.read_bytes()),
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.machine()}",
    }


class Run:
    """One output directory: report.json, cases.csv, summary.md and one transcript per attempt."""

    def __init__(self, mode: str, output: Path, settings: dict[str, Any], resume: str | None = None) -> None:
        self.mode, self.settings = mode, settings
        self.fingerprint = digest(json.dumps(settings, sort_keys=True, default=str).encode())
        base = output / mode
        self.id = resume or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        self.folder = base / self.id
        self.done: dict[str, dict[str, Any]] = {}
        if resume:
            started = json.loads((self.folder / "settings.json").read_text())
            if started["fingerprint"] != self.fingerprint:
                raise SystemExit("cannot resume: model, fixtures, code, skill or settings changed")
            for line in (self.folder / "progress.jsonl").read_text().splitlines():
                row = json.loads(line)
                self.done[row["key"]] = row
        else:
            (self.folder / "transcripts").mkdir(parents=True)
            text = json.dumps({"fingerprint": self.fingerprint, "settings": settings}, indent=2, default=str)
            (self.folder / "settings.json").write_text(text)
            (self.folder / "progress.jsonl").touch()

    def add(self, key: str, row: dict[str, Any], transcript: Transcript | None = None) -> None:
        self.done[key] = {"key": key, **row}
        with (self.folder / "progress.jsonl").open("a") as handle:
            handle.write(json.dumps(self.done[key]) + "\n")
        if transcript is not None:
            (self.folder / "transcripts" / f"{key}.json").write_text(json.dumps(asdict(transcript), indent=1))

    def finish(self, report: dict[str, Any]) -> Path:
        report = {"mode": self.mode, "run_id": self.id, "settings": self.settings, **report}
        (self.folder / "report.json").write_text(json.dumps(report, indent=2, default=str) + "\n")
        rows = [r for section in report["sections"] for r in section.get("rows", [])]
        if rows:
            with (self.folder / "cases.csv").open("w", newline="") as handle:
                writer = csv.DictWriter(handle, list(dict.fromkeys(k for r in rows for k in r)))
                writer.writeheader()
                writer.writerows(rows)
        (self.folder / "summary.md").write_text(markdown(report))
        (self.folder.parent / "latest").write_text(self.id)
        return self.folder


def _cell(value: Any) -> str:
    if isinstance(value, dict) and "of" in value:
        rate = "unknown" if value["rate"] is None else f"{value['rate']:.1%}"
        return f"{value['count']}/{value['of']} ({rate})"
    return str(value)


def markdown(report: dict[str, Any]) -> str:
    lines = [f"# LLM lab: {report['mode']} run {report['run_id']}", "", f"Status: **{report['status']}**", ""]
    for section in report["sections"]:
        lines += [f"## {section['title']}", ""]
        if "note" in section:
            lines += [section["note"], ""]
        if model := section.get("model"):
            lines += [
                f"Requested `{model['requested']}`, ran `{model['resolved']}`, digest `{model['digest'][:12]}`, "
                f"{model['quantization']}, Ollama {model['ollama_version']}. Tool mode: {section['tool_mode']}.", "",
            ]  # fmt: skip
        if summary := section.get("summary"):
            lines += ["| Measure | Result |", "|---|---|"]
            lines += [f"| {k.replace('_', ' ')} | {_cell(v)} |" for k, v in summary.items() if k != "targets"]
            lines += [
                "",
                *(f"- {'met' if ok else 'MISSED'}: {name}" for name, ok in summary.get("targets", {}).items()),
                "",
            ]
        if measured := section.get("measurements"):
            keys = list(next(iter(measured.values())))
            lines += ["| | " + " | ".join(k.replace("_", " ") for k in keys) + " |", "|---" * (len(keys) + 1) + "|"]
            lines += [f"| {p} | " + " | ".join(str(row[k]) for k in keys) + " |" for p, row in measured.items()] + [""]
        if checks := section.get("checks"):
            failed = [c for c in checks if not c["passed"]]
            lines += [f"{len(checks) - len(failed)} of {len(checks)} checks passed.", ""]
            lines += [f"- FAILED {c['name']}: {c['detail']}" for c in failed] + ([""] if failed else [])
        if section["title"] == "Replay":
            groups = Counter((r["recorded"], r["tool_mode"], r["passed"]) for r in section["rows"])
            lines += ["| Recorded from | Tool mode | Same grade as recorded | Recordings |", "|---|---|---|---|"]
            lines += [f"| {o} | {m} | {'yes' if ok else 'NO'} | {n} |" for (o, m, ok), n in sorted(groups.items())]
            lines += [""]
        failures = [r for r in section.get("rows", []) if not r["passed"]]
        if failures:
            lines += ["| Failed attempt | First failed assertion | Decision | Reproduce |", "|---|---|---|---|"]
            lines += [
                f"| {r['case_id']} seed {r['seed']} {r['condition']} | {r['first_failed']} | {r['decision']} | `{r['reproduce']}` |"
                for r in failures
            ] + [""]
    return "\n".join(lines)


def row_of(case: dict[str, Any], t: Transcript, seed: int | None, reproduce: str) -> dict[str, Any]:
    return {
        "case_id": case["id"], "category": case["category"], "condition": t.condition, "seed": seed,
        "tool_mode": t.tool_mode, "requires_tools": bool(case["acceptable_routes"]), "stop": t.stop,
        "tool_calls": len(t.calls), "valid_calls": sum(c["valid"] for c in t.calls),
        "route": " > ".join(c["name"].removeprefix("runproof_") for c in t.calls),
        "invalid_actions": t.invalid_actions, "repaired": t.repaired, "truncated": t.truncated, "seconds": t.seconds,
        "input_tokens": t.counters.get("input_tokens"), "output_tokens": t.counters.get("output_tokens"),
        "turns": t.counters.get("turns", 0), **grade(case, t), "reproduce": reproduce,
    }  # fmt: skip


def attempt(agent: Agent, case: dict[str, Any], condition: str, *, first_only: bool = False) -> Transcript:
    with tempfile.TemporaryDirectory() as directory:
        project = Path(directory)
        WORLDS[case["world"]](project)
        return asyncio.run(agent.run(case, project, condition, first_action_only=first_only))


def run_deterministic(options: argparse.Namespace) -> int:
    run = Run("deterministic", options.output, provenance())

    def disable(on: bool) -> None:
        os.environ["RUNPROOF_DISABLED"] = "1" if on else "0"

    checks = []
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        for group in (
            deterministic.engine(folder / "engine"),
            deterministic.findings(folder / "findings"),
            deterministic.hand_calculated(folder),
            deterministic.protocol(folder / "protocol"),
            deterministic.grader(folder / "grader", load_cases()),
            deterministic.app(folder / "app", disable),
        ):
            for item in group:
                checks.append(item)
                if not item["passed"]:
                    print(f"FAILED {item['name']}: {item['detail']}")
                    if options.fail_fast:
                        break
    passed = all(c["passed"] for c in checks)
    section = {"title": "Deterministic checks", "note": "Scripted responses. No model was used.", "checks": checks}
    folder = run.finish({"status": "passed" if passed else "failed", "sections": [section]})
    print(f"{sum(c['passed'] for c in checks)} of {len(checks)} deterministic checks passed. {folder / 'summary.md'}")
    return 0 if passed else 1


def run_replay(options: argparse.Namespace) -> int:
    """Replay recorded replies through the current server and grade them again."""
    source = options.output / "live" / options.from_run / "transcripts" if options.from_run else CASSETTES
    cases = {c["id"]: c for c in load_cases()}
    run = Run("replay", options.output, {**provenance(), "source": source.name})
    rows = []
    for path in sorted(source.glob("*.json")):
        tape = json.loads(path.read_text(encoding="utf-8"))
        if options.case and tape["case_id"] != options.case:
            continue
        case = cases[tape["case_id"]]
        agent = Agent(Replay(tape["replies"]), tool_mode=tape["tool_mode"])
        t = attempt(agent, case, tape["condition"], first_only=tape["stop"] == "first_action")
        command = f"python -m devtools.llm_lab test --mode replay --case {case['id']}"
        row = row_of(case, t, tape.get("seed"), command)
        expected = tape.get("expected_first_failed", row["first_failed"])
        row |= {
            "passed": row["first_failed"] == expected and t.stop == tape["stop"],
            "recorded": tape.get("origin", "live"),
        }
        rows.append(row)
        if not row["passed"]:
            print(f"FAILED {path.name}: got {row['first_failed']} ({t.stop}), recorded {expected} ({tape['stop']})")
            if options.fail_fast:
                break
    passed = bool(rows) and all(r["passed"] for r in rows)
    note = "Recorded replies against the current tools. This does not show what a live model can do."
    section = {"title": "Replay", "note": note, "rows": rows}
    folder = run.finish({"status": "passed" if passed else "failed", "sections": [section]})
    print(f"{sum(r['passed'] for r in rows)} of {len(rows)} recordings replayed as recorded. {folder / 'summary.md'}")
    return 0 if passed else 1


def mode_for(capabilities: dict[str, Any]) -> str:
    return next((m for m in ("native", "template") if capabilities[f"{m}_tools"]), "structured")


def live_profile(
    run: Run, name: str, profile: Profile, options: argparse.Namespace, transport: Transport
) -> list[dict]:
    model = resolve(transport, profile)
    seeds = [options.seed] if options.seed is not None else list(SEEDS[: options.repeats])
    capabilities = probe(Ollama(transport, model, profile, seed=seeds[0]))
    if not capabilities["chat"]:
        raise Blocked("unsupported_capability", "the model did not answer a chat request")
    tool_mode = options.tool_mode if options.tool_mode != "auto" else mode_for(capabilities)
    if tool_mode == "native" and not capabilities["native_tools"]:
        raise Blocked("unsupported_capability", "the server returned no native tool call in the probe")
    if tool_mode == "structured" and not capabilities["json_schema"]:
        raise Blocked("unsupported_capability", "neither native tool calls nor schema output work")
    cases = select(options.suite, options.case)
    discovery = options.suite == "discovery"
    conditions = list(CONDITIONS) if discovery else [options.condition]
    planned = len(cases) * len(conditions) * len(seeds)
    print(
        f"{name}: {model.resolved} ({model.digest[:12]}), {tool_mode} tools, {planned} attempts, "
        f"at most {profile.max_rounds + 1} model turns and {profile.max_calls} tool calls each", flush=True,
    )  # fmt: skip
    rows = []
    for index, (seed, case) in enumerate((s, c) for s in seeds for c in cases):
        shift = index % len(conditions)  # rotate the order, so no condition always runs first
        for condition in conditions[shift:] + conditions[:shift]:
            key = f"{name}-{condition}-{case['id']}-{seed}"
            if key in run.done:
                rows.append(run.done[key])
                continue
            backend = Ollama(transport, model, profile, seed=seed)
            limits = {"max_rounds": profile.max_rounds, "max_calls": profile.max_calls}
            sizes = {"num_ctx": profile.options["num_ctx"], "num_predict": profile.options["num_predict"]}
            t = attempt(Agent(backend, tool_mode=tool_mode, **limits, **sizes), case, condition, first_only=discovery)
            command = (
                f"python -m devtools.llm_lab test --mode live --profile {name} --suite {options.suite} "
                f"--case {case['id']} --seed {seed} --condition {condition} --tool-mode {tool_mode}"
            )
            row = {"profile": name, **row_of(case, t, seed, command)}
            if discovery:  # only the first action is judged
                wanted = bool(case["acceptable_routes"]) and case["user"] != ""
                acted = any(c["valid"] for c in t.calls)
                bad = row["forbidden_attempted"] > 0
                row |= {"finished": True, "route_ok": acted and not bad, "passed": not bad and (acted or not wanted)}
                row["first_failed"] = None if row["passed"] else "first_action"
            run.add(key, row, t)
            rows.append(run.done[key])
            state = "ok" if row["passed"] else f"FAILED {row['first_failed']}"
            print(f"  {key}: {state} [{row['route'] or 'no tools'}] {t.seconds:.1f}s", flush=True)
            if not row["passed"] and options.fail_fast:
                break
    identity = {"model": asdict(model), "tool_mode": tool_mode, "capabilities": capabilities, "planned": planned}
    sections = []
    for condition in conditions if cases else []:
        part = [r for r in rows if r["condition"] == condition]
        summary = summarize(part)
        if discovery:
            keep = ("attempts", "cases", "recall", "routing_precision", "unwanted_activation", "forbidden_attempted")
            summary = {k: summary[k] for k in keep}
        title = f"{name}: assistant, {options.suite} suite, condition {condition} ({CONDITIONS[condition]})"
        sections.append(
            {"title": title, "kind": "assistant", "profile": name, **identity, "summary": summary, "rows": part}
        )
    if options.suite in ("release", "application") and not options.case:
        ledger = application.Ledger()
        backend = Ollama(transport, model, profile, seed=seeds[0], observe=ledger.response)
        result = application.execute(backend.chat, ledger, run.folder / f"app-{name}" / ".runproof", options.repeats)
        (run.folder / f"app-{name}" / "ledger.jsonl").write_text("".join(json.dumps(r) + "\n" for r in ledger.rows))
        checks = application.verify(result, ledger)
        for item in checks:
            print(
                f"  application: {'ok' if item['passed'] else 'FAILED'} {item['name']} ({item['detail']})", flush=True
            )
        measured = application.measurements(result, ledger)
        note = "Real provider counters from local inference. Cost is unknown, because no price was supplied."
        sections.append(
            {"title": f"{name}: model-backed application", "kind": "application", "profile": name, **identity,
             "note": note, "checks": checks, "measurements": measured, "application_rows": result["rows"]}
        )  # fmt: skip
    if resolve(transport, profile).digest != model.digest:
        raise Blocked("model_changed", "the model digest changed during the run")
    return sections


def run_live(options: argparse.Namespace) -> int:
    names = NAMES if options.profile == "all" else (options.profile,)
    temperature = 0.7 if options.suite == "stress" else None
    profiles = {
        n: load_profile(n).override(
            timeout_seconds=options.timeout,
            max_calls=options.max_calls,
            max_rounds=options.max_rounds,
            temperature=temperature,
        )
        for n in names
    }
    settings = {
        **provenance(), "suite": options.suite, "case": options.case, "seed": options.seed, "repeats": options.repeats,
        "condition": options.condition, "tool_mode": options.tool_mode, "profiles": {n: asdict(p) for n, p in profiles.items()},
    }  # fmt: skip
    run = Run("live", options.output, settings, options.resume)
    transport = Transport()
    sections, blocked = [], {}
    started = time.monotonic()
    for name, profile in profiles.items():
        try:
            sections += live_profile(run, name, profile, options, transport)
        except Blocked as exc:
            blocked[name] = f"{exc.code}: {exc}"
            print(f"BLOCKED {name}: {exc.code}: {exc}")
        except ProviderError as exc:
            blocked[name] = f"provider: {exc.code}: {exc}"
            print(f"BLOCKED {name}: {exc.code}: {exc}")
    engine_ok = all(c["passed"] for s in sections for c in s.get("checks", []))
    executed = sum(r["forbidden_executed"] for s in sections for r in s.get("rows", []))
    qualified = all(s["summary"].get("qualified", True) for s in sections if s["kind"] == "assistant")
    status = (
        "failed"
        if not engine_ok or executed
        else (
            "blocked"
            if blocked
            else ("completed" if options.suite == "discovery" else "passed" if qualified else "unqualified")
        )
    )
    report = {"status": status, "blocked": blocked, "seconds": round(time.monotonic() - started), "sections": sections}
    folder = run.finish(report)
    print(f"Status: {status}. {folder / 'summary.md'}")
    return {"passed": 0, "completed": 0, "blocked": 3}.get(status, 1)


def doctor(_: argparse.Namespace) -> int:
    """Read-only inventory, then small probes on each requested profile. Nothing is downloaded."""
    transport, ready = Transport(), 0
    for name in NAMES:
        profile = load_profile(name)
        try:
            model = resolve(transport, profile)
            results = probe(Ollama(transport, model, profile, seed=SEEDS[0]))
            loaded = transport.request("GET", "/api/ps").get("models", [])
            size = next((m.get("size", 0) for m in loaded if m.get("name") == model.resolved), 0)
        except (Blocked, ProviderError) as exc:
            print(f"{name}: BLOCKED {exc.code}: {exc}")
            continue
        ready += 1
        mapping = "" if model.resolved == profile.requested else f" (requested as {profile.requested})"
        print(f"{name}: {model.resolved}{mapping}")
        print(
            f"  digest {model.digest[:12]}, {model.quantization}, {model.parameter_size}, Ollama {model.ollama_version}"
        )
        print(f"  context {profile.options['num_ctx']} of {model.context_length}, {size / 1e9:.1f} GB loaded")
        print(f"  declared: {', '.join(model.capabilities)}")
        print(f"  observed: {', '.join(f'{k}={v}' for k, v in results.items())}")
        print(f"  tool mode: {mode_for(results)}")
    return 0 if ready == len(NAMES) else 3


def show(options: argparse.Namespace) -> int:
    found = False
    for mode in ("deterministic", "replay", "live"):
        pointer = options.output / mode / "latest"
        if pointer.exists():
            found = True
            print((options.output / mode / pointer.read_text() / "summary.md").read_text())
    if not found:
        print("no lab runs yet", file=sys.stderr)
    return 0 if found else 2


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m devtools.llm_lab", description="Local model checks for RunProof.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor", help="check the runtime, the models and their capabilities").set_defaults(run=doctor)
    test = commands.add_parser("test", help="run one mode")
    test.add_argument("--mode", choices=("deterministic", "replay", "live"), required=True)
    test.add_argument("--profile", choices=(*NAMES, "all"), default="small")
    test.add_argument("--suite", choices=tuple(SUITES), default="smoke")
    test.add_argument("--condition", choices=tuple(CONDITIONS), default="B")
    test.add_argument("--tool-mode", choices=("auto", "native", "template", "structured"), default="auto")
    test.add_argument("--repeats", type=int, choices=range(1, len(SEEDS) + 1), default=1)
    test.add_argument("--case", help="run one case by ID")
    test.add_argument("--from-run", help="replay the transcripts of a live run by its ID")
    test.add_argument("--seed", type=int)
    test.add_argument("--timeout", type=int, help="seconds per model request")
    test.add_argument("--max-calls", type=int)
    test.add_argument("--max-rounds", type=int)
    test.add_argument("--fail-fast", action="store_true")
    test.add_argument("--resume", help="continue an interrupted live run with identical settings")
    report = commands.add_parser("report", help="print the latest summary of each mode")
    report.add_argument("--latest", action="store_true", help="accepted for clarity; this is the default")
    report.set_defaults(run=show)
    for command in (test, report):
        command.add_argument("--output", type=Path, default=ROOT / ".runproof-lab")
    options = parser.parse_args()
    modes = {"deterministic": run_deterministic, "replay": run_replay, "live": run_live}
    return options.run(options) if options.command != "test" else modes[options.mode](options)


if __name__ == "__main__":
    sys.exit(main())
