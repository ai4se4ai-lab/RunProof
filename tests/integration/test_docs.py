"""Documentation and examples must run as written."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from ..conftest import ROOT

PAGES = [p for p in [*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md"), *(ROOT / "examples").rglob("*.md")]
         if "idea" not in p.parts]  # fmt: skip
EXAMPLES = ["plain_python/before.py", "plain_python/after.py", "asyncio_agent.py", "failing_comparison.py"]


def run(*command, cwd=None, code=0):
    env = {k: v for k, v in os.environ.items() if k != "NO_COLOR"}
    result = subprocess.run([str(c) for c in command], cwd=cwd, env=env, capture_output=True, text=True, check=False)
    assert result.returncode == code, result.stdout + result.stderr
    return result.stdout


def cli(*args, code=0):
    return run(sys.executable, "-m", "runproof", *args, code=code)


def blocks(page, language):
    return re.findall(rf"```{language}\n(.*?)```", (ROOT / page).read_text(encoding="utf-8"), re.S)


def anchor(heading):
    text = re.sub(r"[`*]", "", heading.strip().lower())
    return re.sub(r"[^\w\- ]", "", text).replace(" ", "-")


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_links_and_anchors_resolve(page):
    text = re.sub(r"```.*?```", "", page.read_text(encoding="utf-8"), flags=re.S)
    assert text.strip()
    for target in re.findall(r"\]\(([^)\s]+)\)", text):
        if re.match(r"https?://|mailto:", target):
            continue
        name, _, fragment = target.partition("#")
        path = (page.parent / name).resolve() if name else page
        assert path.exists(), target
        if fragment:
            headings = re.findall(r"^#+ (.+)$", path.read_text(encoding="utf-8"), re.M)
            assert fragment in {anchor(h) for h in headings}, target


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_no_unsafe_install_instruction(page):
    """The PyPI project with this name is unrelated, so no page may tell anyone to install it."""
    for line in page.read_text(encoding="utf-8").splitlines():
        if re.search(r"pip install (-U )?[\"']?runproof(\[|\s|$|`)", line):
            assert "do not" in line.lower() or "not " in line.lower(), line


def test_readme_examples_run_as_written(tmp_path):
    first, second = blocks("README.md", "python")[:2]
    Path("app.py").write_text(first, encoding="utf-8")
    assert run(sys.executable, "app.py").strip() == "delivered"
    report = cli("report", "--project", "support")
    assert "1 run analyzed" in report
    Path("explicit.py").write_text(second, encoding="utf-8")
    run(sys.executable, "explicit.py")
    assert "Repeated read" in cli("report", "--input", "support.jsonl")


def test_readme_and_quickstart_share_their_code():
    readme, quickstart = blocks("README.md", "python"), blocks("docs/quickstart.md", "python")
    assert readme[:2] == quickstart[:2]


def test_readme_shows_the_real_demo():
    shown = next(b for b in blocks("README.md", "text") if "baseline -> candidate" in b)
    actual = cli("demo")
    for line in shown.splitlines():
        if line.strip() and "Run time" not in line and "..." not in line:
            assert line in actual, line


def test_documented_commands_after_the_demo():
    cli("demo")
    folder = "runproof-demo"
    gates = ("--require-complete", "--max-new-failures", "0")
    cli("compare", f"{folder}/baseline.jsonl", f"{folder}/candidate.jsonl", *gates, "--min-cost-reduction", "0.10")
    out = cli("compare", f"{folder}/baseline.jsonl", f"{folder}/shortcut.jsonl", *gates, code=1)
    assert "case-011" in out and "case-012" in out


@pytest.mark.parametrize("name", EXAMPLES)
def test_examples_run(name):
    assert run(sys.executable, ROOT / "examples" / name)


def test_optional_examples_run():
    for module, name in (("openai", "openai_usage.py"), ("langgraph", "langgraph_agent.py")):
        pytest.importorskip(module)
        assert run(sys.executable, ROOT / "examples" / name)


def test_otlp_example():
    cli("import-otlp", "--input", str(ROOT / "examples/otlp/trace.json"), "--out", "i.jsonl", "--project", "support")
    assert "1 run" in cli("report", "--input", "i.jsonl")


def test_playground(tmp_path):
    app = ROOT / "examples/agent-playground"
    text = "".join(run(sys.executable, app / "app.py", v) for v in ("baseline", "candidate", "shortcut"))
    assert text in (app / "README.md").read_text(encoding="utf-8")
    base, policy = ".runproof/shipping-baseline.jsonl", str(app / "runproof-policy.json")
    good = json.loads(
        cli("compare", base, ".runproof/shipping-candidate.jsonl", "--policy", policy, "--format", "json")
    )
    cost = next(m for m in good["metrics"] if m["name"] == "cost")
    assert round(-100 * float(cost["delta"]) / float(cost["baseline"]), 2) == 20.69
    out = cli("compare", base, ".runproof/shipping-shortcut.jsonl", "--policy", policy, code=1)
    assert "quote-06" in out and "quote-09" in out


def test_library_snippets(tmp_path):
    cli("demo")
    for name in ("baseline", "candidate"):
        Path(f"{name}.jsonl").write_bytes(Path(f"runproof-demo/{name}.jsonl").read_bytes())
    snippet = next(b for b in blocks("docs/evaluation.md", "python") if "GatePolicy" in b)
    Path("snippet.py").write_text(snippet, encoding="utf-8")
    assert "pass 0" in run(sys.executable, "snippet.py")


def test_new_rule_tutorial_works():
    from runproof.analysis.detectors import Context, Thresholds

    from ..conftest import make_run, make_span

    scope: dict = {}
    exec(next(b for b in blocks("docs/diagnostics.md", "python") if "def no_tools" in b), scope)
    runs = [make_run("a"), make_run("b", spans=[make_span("t", read_only=True)])]
    (finding,) = scope["no_tools"](Context(runs, None, Thresholds()))
    assert (finding.affected, finding.denominator) == (1, 2)


def test_every_rule_and_stored_table_is_documented():
    from runproof.agent.contracts import TOOLS
    from runproof.analysis.detectors import RULES
    from runproof.hosts.profiles import HOST_IDS

    assert all(rule in (ROOT / "docs/diagnostics.md").read_text() for rule in RULES)
    assert all(tool.name in (ROOT / "docs/mcp.md").read_text() for tool in TOOLS)
    assert all((ROOT / f"docs/hosts/{host}.md").exists() for host in HOST_IDS)


def test_workflows_are_pinned_and_least_privilege():
    for path in [*(ROOT / ".github/workflows").glob("*.yml"), *(ROOT / "examples/ci").glob("*.yml")]:
        text = path.read_text(encoding="utf-8")
        assert re.search(r"^permissions:", text, re.M) and "pull_request_target" not in text
        for action in re.findall(r"uses: (\S+)", text):
            assert re.search(r"@[0-9a-f]{40}$", action), action


def test_no_private_data_in_tracked_files():
    listing = run("git", "ls-files", "--cached", "--others", "--exclude-standard", "-z", cwd=ROOT).split("\0")
    for name in filter(None, listing):
        path = ROOT / name
        if not path.is_file() or name.startswith("docs/idea/"):
            continue
        assert not name.endswith((".env", ".pem", ".key")) and "/.runproof/" not in f"/{name}", name
        text = path.read_bytes().decode("utf-8", "ignore")
        assert not re.search(r"/home/(?!dev\b)\w+/|/Users/\w+/|BEGIN [A-Z ]*PRIVATE KEY|ghp_[A-Za-z0-9]{30}", text), (
            name
        )


def test_acceptance_map_names_real_tests():
    named = set(re.findall(r"`(test_\w+)`", (ROOT / "docs/acceptance.md").read_text(encoding="utf-8")))
    source = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "tests").rglob("test_*.py"))
    assert named and not {n for n in named if not re.search(rf"def {n}\(", source)}
