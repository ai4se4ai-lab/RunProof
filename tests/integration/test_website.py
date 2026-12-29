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
            assert (SITE / target.partition("#")[0]).is_file(), target
    for target in re.findall(r'url\("([^"]+)"\)', CSS):
        assert (SITE / target).is_file(), target


def test_every_icon_is_in_the_sprite():
    names = set(re.findall(r'<symbol id="([^"]+)"', (SITE / "assets/icons.svg").read_text(encoding="utf-8")))
    used = set(re.findall(r"icons\.svg#([\w-]+)", HTML)) | set(re.findall(r'mark: "([^"]+)"', SCRIPT))
    used |= set(re.findall(r'^  \w+: \["([a-z-]+)", "', SCRIPT, re.M))  # the five changes
    assert len(used) > 25
    assert used <= names, used - names


def test_session_numbers_match_the_recorded_replies():
    text = (SITE / "data.js").read_text(encoding="utf-8")
    data = json.loads(text[text.index("{") : text.rindex("}") + 1])
    failed = next(call["result"] for call in data["mcp"] if call["tool"] == "runproof_compare")
    assert (failed["decision"], data["fixed"]["result"]["decision"]) == ("fail", "pass")
    for result, shown in ((failed, "2 previously correct cases now fail"), (data["fixed"]["result"], "20.69%")):
        assert shown in result["summary"] and "20.69%" in result["summary"]
        assert shown in HTML


def test_hero_story_matches_the_demo():
    from runproof.demo.agent import record_variant
    from runproof.demo.fixtures import CASES, ORDERS
    from runproof.demo.policy import BASELINE, SHORTCUT

    hero = HTML[HTML.index('id="trial"') : HTML.index("</figure>")]
    old, new = record_variant(BASELINE), record_variant(SHORTCUT)
    broken = [b.case_id for a, b in zip(old, new, strict=True) if a.quality.passed and not b.quality.passed]
    assert re.findall(r"<code>(case-\d+)</code>", hero) == broken
    assert all(run.status == "ok" for run in (*old, *new)) and hero.count("Log: no error") == 2
    index = next(i for i, case in enumerate(CASES) if case.case_id == broken[0])
    case = CASES[index]
    assert case.order_id in hero and "It is in transit." in hero and "It was delivered." in hero
    assert (case.expected_status, ORDERS["north", case.order_id]) == ("in_transit", "delivered")
    for run, lookups in ((old[index], 2), (new[index], 0)):
        assert [span.name for span in run.spans].count("lookup_order") == lookups
        assert f"{run.spans[-1].model.input_tokens} tokens in" in hero
    assert hero.count("<code>lookup_order</code>") == 2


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


def test_case_story_matches_the_example_and_the_measurements():
    story = HTML[HTML.index('id="cases"') : HTML.index('id="start"')]
    design = (ROOT / "docs/test-suite-design.md").read_text(encoding="utf-8")  # a test checks it against the program
    printed = design[design.index("Before: ") : design.index("insufficient_evidence\n```")]
    before, after = re.findall(r"(\d+) of 33 injected faults caught", printed)
    assert re.findall(r'data-caught="(\d+)"', story) == [before, after]
    assert re.findall(r"(\d+) of 33 faults caught", story) == [before, after]
    drafts = re.findall(r"(refund-\d+) .* agent says '([^']+)'", printed)
    assert re.findall(r"<code>(refund-\d+)</code>.*?agent says <q>([^<]+)</q>", story) == drafts
    assert "refund-004 should be 'refunded'" in printed
    assert "No input exposes 10 " in printed and "For 10 faults" in story
    results = json.loads((ROOT / "devtools/suite_lab/round2.json").read_text(encoding="utf-8"))["agents"].values()
    faults = sum(agent["faults"] for agent in results)
    assert f"of {faults}<" in story
    for method in ("random", "diverse", "guided"):
        share = sum(agent[method] * agent["faults"] for agent in results) / faults
        assert f'--v:{share:.3f}">{share:.1%}'.replace(":0.", ":.") in story, method
    smoke = sum(agent["smoke"] for agent in results) / faults
    assert f">{smoke:.1%}<" in story


def test_recording_example_runs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    code = re.search(r'id="c-record">(.*?)</code>', HTML, re.S).group(1)
    case = SimpleNamespace(id="case-001", order_id="A1", expected="delivered")
    reply = SimpleNamespace(text="delivered", input_tokens=20, output_tokens=2)
    exec(code, {"cases": [case], "lookup": lambda key: key, "ask_model": lambda order: reply})
    (record,) = [json.loads(line) for line in (tmp_path / "baseline.jsonl").read_text().splitlines()]
    assert record["quality"]["passed"] is True and len(record["spans"]) == 2
