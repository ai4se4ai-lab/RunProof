# Evaluation

`runproof compare` answers one question: on the same cases, is the candidate acceptable compared with the baseline?

## Matching

Runs are paired by project, `case_id` and `repetition_id`, across two different variants. The comparison reports insufficient evidence, with a reason, when

- a case is missing on one side
- a case ID is absent or appears twice in one variant
- both sides carry the same variant label
- the manifests name different dataset or oracle versions.

Failed runs stay in the comparison. Nothing is dropped silently.

## Gates

| Option | Passes when |
|---|---|
| `--require-complete` | Every case is matched, complete and evaluated on both sides |
| `--max-new-failures N` | At most N cases passed before and fail now |
| `--min-cost-reduction F` | Cost per case fell by at least the fraction F. `0.10` means 10% |

Without a gate, the command describes the difference and exits with 0. If a gate cannot be evaluated, the exit code is 3. When several apply, the order is 2, 3, 1, 0: missing evidence outranks a failed gate, and the output still shows both.

A cost gate needs complete costs with the same basis on both sides. Use `--reprice --prices prices.json` to price both sides with one table.

## Deltas

- Change is candidate minus baseline.
- Relative reduction is `(baseline − candidate) / baseline`. It is unavailable when the baseline is zero.
- Repetitions are averaged within a case first, so a case with many repetitions does not count more.

With 30 or more complete cases, the report adds a paired bootstrap interval for quality and cost: 2,000 resamples of cases, percentile method, seed 20250101 (change it with `--seed`). It assumes that your cases are independent and represent real use. With fewer cases the result is descriptive only. Neither shows causality.

## Make sure the cases are good enough

A comparison only sees what its cases test. A case register, `runproof-cases.json`, lists the cases that must run:

```bash
runproof suite init --runs baseline.jsonl --apply
runproof suite check --runs baseline.jsonl
runproof compare baseline.jsonl candidate.jsonl --cases runproof-cases.json --require-complete --max-new-failures 0
```

If an active case has no evaluated run on one side, the result is insufficient evidence. With `--base-cases`, so is a case that was deleted instead of retired. A new failure is still shown.

`runproof.suite` can also measure what your cases miss and suggest new ones. The [design](test-suite-design.md) has a worked example, the research behind it, and its limits.

## Describe how the data was made

A `manifest.json` next to the traces makes unrelated changes visible:

```bash
runproof manifest > manifest.json
```

It names the dataset and oracle versions, the model, seed and configuration of each variant, the change you intended, and optionally a price table (`"price_table": {"path": "prices.json"}`). A setting that differs without being listed in `changed_settings` appears as a confounder. If you record `sha256` values, a trace file that changed later is refused.

## In CI

Create a policy once, review it, and commit it:

```bash
runproof policy init --dry-run
runproof policy init --apply --min-cost-reduction 0.05
```

Then run your own offline cases and compare:

```bash
runproof compare baseline.jsonl candidate.jsonl --policy runproof-policy.json
```

[downstream-workflow.yml](../examples/ci/downstream-workflow.yml) is a complete GitHub Actions example. The CLI, the library and the MCP server read the same policy, and each result records its fingerprint.

**Refresh the baseline on purpose.** After a reviewed improvement, record the baseline again and commit it in its own change. Never promote a candidate automatically, and never promote one that failed.

Baselines in a repository must come from synthetic or sanitized cases.

## In Python

```python
from runproof import GatePolicy, compare

result = compare("baseline.jsonl", "candidate.jsonl", policy=GatePolicy(require_complete=True, max_new_failures=0))
print(result.decision, result.exit_code)
print(result.metric("cost").delta)
if result.quality:
    print([change.key.case_id for change in result.quality.regressions])
```

`compare` and `analyze` never print, exit or open a browser. Invalid input raises `DataError`, and invalid options raise `ConfigurationError`.

## Working with a team

These work today, locally and without an account:

| Need | How |
|---|---|
| Compare with the last release | Keep its reviewed trace file and manifest, and pass it as the baseline |
| Share a result | `--format html --out report.html`, then send the file |
| Follow quality over time | Keep the JSON result of each CI run |
| Apply the same rules everywhere | Commit `runproof-policy.json` |

SRVMIND may offer hosted team features later. None exists now, and no local feature will depend on one.
