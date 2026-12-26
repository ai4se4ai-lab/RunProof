# Handle a repeated read

RunProof reports D001 when one run repeats a successful call that is declared read-only and has the same operation key. That is an observation, not proof of waste.

Before you reuse a result, check that:

1. The data cannot change during the run, or a stale value is acceptable.
2. The cache key includes the tenant and everything that affects authorization.
3. The cache lives for one run only.

```python
def answer(run, tenant, order_id):
    cache = {}  # a new cache for every run

    def lookup_once():
        key = (tenant, order_id)
        if key not in cache:
            with run.tool("lookup", read_only=True, operation_key=key):
                cache[key] = lookup(tenant, order_id)
        return cache[key]
```

**Verify:** record the same cases again, then run `runproof compare baseline.jsonl candidate.jsonl --require-complete --max-new-failures 0`. Tool calls should fall and no case should newly fail.
