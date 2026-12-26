# Integrations

RunProof records what your code tells it. No integration patches a library, and none makes a request for you.

## Plain Python

[before.py](../examples/plain_python/before.py) and [after.py](../examples/plain_python/after.py) are the same application without and with RunProof. See the difference:

```bash
diff examples/plain_python/before.py examples/plain_python/after.py
```

Use `current_run()` inside helpers. It returns the active run, or a handle that does nothing when there is none, so helpers keep working outside a run.

## asyncio and threads

Runs follow Python's context variables. Each asyncio task that opens a run gets its own, and tasks started inside a run attach to it. See [asyncio_agent.py](../examples/asyncio_agent.py).

New threads start with an empty context. Copy it when a worker thread should attach to the current run:

```python
import contextvars, threading

context = contextvars.copy_context()
threading.Thread(target=context.run, args=(work,)).start()
```

## Several processes

Give every process its own file, then analyze the directory:

```python
from runproof import RunProof

client = RunProof(project="support", directory="traces", process_shards=True)
```

```bash
runproof report --input traces/
```

Duplicate run IDs across files are reported and counted once.

## Generators and streams

`@monitor` refuses generator functions, because returning an iterator is not finishing the work. Wrap the code that consumes the stream:

```python
with client.run(case_id="case-001") as run:
    with run.model("your-model") as call:
        for chunk in stream:
            ...
        call.usage(input_tokens=..., output_tokens=...)
```

## Prices

Costs need a dated local table. RunProof ships no live prices.

```json
{
  "schema_version": "1.0",
  "table_id": "my-contract-2026",
  "currency": "USD",
  "effective_date": "2026-01-01",
  "unit": "per_million_tokens",
  "rates": [
    { "provider": "your-provider", "model": "your-model", "input": "2.00", "cached_input": "0.50", "output": "8.00" }
  ]
}
```

Pass it with `--prices prices.json`. Write rates as strings, so that no precision is lost. `input_tokens` is the total: cached and cache-write tokens are subtracted from it and priced at their own rates. If a call uses a category without a rate, its cost is unknown.

If your provider reports a charge, record it with `call.charge("0.0012", "USD")`. A recorded charge wins over the table.

## OpenAI Python SDK

```bash
python -m pip install ".[openai]"
```

```python
from runproof.adapters.openai import record_usage

with run.model("your-model", provider="openai") as call:
    response = openai_client.responses.create(model="your-model", input=question)
    record_usage(call, response)
```

`record_usage` copies token counters from a non-streaming Responses or Chat Completions result and returns the fields the provider left out. It never reads the content. Streams are refused: use the usage object of the final event.

Tested with `openai` 3.76.1 types and synthetic responses. No live API call was made. See [openai_usage.py](../examples/openai_usage.py).

## LangGraph

```bash
python -m pip install ".[langgraph]"
python examples/langgraph_agent.py
```

Decorate nodes with `traced_node("name")` and open one run around `graph.invoke(...)`. Node spans attach to that run, and tool and model spans attach to their node. [langgraph_agent.py](../examples/langgraph_agent.py) has two nodes, one tool and a local fake model. Tested with `langgraph` 1.3.6, which needs Python 3.11 here.

## OpenTelemetry

```bash
runproof import-otlp --input examples/otlp/trace.json --out imported.jsonl --project support
runproof report --input imported.jsonl
```

The importer reads OTLP/JSON exports, either one document or one per line. It accepts this subset and nothing else:

| OTLP | RunProof |
|---|---|
| `traceId`, `spanId`, `parentSpanId` | Run and span identifiers, hierarchy |
| `startTimeUnixNano`, `endTimeUnixNano` | Start time, offsets and durations |
| `status.code` 2 | `error` (no message is read) |
| Root span | One run |
| `gen_ai.operation.name`, `gen_ai.tool.name` | Tool or model span, tool name |
| `gen_ai.response.model`, then `gen_ai.request.model` | Model |
| `gen_ai.provider.name`, then `gen_ai.system` | Provider |
| `gen_ai.usage.input_tokens`, `output_tokens` (older: `prompt_tokens`, `completion_tokens`) | Token counters |
| `gen_ai.usage.cache_read.input_tokens`, `cache_creation.input_tokens` | Cache counters |

Every other attribute, event and link is ignored and counted. Traces with several roots or a missing parent are skipped, and the command reports how many. Imported runs have no case ID and no quality result, so they support `report` but not a strict `compare`. OTLP tool spans carry no equality marker, so D001 cannot apply.

## Coding assistants

See the [host guides](hosts/README.md).
