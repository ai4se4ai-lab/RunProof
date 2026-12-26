"""Self-contained HTML: no scripts, no external resources, readable in print."""

from __future__ import annotations

from collections.abc import Sequence
from html import escape
from pathlib import PurePath

from ..domain.results import Comparison, Finding, Report
from .format import FOOTER, change, clean, coverage, quote, value
from .terminal import VERDICTS, headline

_CSS = """
:root{color-scheme:light dark;--bg:#fff;--fg:#1b1f24;--muted:#57606a;--line:#d0d7de;--soft:#f6f8fa;--good:#116329;
--bad:#a40e26;--warn:#7d4e00;--focus:#0550ae}
@media(prefers-color-scheme:dark){:root{--bg:#0d1117;--fg:#e6edf3;--muted:#9da7b1;--line:#30363d;--soft:#161b22;
--good:#56d364;--bad:#ff7b72;--warn:#e3b341;--focus:#79c0ff}}
*{box-sizing:border-box}body{margin:0 auto;max-width:62rem;padding:2rem 1.25rem;background:var(--bg);color:var(--fg);
font:1rem/1.55 system-ui,sans-serif}h1{font-size:1.6rem;margin:0 0 .25rem}h2{font-size:1.2rem;margin:2.25rem 0 .75rem}
h3{font-size:1rem;margin:0 0 .35rem}p{margin:.35rem 0;max-width:70ch}.muted{color:var(--muted)}
.verdict{border:1px solid var(--line);border-left:.4rem solid var(--muted);padding:1rem 1.25rem;margin:1.25rem 0;
background:var(--soft)}.verdict strong{font-size:1.1rem}.pass{border-left-color:var(--good)}.fail{border-left-color:var(--bad)}
.insufficient_evidence{border-left-color:var(--warn)}.wide{overflow-x:auto}table{border-collapse:collapse;width:100%}
caption{text-align:left;color:var(--muted);padding-bottom:.4rem}th,td{border-bottom:1px solid var(--line);
padding:.45rem .75rem .45rem 0;text-align:left;vertical-align:top}td.n,th.n{text-align:right;
font-variant-numeric:tabular-nums}details{border:1px solid var(--line);padding:.7rem 1rem;margin:.6rem 0}
summary{cursor:pointer;font-weight:600}summary:focus-visible,a:focus-visible,.wide:focus-visible{outline:3px solid var(--focus);outline-offset:2px}
code,pre{font-family:ui-monospace,monospace;font-size:.9rem;overflow-wrap:anywhere}pre{white-space:pre-wrap;background:var(--soft);
padding:.7rem}.skip{position:absolute;left:-99rem}.skip:focus{left:1rem;top:1rem;background:var(--bg);padding:.5rem}
footer{margin-top:3rem;border-top:1px solid var(--line);padding-top:1rem;color:var(--muted)}
@media print{body{max-width:none;padding:0}details{break-inside:avoid}details>*{display:block}}
"""


def _t(text: object) -> str:
    return escape(clean(str(text)), quote=True)


def _page(title: str, body: Sequence[str]) -> str:
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">"
        '<meta name="generator" content="RunProof">'
        f"<title>{_t(title)}</title><style>{_CSS}</style></head><body>"
        '<a class="skip" href="#main">Skip to results</a><main id="main">\n'
        + "\n".join(body)
        + f"\n</main><footer>{FOOTER}. Generated locally. This file loads nothing from the network.</footer>"
        "</body></html>\n"
    )


def _table(caption: str, head: Sequence[str], rows: Sequence[Sequence[str]], numeric: Sequence[int] = ()) -> str:
    def cls(i: int) -> str:
        return ' class="n"' if i in numeric else ""

    header = "".join(f'<th scope="col"{cls(i)}>{_t(h)}</th>' for i, h in enumerate(head))
    body = "".join(
        "<tr>"
        + "".join(f'<th scope="row">{_t(c)}</th>' if i == 0 else f"<td{cls(i)}>{_t(c)}</td>" for i, c in enumerate(row))
        + "</tr>"
        for row in rows
    )
    return (
        f'<div class="wide" tabindex="0" role="region" aria-label="{_t(caption)}">'
        f"<table><caption>{_t(caption)}</caption>"
        f"<thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></div>"
    )


def _list(items: Sequence[str]) -> str:
    return "<ul>" + "".join(f"<li>{_t(i)}</li>" for i in items) + "</ul>"


def _finding(f: Finding, path: str | None, opened: bool) -> str:
    measures = [[m.label, value(m.value, m.unit)] for m in f.measurements]
    parts = [
        f"<details{' open' if opened else ''}><summary>{_t(f.title)}: {_t(f.operation)} "
        f'<span class="muted">({f.rule_id}, {f.severity})</span></summary><p>{_t(f.summary)}</p>'
    ]
    if measures:
        parts.append(_table(f"Measurements for {f.rule_id}", ("Measurement", "Value"), measures, (1,)))
    parts.append(f"<p><strong>What this cannot show.</strong> {_t(f.limitation)}</p>")
    parts.append(f"<p><strong>Next step.</strong> {_t(f.suggested_change)}</p>")
    parts.append(f"<p><strong>How to check it.</strong> {_t(f.verification)}</p>")
    if f.examples:
        name = "TRACES.jsonl" if path is None else PurePath(path).name
        parts.append(
            f"<p>Evidence:</p><pre>runproof inspect --input {_t(quote(name))} --run-id {_t(f.examples[0].run_id)}</pre>"
        )
    return "".join(parts) + "</details>"


def _findings(report: Report) -> list[str]:
    if not report.findings:
        return ["<h2>Findings</h2><p>No findings.</p>"]
    return ["<h2>Findings</h2>", *(_finding(f, report.input_path, i == 0) for i, f in enumerate(report.findings))]


def report_html(report: Report) -> str:
    kind = "Synthetic data" if report.source_kind == "synthetic" else "Project data"
    rows = [[m.label, value(m.value, m.unit), m.basis, coverage(m) or m.note or ""] for m in report.metrics]
    operations = [
        [
            o.name,
            o.kind,
            str(o.calls),
            str(o.errors),
            value(o.median_ns, "ns"),
            value(o.p95_ns, "ns"),
            value(o.cumulative_ns, "ns"),
        ]
        for o in report.operations
    ]
    body = [
        "<h1>RunProof analysis</h1>",
        f'<p class="muted">{kind}, {report.run_count} runs, dataset {report.fingerprint[:12]}</p>',
        *_findings(report),
        "<h2>Measurements</h2>",
        _table("Totals for this dataset", ("Metric", "Value", "Basis", "Coverage"), rows, (1,)),
        "<h2>Operations</h2>",
        _table(
            "Cumulative times can overlap and do not add up to run time",
            ("Operation", "Kind", "Calls", "Errors", "Median", "p95", "Cumulative"),
            operations,
            (2, 3, 4, 5, 6),
        ),
    ]
    if report.data_issues:
        body += [
            "<h2>Skipped lines</h2>",
            _list([f"{i.count} x {i.code}: {i.detail} ({i.location})" for i in report.data_issues]),
        ]
    body += ["<h2>Limits</h2>", _list(report.limitations)]
    return _page("RunProof analysis", body)


def comparison_html(c: Comparison, baseline_report: Report | None = None) -> str:
    verdict = VERDICTS[c.decision][0]
    names = f"{c.baseline.variant or '?'} to {c.candidate.variant or '?'}"
    kind = "Synthetic data" if c.source_kind == "synthetic" else "Project data"
    body = [
        f"<h1>RunProof comparison: {_t(names)}</h1>",
        f'<p class="muted">{kind}, {c.matched_pairs} matched pairs, {len(c.excluded)} excluded</p>',
        f'<section class="verdict {c.decision}" aria-label="Decision">',
        f"<strong>{verdict}</strong><p>{_t(headline(c))}</p>",
        (f"<p>Change: {_t(c.intervention)}.</p>" if c.intervention else "") + "</section>",
    ]
    if c.metrics:
        rows = [
            [m.label, value(m.baseline, m.unit), value(m.candidate, m.unit), change(m), m.basis, m.reason or ""]
            for m in c.metrics
        ]
        body += [
            "<h2>Before and after</h2>",
            _table(
                "Matched pairs only", ("Metric", "Baseline", "Candidate", "Change", "Basis", "Note"), rows, (1, 2, 3)
            ),
        ]
    if c.quality:
        for title, items in (
            ("Newly failing cases", c.quality.regressions),
            ("Newly passing cases", c.quality.improvements),
        ):
            body.append(f"<h2>{title}</h2>")
            if items:
                body.append(
                    _table(
                        title,
                        ("Case", "Repetition", "Reference", "Candidate run"),
                        [[i.key.case_id, i.key.repetition_id or "", i.ref, i.candidate_run] for i in items],
                    )
                )
            else:
                body.append("<p>None.</p>")
    if c.gates:
        rows = [[g.name, VERDICTS[g.status][0], g.reason] for g in c.gates]
        body += ["<h2>Gates</h2>", _table("Every requested gate", ("Gate", "Result", "Reason"), rows)]
    if baseline_report is not None:
        body += [
            f.replace("<h2>Findings</h2>", "<h2>Findings in the baseline</h2>") for f in _findings(baseline_report)
        ]
    if c.excluded:
        rows = [[e.key.case_id if e.key else "?", e.side, e.reason] for e in c.excluded[:200]]
        body += ["<h2>Excluded cases</h2>", _table("Not part of any total", ("Case", "Side", "Reason"), rows)]
    notes = [*c.problems, *(f"Confounder: {x}" for x in c.confounders), *c.limitations, c.interval_note]
    notes += [
        f"95% interval for {i.metric}: {i.low:.6g} to {i.high:.6g} {i.unit} (seed {i.seed}, {i.resamples} resamples)."
        for i in c.intervals
    ]
    if c.price_basis:
        p = c.price_basis
        notes.append(f"Price table {p.table_id} in {p.currency}, effective {p.effective_date}, sha256 {p.fingerprint}.")
    body += ["<h2>Limits</h2>", _list(notes)]
    return _page(f"RunProof comparison: {names}", body)
