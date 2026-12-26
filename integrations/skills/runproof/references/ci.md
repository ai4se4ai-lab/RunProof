# Add a CI gate

1. Create a shared policy and review it: `runproof policy init --dry-run`, then `--apply`. Commit `runproof-policy.json`.
2. Keep a reviewed `baseline.jsonl` made from synthetic or sanitized cases.
3. In CI, run your own offline cases to produce `candidate.jsonl`, then compare:

```bash
runproof compare baseline.jsonl candidate.jsonl --policy runproof-policy.json
```

The step fails on exit code 1 (a gate failed), 2 (invalid input) and 3 (not enough evidence).

Update the baseline only after someone reviews the new result. Never replace it automatically, and never with a failing candidate. Do not upload raw traces as CI artifacts.

**Verify:** run the command locally with a deliberately broken candidate and confirm that it exits with 1.
