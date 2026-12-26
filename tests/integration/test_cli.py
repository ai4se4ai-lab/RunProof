"""Exit codes, streams and file handling of the command line."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from runproof import RunProof, monitor
from runproof.cli.main import main

from ..conftest import make_run
from ..unit.test_storage import write


def run(*args, **env):
    return subprocess.run(
        [sys.executable, "-m", "runproof", *args], capture_output=True, text=True, env={**os.environ, **env}
    )


@pytest.fixture
def demo(capsys):
    assert main(["demo", "--out", "./runproof-demo"]) == 0
    return capsys.readouterr().out


B, C, S = (f"./runproof-demo/{n}.jsonl" for n in ("baseline", "candidate", "shortcut"))
GATES = ["--require-complete", "--max-new-failures", "0", "--min-cost-reduction", "0.10"]


def test_demo_output_has_result_finding_evidence_change_and_next_command(demo, capsys):
    for text in (
        "PASS",
        "22.22% less",
        "Most useful finding",
        "runproof inspect --input",
        '"lookup_reuse": "run"',
        "FAIL",
        "synthetic",
        "Next:",
    ):
        assert text in demo
    command = next(line for line in demo.splitlines() if line.startswith("Evidence: ")).split()[2:]
    assert main(command) == 0
    assert "lookup_order" in capsys.readouterr().out


def test_documented_exit_codes(demo, capsys):
    assert main(["compare", B, C, *GATES, "--format", "json"]) == 0
    captured = capsys.readouterr()
    data = json.loads(captured.out)
    assert captured.err == "" and [g["status"] for g in data["gates"]] == ["pass"] * 3
    assert main(["compare", B, S, *GATES]) == 1
    assert main(["compare", B, "./runproof-demo/retry.jsonl", *GATES]) == 3
    assert main(["compare", B, "missing.jsonl"]) == 2
    assert main(["compare", B, C, "--min-cost-reduction", "0.5"]) == 1
    assert main(["compare", B, S]) == 0  # descriptive without gates
    assert main(["compare", B, C, "--max-new-failures", "-1"]) == 2
    with pytest.raises(SystemExit) as caught:
        main(["compare", B])
    assert caught.value.code == 2


def test_invalid_input_goes_to_stderr_without_content(demo, capsys):
    Path("bad.jsonl").write_text("CANARY\n")
    assert main(["compare", B, "bad.jsonl", "--require-complete"]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "bad.jsonl line 1" in captured.err and "CANARY" not in captured.err


def test_output_files_are_protected(demo, capsys):
    args = ["compare", B, C, "--format", "html", "--out", "r.html"]
    assert main(args) == 0 and capsys.readouterr().out == ""
    assert main(args) == 2
    assert main([*args, "--force"]) == 0
    Path("mine.txt").write_text("precious")
    assert main(["report", "--input", B, "--out", "mine.txt", "--force"]) == 2
    assert Path("mine.txt").read_text() == "precious"
    assert main(["report", "--input", B, "--out", "no/such/dir.txt"]) == 2


def test_project_resolves_to_the_recorded_location(capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("RUNPROOF_DIR", str(tmp_path / "elsewhere"))

    @monitor(project="support")
    def f():
        return 1

    f()
    assert main(["report", "--project", "support"]) == 0
    assert "1 run analyzed" in capsys.readouterr().out
    assert main(["report", "--project", "../x"]) == 2


def test_report_options(demo, capsys):
    assert main(["report", "--input", B, "--rule", "D002"]) == 0
    assert "No findings" in capsys.readouterr().out
    assert main(["report", "--input", B, "--run-budget", "0.0001", "--rule", "D006", "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["findings"][0]["rule_id"] == "D006"
    assert main(["report", "--input", B, "--run-budget", "lots"]) == 2
    assert main(["report", "--input", B, "--prices", "missing.json"]) == 2
    assert main(["report", "--input", B, "--slow-p95", "-1"]) == 2


def test_inspect_requires_one_match(demo):
    run_id = json.loads(Path(B).read_text().splitlines()[0])["run_id"]
    assert main(["inspect", "--input", B, "--run-id", run_id[:12]]) == 0
    assert main(["inspect", "--input", B, "--run-id", "0" * 32]) == 2
    assert main(["inspect", "--input", B, "--run-id", "ab"]) == 2


def test_policy_preview_apply_and_use(demo, capsys):
    assert main(["policy", "init", "--dry-run"]) == 0 and not Path("runproof-policy.json").exists()
    assert main(["policy", "init", "--apply", "--min-cost-reduction", "0.1"]) == 0
    assert main(["policy", "init", "--apply"]) == 2
    capsys.readouterr()
    assert main(["compare", B, C, "--policy", "runproof-policy.json", "--format", "json"]) == 0
    first = json.loads(capsys.readouterr().out)
    assert main(["compare", B, C, *GATES, "--format", "json"]) == 0
    assert first["policy_fingerprint"] == json.loads(capsys.readouterr().out)["policy_fingerprint"]
    assert main(["compare", B, C, "--policy", "runproof-policy.json", "--min-cost-reduction", "0.9"]) == 1
    assert main(["check"]) == 0 and "gate policy: valid" in capsys.readouterr().out
    Path("runproof-policy.json").write_text("{}")
    assert main(["check"]) == 2


def test_check_prints_no_environment_values(capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("RUNPROOF_DIR", str(tmp_path / "CANARY"))
    monkeypatch.setenv("OPENAI_API_KEY", "CANARY")
    assert main(["check"]) == 0
    out = capsys.readouterr().out
    assert "CANARY" not in out and "custom trace directory: yes" in out


def test_module_version_help_and_color_flags():
    assert run("--version").stdout.startswith("runproof 0.1.0")
    help_text = run("compare", "--help").stdout
    assert "exit codes" in help_text and "at least 10% cheaper" in help_text
    assert run().returncode == 2
    write("t.jsonl", make_run())
    assert "\x1b" not in run("report", "--input", "t.jsonl", "--no-color").stdout
    assert "\x1b" not in run("--no-color", "report", "--input", "t.jsonl", NO_COLOR="1").stdout


def test_closed_pipe_is_quiet():
    write("t.jsonl", make_run())
    command = f'"{sys.executable}" -m runproof report --input t.jsonl --format json | head -c 1'
    result = subprocess.run(command, shell=True, capture_output=True, text=True)
    assert "Traceback" not in result.stderr


def test_reports_work_on_a_shard_directory(capsys):
    for _ in range(2):
        with RunProof("p", process_shards=True) as client, client.run():
            pass
    assert main(["report", "--input", ".runproof", "--strict"]) == 0
    assert "2 runs analyzed" in capsys.readouterr().out


def test_manifest_template_is_valid(capsys):
    assert main(["manifest"]) == 0
    from runproof.evaluation.manifest import parse_manifest

    parse_manifest(json.loads(capsys.readouterr().out))
