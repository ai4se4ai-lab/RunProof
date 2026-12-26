# Diagnostics

`runproof report` runs seven rules. Each finding says what happened, how often, what the evidence cannot show, one change to try and how to check it. There is no overall score.

| Rule | Fires when | It does not mean |
|---|---|---|
| D001 Repeated read | Two or more successful calls with the same name and `operation_key` in one run, declared `read_only`, outside retry groups | The repeat is waste. The data may have changed in between |
| D002 Retry pressure | Three or more attempts in one `retry_group` | You know the cause. Only error class names are stored |
| D003 Frequent failures | At least 10 finished calls and at least 20% errors. Cancellations are counted separately | The final answers were wrong |
| D004 Slow operation | At least 20 complete calls and a p95 above 2 s | The code is slow. Load and network count too |
| D005 Input growth | At least 10 calls of one operation and model, some above twice the median input | Content was duplicated |
| D006 Budget overrun | A run with a complete cost exceeds the budget you set with `--run-budget` | Unpriced runs are within budget. They are listed as not checked |
| D007 Missing evidence | Quality, usage, prices, case IDs or complete records are missing | Something is wrong with your application |

Findings are ordered by severity, then by the share of affected runs, so the same data always gives the same order.

## Change a limit

```bash
runproof report --project support --rule D004 --slow-p95 0.5
runproof report --project support --prices prices.json --run-budget 0.05
```

All limits are fields of `Thresholds`:

```python
from runproof import Thresholds, analyze

report = analyze(".runproof/support.jsonl", thresholds=Thresholds(failure_min_rate=0.05, slow_p95_seconds=1.0))
for finding in report.findings:
    print(finding.rule_id, finding.operation, finding.affected, "of", finding.denominator)
```

## How numbers are computed

- **p95** is the nearest-rank value: sort the durations and take position `ceil(0.95 × n)`. The report shows `n` and marks samples below 20 as small.
- **Run time** is the duration of the root run. Child spans can overlap, so their sum is labeled cumulative and never replaces run time.
- **Cost** is `units × rate / 1,000,000` for each token category, added up in exact decimals and rounded only for display. A total appears only if every call is priced in one currency.
- **Unknown is not zero.** A missing counter, price or evaluation makes the metric unknown, and the report says for how many runs.

## Add a rule

A rule is a function from a `Context` to a list of findings. The recorder, storage and reports do not change.

1. Write the function in [detectors.py](../src/runproof/analysis/detectors.py). `Context` has the runs, the price table and the thresholds.
2. Return a `Finding` with an affected count, a denominator, up to three example runs, a limitation, a suggested change and a way to verify it.
3. Add new limits to `Thresholds`, with validation.
4. Register it in `RULES` under the next free ID. IDs are never reused.
5. Test the exact boundary and at least one false positive in [test_analysis.py](../tests/unit/test_analysis.py).
6. Add a row to the table above and to the `rules` description in [contracts.py](../src/runproof/agent/contracts.py).

This rule reports runs that made no tool call at all:

```python
from runproof.analysis.detectors import Context
from runproof.domain.results import EvidenceRef, Finding


def no_tools(ctx: Context) -> list[Finding]:
    """D008: the agent answered without calling any tool."""
    hits = [r for r in ctx.runs if not any(s.tool for s in r.spans)]
    if not hits:
        return []
    return [
        Finding(
            rule_id="D008", rule_version=1, title="No tool calls", severity="low", evidence_strength="strong",
            operation="run", summary=f"{len(hits)} of {len(ctx.runs)} runs used no tool.", affected=len(hits),
            denominator=len(ctx.runs), denominator_label="runs", measurements=(),
            examples=tuple(EvidenceRef(r.run_id, ()) for r in hits[:3]),
            limitation="Some questions need no tool.",
            suggested_change="Check whether these cases should have used one.",
            verification="Rerun the same cases and compare tool calls.",
        )
    ]
```
