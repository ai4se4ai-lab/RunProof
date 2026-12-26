"""Plain text that fits 80 columns. Colour only repeats what the words already say."""

from __future__ import annotations

import textwrap
from collections.abc import Sequence

from ..analysis.detectors import plural
from ..analysis.workflow import workflow_view
from ..domain.records import RunRecord
from ..domain.results import Comparison, Finding, Report
from .format import FOOTER, change, clean, coverage, quote, value

WIDTH = 78
_CODES = {"bold": "1", "red": "31", "green": "32", "yellow": "33"}
VERDICTS = {
    "pass": ("PASS", "green"),
    "fail": ("FAIL", "red"),
    "insufficient_evidence": ("INSUFFICIENT EVIDENCE", "yellow"),
    "descriptive_only": ("DESCRIPTIVE ONLY", "bold"),
}


class Painter:
    def __init__(self, color: bool) -> None:
        self.color = color

    def __call__(self, text: str, style: str) -> str:
        return f"\x1b[{_CODES[style]}m{text}\x1b[0m" if self.color else text


def _wrap(text: str, indent: int = 2, first: str | None = None) -> str:
    pad = " " * indent
    return textwrap.fill(clean(text), WIDTH, initial_indent=pad if first is None else first, subsequent_indent=pad)


def _table(rows: Sequence[Sequence[str]], *, align: str) -> list[str]:
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    return [
        "  "
        + "  ".join(c.rjust(w) if a == "r" else c.ljust(w) for c, w, a in zip(row, widths, align, strict=True)).rstrip()
        for row in rows
    ]


def _finding(f: Finding, number: int, path: str | None, paint: Painter) -> list[str]:
    lines = [paint(f"{number}. {f.title}: {clean(f.operation)[:40]}", "bold") + f"  [{f.rule_id}, {f.severity}]"]
    lines.append(_wrap(f.summary, 3))
    for m in f.measurements:
        lines.append(_wrap(f"{m.label}: {value(m.value, m.unit)}", 5, "   - "))
    lines.append(_wrap(f"Limit: {f.limitation}", 3))
    lines.append(_wrap(f"Next: {f.suggested_change}", 3))
    if f.examples and path is not None:
        lines.append(f"   Evidence: runproof inspect --input {quote(path)} \\\n     --run-id {f.examples[0].run_id}")
    return lines


def report_text(report: Report, *, color: bool = False, max_findings: int = 3) -> str:
    paint = Painter(color)
    top = report.top_finding
    source = "synthetic data" if report.source_kind == "synthetic" else "project data"
    lines = [paint(f"{plural(report.run_count, 'run')} analyzed", "bold") + f" ({source})"]
    if top is None:
        lines.append(_wrap("No findings." if report.run_count else "The dataset contains no runs.", 0))
    actionable = [f for f in report.findings if f.severity != "info"]
    missing = [f for f in report.findings if f.severity == "info"]
    for number, finding in enumerate(actionable[:max_findings], start=1):
        lines += ["", *_finding(finding, number, report.input_path, paint)]
    if len(actionable) > max_findings:
        lines.append(f"\n  {len(actionable) - max_findings} more findings: use --format json or html.")
    if report.run_count:
        lines += ["", paint("Measurements", "bold")]
        rows = [[m.label, value(m.value, m.unit), coverage(m) or m.note or ""] for m in report.metrics]
        for row, m in zip(rows, report.metrics, strict=True):
            if m.name == "cost" and m.value is not None:
                row[2] = f"{m.basis}, {'synthetic rates' if report.source_kind == 'synthetic' else 'local rates'}"
        lines += [line[:WIDTH] for line in _table([[clean(c) for c in r] for r in rows], align="lrl")]
    if missing:
        lines += ["", paint("Unknown so far", "bold")]
        for f in missing:
            lines.append(_wrap(f"{f.operation}: {f.summary} {f.suggested_change}", 4, "  - "))
    if report.data_issues:
        lines += ["", paint("Skipped lines", "bold")]
        lines += [
            _wrap(f"{i.count} x {i.code} ({i.detail}), first at {i.location}", 4, "  - ") for i in report.data_issues
        ]
    lines += ["", paint("Limits", "bold"), *(_wrap(text, 4, "  - ") for text in report.limitations)]
    return "\n".join(lines) + "\n"


def headline(c: Comparison) -> str:
    """One sentence that states quality first and cost second."""
    if c.problems:
        return c.problems[0]
    parts = []
    q = c.quality
    if q is None or not q.evaluated_pairs:
        parts.append("Quality is unknown.")
    elif q.regressions:
        parts.append(f"{q.new_failing_cases} previously correct cases now fail.")
    else:
        parts.append(f"No new failures in {q.evaluated_pairs} evaluated pairs.")
    cost = c.metric("cost")
    kind = "estimated synthetic cost" if c.source_kind == "synthetic" else f"{cost.basis} cost"
    if cost.delta is None:
        parts.append("Cost change is unknown.")
    elif not cost.delta:
        parts.append(f"{kind.capitalize()} is unchanged.")
    else:
        parts.append(f"{kind.capitalize()} changed by {change(cost)}.")
    return " ".join(parts)


def comparison_text(c: Comparison, *, color: bool = False) -> str:
    paint = Painter(color)
    verdict, style = VERDICTS[c.decision]
    lines = [f"{paint(verdict, style)}  {clean(c.baseline.variant or '?')} -> {clean(c.candidate.variant or '?')}"]
    lines.append(_wrap(headline(c)))
    if c.intervention and c.matched_pairs:
        lines.append(_wrap(f"Change: {c.intervention}."))
    if c.metrics:
        rows = [["", "Baseline", "Candidate", "Change"]]
        repeated = c.matched_cases != c.matched_pairs
        for m in c.metrics:
            if m.name == "cost_per_case" and not repeated:
                continue  # same change as the total
            suffix = ""
            if m.name == "quality_passed" and c.quality:
                suffix = f"/{c.quality.evaluated_pairs}"
            before, after = (value(v, m.unit) + (suffix if v is not None else "") for v in (m.baseline, m.candidate))
            rows.append([m.label, before, after, change(m)])
        lines += ["", *_table(rows, align="lrrl")]
        for m in c.metrics:
            if m.delta is None and m.reason and m.name != "cost_per_case":
                lines.append(_wrap(f"{m.label}: {m.reason}.", 4, "  ! "))
    if c.quality and c.quality.regressions:
        lines += ["", paint("Newly failing cases", "bold")]
        for item in c.quality.regressions[:10]:
            repetition = f" repetition {item.key.repetition_id}" if item.key.repetition_id else ""
            lines.append(
                f"  - {clean(item.key.case_id)}{clean(repetition)}  ({item.ref}, run {item.candidate_run[:12]})"
            )
        if len(c.quality.regressions) > 10:
            lines.append(f"  ... {len(c.quality.regressions) - 10} more in --format json")
    if c.gates:
        lines += ["", paint("Gates", "bold")]
        lines += [_wrap(f"{g.name}: {VERDICTS[g.status][0].lower()} - {g.reason}", 4, "  - ") for g in c.gates]
    if c.excluded:
        lines += ["", paint(f"Excluded: {len(c.excluded)}", "bold")]
        for e in c.excluded[:5]:
            lines.append(_wrap(f"{e.key.case_id if e.key else '?'}: {e.reason}", 4, "  - "))
    notes = [*c.problems[1:], *(f"Confounder: {x}" for x in c.confounders), *c.limitations]
    if c.execution_regressions:
        notes.insert(0, f"{c.execution_regressions} cases completed before and raise or stop now.")
    if c.intervals:
        for i in c.intervals:
            notes.append(f"95% interval for {i.metric}: {i.low:.6g} to {i.high:.6g} {i.unit} over {i.cases} cases.")
    if c.matched_pairs:
        notes.append(c.interval_note)
    if c.price_basis:
        p = c.price_basis
        notes.append(f"Prices: {p.table_id}, {p.currency}, effective {p.effective_date}, sha256 {p.fingerprint[:12]}.")
    if notes:
        lines += ["", paint("Limits", "bold"), *(_wrap(text, 4, "  - ") for text in notes)]
    return "\n".join(lines) + "\n"


def inspect_text(run: RunRecord, *, color: bool = False) -> str:
    """A span tree. It shows labels, timings and counters, which is everything a record holds."""
    paint = Painter(color)
    quality = "unknown" if run.quality is None else ("passed" if run.quality.passed else "failed")
    lines = [
        paint(f"{clean(run.name)}", "bold") + f"  {run.status}  {value(run.duration_ns, 'ns')}",
        f"  run {run.run_id}",
        _wrap(f"case {run.case_id or 'unknown'}, variant {run.variant or 'unknown'}, quality {quality}"),
    ]
    view = workflow_view(run)
    for node in view.nodes:
        s = node.span
        details: list[str] = [s.kind]
        if s.tool:
            details.append("read-only" if s.tool.read_only else "not declared read-only")
            if s.tool.operation is not None:
                details.append(f"operation #{s.tool.operation}")
            if s.tool.retry_group is not None:
                details.append(f"retry group #{s.tool.retry_group} attempt {s.tool.attempt}")
        if s.model:
            details.append(clean(s.model.model))
            details.append(f"in {value(s.model.input_tokens, 'tokens')}, out {value(s.model.output_tokens, 'tokens')}")
        if node.concurrent_with:
            details.append(f"overlaps {len(node.concurrent_with)}")
        failure = f" {s.error_class}" if s.error_class else ""
        lines.append(
            _wrap(
                f"{s.name}  {s.status}{failure}  {value(s.duration_ns, 'ns')}  [{', '.join(details)}]",
                6 + 2 * node.depth,
                "  " * (node.depth + 1) + "- ",
            )
        )
    if not run.complete:
        lines.append(_wrap(f"Incomplete record: {run.dropped_spans} spans dropped, {run.incomplete_spans} unfinished."))
    lines += ["", _wrap(view.disclaimer, 0)]
    return "\n".join(lines) + "\n"


def footer() -> str:
    return FOOTER
