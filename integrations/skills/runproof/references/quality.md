# Supply a quality check

A run that finishes without an error can still be wrong. Record an independent verdict for each case:

```python
from runproof import RunProof

with RunProof(project="support", path="baseline.jsonl") as client:
    for case in cases:
        with client.run(case_id=case.id, variant="baseline") as run:
            result = answer(case.order_id)
            run.evaluate(passed=result == case.expected)
```

- Write expected answers by hand or take them from a trusted record, never from the model under test.
- Use the same case IDs on both sides, and a different `variant` and file for each version.
- For repeated runs, add `repetition_id="1"`, `"2"` and so on.
- Use opaque case IDs. They are stored as given.

**Verify:** `runproof compare baseline.jsonl candidate.jsonl --require-complete --max-new-failures 0` exits with 0 or 1, not 3.
