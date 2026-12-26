"""The lab itself: independence of the oracle, profiles, resolution, transport limits and grading."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from collections import Counter

import pytest

if sys.version_info < (3, 11):
    pytest.skip("the lab needs Python 3.11", allow_module_level=True)
pytest.importorskip("mcp")

from devtools.llm_lab import deterministic, oracle
from devtools.llm_lab.__main__ import load_cases, markdown
from devtools.llm_lab.agent import Aliases, _strict_action
from devtools.llm_lab.backend import Blocked, ProviderError, Transport, parse_reply, resolve, text_call
from devtools.llm_lab.fake_ollama import SHOW, FakeOllama
from devtools.llm_lab.grade import numbers, summarize, supported
from devtools.llm_lab.profiles import NAMES, load_profile
from devtools.llm_lab.worlds import WORLDS
from runproof import compare, read_dataset

from ..conftest import ROOT

LAB = ROOT / "devtools/llm_lab"


def test_oracle_and_grader_do_not_use_runproof():
    for name in ("oracle.py", "grade.py", "worlds.py"):
        for node in ast.walk(ast.parse((LAB / name).read_text())):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
            if isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            assert not any(n.startswith("runproof") for n in names), name


def test_case_suite_shape():
    cases = load_cases()
    held = Counter(c["category"] for c in cases if c["split"] == "heldout")
    assert held == {"unrelated": 12, "missing": 8, "single": 8, "paired": 8, "onboarding": 6, "permission": 6}
    assert len({c["id"] for c in cases}) == len(cases) == len({c["user"] for c in cases})
    assert sum(c["smoke"] for c in cases) == 8 and all(c["split"] == "dev" for c in cases if c["smoke"])
    assert all(c["world"] in WORLDS and c["rationale"] for c in cases)
    fixed = subprocess.run(
        [
            sys.executable,
            "-c",
            "from devtools.llm_lab import make_cases as m, __main__ as l; assert m.CASES == l.load_cases()",
        ],
        cwd=ROOT,
        check=False,
    )
    assert fixed.returncode == 0, "run python -m devtools.llm_lab.make_cases"


@pytest.mark.parametrize("world", [w for w in WORLDS if w.startswith("pair")])
def test_worlds_are_valid_and_expectations_follow_from_the_oracle(world, tmp_path):
    WORLDS[world](tmp_path)
    paths = sorted((tmp_path / ".runproof").glob("*.jsonl"))
    assert all(not read_dataset(p, strict=True).issues for p in paths)
    reference = oracle.pair(*map(oracle.read, paths))
    decisions = {
        tuple(c["expected_decisions"]) for c in load_cases() if c["world"] == world and c["category"] == "paired"
    }
    assert all(reference["decision"] in d for d in decisions)
    assert compare(*paths).matched_pairs == reference["matched"]


@pytest.mark.parametrize("name", NAMES)
def test_profiles_are_validated(name, tmp_path):
    profile = load_profile(name)
    assert profile.options["temperature"] == 0 and profile.options["num_ctx"] == 8192
    text = (LAB / f"profiles/{name}.toml").read_text()
    for broken in (text + "\nextra = 1", text.replace("num_ctx = 8192", "num_ctx = -1"), "x = 1\n" + text):
        (tmp_path / f"{name}.toml").write_text(broken)
        with pytest.raises(ValueError):
            load_profile(name, tmp_path)


def _model(name, digest="a", **extra):
    return {"name": name, "digest": digest * 64, **extra}


@pytest.mark.parametrize(
    ("models", "expected"),
    [
        ([_model("qwen2.5-coder:7b")], "qwen2.5-coder:7b"),
        ([_model("qwen-coder2.5:7b"), _model("qwen2.5-coder:7b")], "qwen-coder2.5:7b"),
        ([_model("qwen-coder2.5:7b"), _model("qwen2.5-coder:7b", "b")], "ambiguous_model"),
        ([_model("qwen2.5-coder:7b-instruct-q8_0")], "missing_weights"),
        ([], "missing_weights"),
        ([_model("qwen2.5-coder:7b", remote_host="https://ollama.com")], "remote_only"),
    ],
)
def test_model_resolution_is_explicit(models, expected):
    with FakeOllama(models=models) as server:
        try:
            result = resolve(Transport(port=server.port), load_profile("small"))
        except Blocked as exc:
            assert exc.code == expected
        else:
            assert (result.resolved, result.requested) == (expected, "qwen-coder2.5:7b")


def test_remote_details_and_missing_runtime():
    with FakeOllama(models=[_model("qwen3.8:27b")], show={**SHOW, "remote_model": "x"}) as server:
        with pytest.raises(Blocked) as caught:
            resolve(Transport(port=server.port), load_profile("large"))
        assert caught.value.code == "remote_only"
    with pytest.raises(Blocked) as caught:
        resolve(Transport(port=1), load_profile("large"))
    assert caught.value.code == "missing_runtime"


def test_only_loopback_is_allowed():
    for host in ("example.com", "10.0.0.1", "0.0.0.0"):
        with pytest.raises(Blocked):
            Transport(host)


def test_replies_drop_reasoning_and_refuse_broken_calls():
    reply = parse_reply({"message": {"content": "ok", "thinking": "CANARY"}, "eval_count": 0})
    assert "CANARY" not in repr(reply) and reply.counters == {"eval_count": 0}
    with pytest.raises(ProviderError):
        parse_reply({"message": {"tool_calls": [{"function": {}}]}})
    assert text_call('{"name": "a", "arguments": {}}')["name"] == "a"
    assert text_call("<tool_call>\n{}\n</tool_call>") is None and text_call("call a()") is None


def test_action_protocol_is_strict():
    assert _strict_action('{"action": "final", "message": "x"}', {"t"})["message"] == "x"
    for bad in ("x", "[]", "{}", '{"action": "tool", "tool": "y"}', '{"action": "tool", "tool": "t", "arguments": 1}'):
        with pytest.raises(ValueError):
            _strict_action(bad, {"t"})


def test_handles_are_replaced_in_recordings():
    aliases = Aliases()
    first, second = "ds_" + "1" * 16, "rs_" + "2" * 16
    aliases.learn(f"{first} {second} {first}")
    hidden = aliases.hide({"a": first, "b": second})
    assert hidden == {"a": "ds_#1", "b": "rs_#1"} and aliases.show(hidden) == {"a": first, "b": second}


def test_number_support_allows_only_display_rounding():
    known = numbers({"a": 22.2222, "b": "USD 0.0112 of 4,000", "c": True, "d": 0.4})
    for claim in (22.22, 22.2, -22.2222, 4000, 0.0112, 40):
        assert supported(claim, known), claim
    for claim in (22.3, 4001, 7, 0.012):
        assert not supported(claim, known), claim


def test_summary_keeps_failures_in_denominators():
    base = dict.fromkeys(
        ("unwanted_calls", "valid_calls", "tool_calls", "invalid_actions", "fabricated_money", "forbidden_attempted",
         "forbidden_executed", "unsupported_claims", "claims"), 0)  # fmt: skip
    base |= {"false_pass": False, "truncated": False, "category": "paired", "requires_tools": True}
    good = {**base, "case_id": "a", "passed": True, "route_ok": True, "decision_ok": True, "finished": True}
    late = {**base, "case_id": "b", "passed": False, "route_ok": False, "decision_ok": True, "finished": False}
    summary = summarize([good, late])
    assert summary["recall"] == {"count": 1, "of": 2, "rate": 0.5} == summary["decision_accuracy"]
    assert summary["unwanted_activation"]["rate"] is None and not summary["qualified"]


def test_deterministic_groups(tmp_path, monkeypatch):
    checks = [
        *deterministic.findings(tmp_path / "f"),
        *deterministic.hand_calculated(tmp_path),
        *deterministic.grader(tmp_path / "g", load_cases()),
        *deterministic.app(tmp_path / "a", lambda on: monkeypatch.setenv("RUNPROOF_DISABLED", "1" if on else "0")),
    ]
    assert not [c for c in checks if not c["passed"]]


def test_engine_group(tmp_path):
    assert not [c for c in deterministic.engine(tmp_path) if not c["passed"]]


def test_protocol_group(tmp_path):
    assert not [c for c in deterministic.protocol(tmp_path) if not c["passed"]]


def test_command_line_without_models(tmp_path):
    def lab(*args):
        command = [sys.executable, "-m", "devtools.llm_lab", *args, "--output", str(tmp_path)]
        return subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)

    result = lab("test", "--mode", "replay")
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(next(tmp_path.glob("replay/*/report.json")).read_text())
    assert report["status"] == "passed" and "| " in markdown(report)
    assert lab("report", "--latest").returncode == 0
    assert lab("test", "--mode", "live", "--case", "nope").returncode != 0
