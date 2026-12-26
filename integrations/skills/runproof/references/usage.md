# Record token usage and cost

Copy the provider's own counters. Do not estimate them from text length.

```python
from runproof import current_run

with current_run().model("your-model", provider="your-provider") as call:
    response = client.generate(...)
    call.usage(
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
        source="provider",
    )
```

`input_tokens` is the total and includes cached tokens. For the OpenAI SDK, use `from runproof.adapters.openai import record_usage` and call `record_usage(call, response)`.

Cost needs a dated local price table, passed as `--prices prices.json`:

```json
{"schema_version": "1.0", "table_id": "my-prices", "currency": "USD", "effective_date": "2026-01-01",
 "unit": "per_million_tokens",
 "rates": [{"provider": "your-provider", "model": "your-model", "input": "0", "output": "0"}]}
```

Replace the rates with the ones on your contract. RunProof ships no live prices.

Assistant sessions cannot take a price path. Put the table next to the traces and list it in `.runproof/manifest.json`, which `runproof manifest` helps you write:

```json
"price_table": {"path": "prices.json"}
```

**Verify:** `runproof report --input TRACE.jsonl --prices prices.json` shows a cost with the basis "estimated".
