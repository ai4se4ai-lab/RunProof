# Interpret unknown values

Unknown is not zero, and it is not a pass.

| Unknown | Meaning | Smallest fix |
|---|---|---|
| Quality | No verdict was recorded | `run.evaluate(passed=...)` |
| Tokens | The provider's counters were not copied | `call.usage(...)` |
| Cost | No charge and no matching price | `--prices prices.json` |
| Comparison | Cases are unmatched, repeated or unlabeled | Same `case_id`, distinct `variant` |

`insufficient_evidence` (exit code 3) means that a requested gate could not be evaluated. Say what is missing. Do not guess the result, and do not fill the gap with demo data.
