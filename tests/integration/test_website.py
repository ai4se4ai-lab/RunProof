"""The website must match the tool it describes, and must not load anything from elsewhere."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from types import SimpleNamespace

import pytest

from ..conftest import ROOT

SITE = ROOT / "website"
if not SITE.is_dir():  # the source archive leaves the website out
    pytest.skip("no website in this copy", allow_module_level=True)

HTML = (SITE / "index.html").read_text(encoding="utf-8")
CSS = (SITE / "styles.css").read_text(encoding="utf-8")
SCRIPT = (SITE / "app.js").read_text(encoding="utf-8")


def test_recorded_decisions_match_the_tool():
    pytest.importorskip("mcp")
    command = [sys.executable, str(SITE / "tools/capture.py"), "--check"]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr


def test_local_files_and_anchors_exist():
    ids = re.findall(r'\bid="([^"]+)"', HTML)
    assert len(ids) == len(set(ids))
    for target in re.findall(r'(?:href|src|data-gif)="([^"]+)"', HTML):
        if target.startswith("#"):
            assert target[1:] in ids, target
        elif not target.startswith("https://"):
            assert (SITE / target).is_file(), target
    for target in re.findall(r'url\("([^"]+)"\)', CSS):
        assert (SITE / target).is_file(), target


def test_repository_links_point_to_real_files():
    links = re.findall(r"github\.com/ai4se4ai-lab/RunProof/(?:blob|tree)/main/([^\"#]+)", HTML)
    links += re.findall(r'guide: "([^"]+)"', SCRIPT)
    assert len(links) > 5
    for link in links:
        assert (ROOT / link).exists(), link


def test_page_loads_nothing_from_other_sites():
    loaded = re.findall(r'<(?:script|img|link|iframe)\b[^>]*?(?:src|href)="([^"]+)"', HTML)
    assert loaded and not [x for x in loaded if "//" in x]
    assert "//" not in "".join(re.findall(r"url\(([^)]+)\)|@import (.+)", CSS)[0])
    assert not re.search(r"\bfetch\(|XMLHttpRequest|sendBeacon|innerHTML", SCRIPT)


def test_every_host_and_tool_is_shown():
    from runproof.agent.contracts import TOOLS
    from runproof.hosts.profiles import HOST_IDS

    assert all(f'id: "{host}"' in SCRIPT and (ROOT / f"docs/hosts/{host}.md").exists() for host in HOST_IDS)
    assert all(f"{tool.name}: [" in SCRIPT for tool in TOOLS)


def test_no_unsafe_install_instruction():
    for text in (HTML, SCRIPT):
        assert not re.search(r"pip install (-U )?[\"']?runproof\b", text)


def test_measured_numbers_come_from_the_validation_report():
    report = (ROOT / "VALIDATION_REPORT.md").read_text(encoding="utf-8")
    for shown, source in (
        ("4,182", "4,182"), ("3,051", "3,051"), ("72 of 72", "72 of 72"), ("42 of 72", "42 of 72"),
        ("54, fails", "54 of 60"), ("50 microseconds", "50 µs"),
    ):  # fmt: skip
        assert shown in HTML and source in report, shown


def test_recording_example_runs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    code = re.search(r'id="c-record">(.*?)</code>', HTML, re.S).group(1)
    case = SimpleNamespace(id="case-001", order_id="A1", expected="delivered")
    reply = SimpleNamespace(text="delivered", input_tokens=20, output_tokens=2)
    exec(code, {"cases": [case], "lookup": lambda key: key, "ask_model": lambda order: reply})
    (record,) = [json.loads(line) for line in (tmp_path / "baseline.jsonl").read_text().splitlines()]
    assert record["quality"]["passed"] is True and len(record["spans"]) == 2
