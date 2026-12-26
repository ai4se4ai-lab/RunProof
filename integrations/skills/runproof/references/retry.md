# Record and limit retries

Mark the attempts of one logical call with the same `retry_group`. Attempts are numbered automatically.

```python
import time

for attempt in range(3):
    try:
        with run.tool("search", read_only=True, retry_group="search-1"):
            result = search(query)
        break
    except TimeoutError:
        if attempt == 2:
            raise
        time.sleep(2**attempt)
```

RunProof reports D002 at three or more attempts, with how many groups recovered. Look for the transient cause before you raise the limit. Do not retry writes automatically unless they are idempotent.

**Verify:** `runproof report --input TRACE.jsonl --rule D002` shows the attempts and the recovery count.
