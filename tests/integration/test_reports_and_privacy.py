"""Consistent numbers across formats, inert untrusted text, and canaries that must never appear."""

from __future__ import annotations

import json
import re
import warnings
from html.parser import HTMLParser

import pytest

from runproof import MemorySink, RunProof, analyze, compare, monitor
from runproof.demo.writer import write_demo
from runproof.reporting.format import value
from runproof.reporting.html import comparison_html, report_html
from runproof.reporting.serialize import to_json
from runproof.reporting.terminal import comparison_text, inspect_text, report_text

from ..conftest import make_run, make_span
from ..unit.test_analysis import model
from ..unit.test_storage import write

HOSTILE = "<script>alert(1)</script>\"'&"


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.tags, self.attributes = [], []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.attributes += attrs


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    return write_demo(tmp_path_factory.mktemp("d") / "out")


def test_all_formats_show_the_same_numbers(demo):
    data = json.loads(to_json(demo.comparison))
    cost = next(m for m in data["metrics"] if m["name"] == "cost")
    assert (cost["baseline"], cost["candidate"], cost["delta"]) == ("0.0144", "0.0112", "-0.0032")
    for text in (comparison_text(demo.comparison), comparison_html(demo.comparison)):
        for expected in ("USD 0.01440", "USD 0.01120", "USD -0.00320 (22.22% less)", "-1,600 (40.00% less)", "20"):
            assert expected in text
    assert data["decision"] == "pass" and data["exit_code"] == 0 and data["schema_version"] == "1.0"


def test_terminal_output_fits_eighty_columns(demo):
    report = analyze(demo.directory / "baseline.jsonl")
    for text in (comparison_text(demo.comparison), comparison_text(demo.negative_control), report_text(report)):
        long = [line for line in text.splitlines() if len(line) > 80 and "runproof inspect" not in line]
        assert not long
        assert text.isascii() and "\x1b" not in text
    assert "\x1b[32mPASS" in comparison_text(demo.comparison, color=True)


def test_html_is_self_contained_and_accessible(demo):
    report = analyze(demo.directory / "baseline.jsonl")
    for text in (comparison_html(demo.comparison, report), report_html(report)):
        page = Page(text)
        assert not {"script", "link", "img", "iframe", "object", "form"} & set(page.tags)
        assert not [a for a, v in page.attributes if a in ("src", "srcset") or a.startswith("on")]
        assert all(v.startswith("#") for a, v in page.attributes if a == "href")
        assert not re.search(r"url\(|@import|https?://", text)
        assert (
            ("lang", "en") in page.attributes
            and ("scope", "col") in page.attributes
            and ("scope", "row") in page.attributes
        )
        assert "caption" in page.tags and "RunProof by SRVMIND" in text and "@media print" in text
        assert str(demo.directory) not in text  # exported files do not reveal local paths


def test_untrusted_labels_are_inert():
    runs = [make_run(HOSTILE, "baseline", spans=[make_span(HOSTILE, read_only=True, operation=1)] * 1)]
    after = [make_run(HOSTILE, "candidate", False, spans=[make_span(HOSTILE)])]
    for text in (comparison_html(compare(runs, after)), report_html(analyze(runs))):
        assert "<script" not in text and "&lt;script&gt;" in text
    # Escape sequences cannot be stored, but a renderer must not depend on that.
    evil = make_run("a\x1b[2Jb\u202e", "baseline", spans=[make_span("n\x07")])
    for text in (
        inspect_text(evil),
        report_text(analyze([evil])),
        comparison_text(compare([evil], [make_run("z", "c")])),
    ):
        assert not re.search(r"[\x00-\x09\x0b-\x1f\u202e]", text)


def test_unknown_is_never_shown_as_zero():
    text = report_text(analyze([make_run(None, passed=None)]))
    assert re.search(r"Cost +unknown", text) and re.search(r"Input tokens +unknown", text)
    assert re.search(r"Passed the quality check +unknown", text)
    zero = report_text(analyze([make_run(spans=[model(0, 0)])]))
    assert re.search(r"Input tokens +0", zero)


def test_value_formatting():
    assert value(None, "USD") == "unknown" and value(0, "tokens") == "0" and value(1_500_000, "ns") == "1.50 ms"
    assert value(-2_000_000_000, "ns") == "-2.00 s" and value(12, "ns") == "12 ns" and value(2.5, "tokens") == "2.5"


def test_canaries_never_leave_process_memory(capsys, tmp_path):
    canary = "CANARY-7f3a"
    client = RunProof("support", path="t.jsonl")

    @client.monitor(name="answer")
    def answer(prompt, *, token):
        """Handles a prompt."""
        with client.run() as run:
            with run.tool("lookup", read_only=True, operation_key=canary), run.model("m") as call:
                call.usage(input_tokens=1, output_tokens=1)
            with run.tool("again", retry_group=canary) as span:
                span.mark_error(f"message {canary}")
        raise RuntimeError(f"failed for {prompt} {token}")

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        for _ in range(2):
            with pytest.raises(RuntimeError):
                answer(canary, token=canary)
        with client.run(case_id=canary + "\n"):
            pass
    client.close()
    report = analyze("t.jsonl")
    outputs = [
        (tmp_path / "work/t.jsonl").read_text(), report_text(report), report_html(report), to_json(report),
        *(str(w.message) for w in caught), *capsys.readouterr(),
    ]  # fmt: skip
    assert len(caught) == 1 and report.run_count == 2
    assert not any(canary in text for text in outputs)


def test_only_documented_fields_are_stored():
    from ..conftest import ROOT

    sink = MemorySink()
    with RunProof("p", sink=sink) as client, client.run() as run, run.tool("t"):
        pass
    from runproof.domain.records import run_to_dict

    documented = (ROOT / "docs/privacy.md").read_text()
    data = run_to_dict(sink.runs[0])
    for name in {*data, *data["spans"][0], *data["spans"][0]["tool"]}:
        assert f"`{name}`" in documented, name


def test_skipped_lines_and_many_findings_are_disclosed():
    write("t.jsonl", make_run(), b"junk\n")
    text = report_text(analyze("t.jsonl"))
    assert "invalid_json" in text and "Skipped lines" in text and "junk" not in text
    assert "Skipped lines" in report_html(analyze("t.jsonl"))


def test_monitor_docs_example_output_is_unchanged(capsys):
    @monitor(project="support")
    def answer(order_id: str) -> str:
        return "delivered" if order_id == "A1" else "unknown"

    print(answer("A1"))
    assert capsys.readouterr().out == "delivered\n"
