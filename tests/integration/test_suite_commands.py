"""The suite commands, the worked example in the design document, and the evaluation lab."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from runproof.cli.main import main
from runproof.services import load_cases

from ..conftest import ROOT, make_run, make_span
from ..unit.test_storage import write


@pytest.fixture
def register(capsys):
    spans = [make_span()]
    write("base.jsonl", *[make_run("a", spans=spans), make_run("b", spans=spans)])
    write("new.jsonl", *[make_run("a", "candidate", spans=spans)])
    assert main(["suite", "init", "--runs", "base.jsonl", "--apply"]) == 0
    for name in "ab":
        assert main(["suite", "approve", name, "--by", "r1", "--expected", '"ok"', "--apply"]) == 0
    capsys.readouterr()
    return Path("runproof-cases.json")


def test_previews_write_nothing(register, capsys):
    before = register.read_bytes()
    assert main(["suite", "retire", "a", "--by", "r1", "--reason", "old"]) == 0
    assert "nothing written" in capsys.readouterr().out
    assert main(["suite", "init", "--runs", "base.jsonl", "--cases", "other.json"]) == 0
    assert register.read_bytes() == before and not Path("other.json").exists()
    assert main(["suite", "init", "--runs", "base.jsonl", "--apply"]) == 2  # never replaced


def test_compare_with_a_register(register, capsys):
    gate = ["--require-complete", "--max-new-failures", "0", "--cases", str(register)]
    write("both.jsonl", *[make_run(n, "candidate") for n in "ab"])
    assert main(["compare", "base.jsonl", "both.jsonl", *gate, "--base-cases", str(register)]) == 0
    write("less.jsonl", *[make_run("a")])
    capsys.readouterr()
    assert main(["compare", "less.jsonl", "new.jsonl", *gate]) == 3
    assert "1 of 2 active cases have no evaluated run" in " ".join(capsys.readouterr().out.split())
    assert main(["suite", "retire", "b", "--by", "r1", "--reason", "feature removed", "--apply"]) == 0
    assert main(["compare", "less.jsonl", "new.jsonl", *gate]) == 0
    assert load_cases(register).get("b").reason == "feature removed"


def test_check_reports_and_exits(register, capsys):
    assert main(["suite", "check", "--runs", "base.jsonl", "--max-age-days", "30"]) == 0
    assert main(["suite", "check", "--runs", "new.jsonl"]) == 1
    assert "MISSING  b" in capsys.readouterr().out
    write("field.jsonl", *[make_run(None, None, None, spans=[make_span("other")])])
    assert main(["suite", "check", "--runs", "base.jsonl", "--field", "field.jsonl", "--format", "json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert [(f["code"], f["subject"]) for f in data["findings"]] == [("gap", "tool:other")]


def test_order_and_invalid_input(register, capsys):
    write("history.jsonl", *[make_run("b", passed=False), make_run("a")])
    assert main(["suite", "order", "--goal", "failures", "--history", "history.jsonl", "--limit", "1"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "b\n" and "every active case" in captured.err
    for bad in (
        ["order", "--goal", "failures", "--limit", "0"],
        ["approve", "a", "--by", "r1", "--expected", "CANARY"],
        ["approve", "CANARY", "--by", "r1"],
        ["approve", "a", "--by", "r1", "--runs", "field.jsonl"],
        ["check", "--cases", "CANARY.json"],
    ):
        write("field.jsonl", *[make_run("z")])
        assert main(["suite", *bad]) == 2
        assert "CANARY" not in capsys.readouterr().err


def test_approve_can_record_the_behavior(register):
    write("new-base.jsonl", *[make_run("a", spans=[make_span("other")])])
    assert main(["suite", "approve", "a", "--by", "r2", "--runs", "new-base.jsonl", "--apply"]) == 0
    case = load_cases(register).get("a")
    assert case.behavior == ("tool:other",) and case.expected == "ok" and case.reviewed_by == "r2"


def test_the_worked_example_prints_what_the_document_shows():
    script = ROOT / "examples/test_suite/improve_suite.py"
    result = subprocess.run([sys.executable, str(script)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    page = (ROOT / "docs/test-suite-design.md").read_text(encoding="utf-8")
    shown = re.search(r"```text\n(Before: .*?)```", page, re.S)
    assert shown is not None and shown[1] == result.stdout


@pytest.mark.skipif(sys.version_info < (3, 11), reason="the lab needs Python 3.11")
def test_the_lab_agents_match_their_specification_and_the_method_beats_random():
    from devtools.suite_lab.__main__ import ALL_LABS, exposable, one

    assert {n: len(exposable(n)) for n in ALL_LABS} == {
        "orders": 9, "refunds": 9, "travel": 8, "triage": 8, "claims": 50, "rooms": 50, "restock": 34, "access": 54,
    }  # fmt: skip
    rows = [one((name, 0)) for name in ("refunds", "claims")]
    assert all(r["guided"] > r["random"] for r in rows)


@pytest.mark.skipif(sys.version_info < (3, 11), reason="the lab needs Python 3.11")
def test_the_document_quotes_the_saved_results():
    page = (ROOT / "docs/test-suite-design.md").read_text(encoding="utf-8")
    saved = json.loads((ROOT / "devtools/suite_lab/round2.json").read_text())
    for method in ("random", "diverse", "coverage", "tools_only", "guided"):
        assert f"{saved['overall'][method][0]:.1%}" in page
    assert f"{saved['apfd']['ordered']:.3f}" in page and f"{saved['apfd']['random']:.3f}" in page
