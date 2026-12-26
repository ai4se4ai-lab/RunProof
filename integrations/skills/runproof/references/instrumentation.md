# Start from no traces

Add one import and one decorator:

```python
from runproof import monitor

@monitor(project="support")
def answer(order_id: str) -> str:
    ...
```

Run the application once, then read the result with `runproof report --project support`. Traces go to `.runproof/support.jsonl`, readable by the owner only and ignored by git.

This records run time and whether the call raised. Tool calls, token usage, cost and correctness stay unknown. To add tool calls, record them inside the function:

```python
from runproof import current_run

with current_run().tool("lookup", read_only=True, operation_key=order_id):
    record = lookup(order_id)
```

`operation_key` marks equal operations. RunProof stores a number in its place, never the key. Declare `read_only=True` only when the call has no side effects.

**Verify:** `runproof report --project support` shows the new run, and "Tool calls" is no longer 0.
