# Architecture

RunProof is one Python package. The core uses only the standard library. Optional parts are imported when you use them.

```mermaid
flowchart LR
  app[Your agent] -->|monitor, run, tool, model| capture
  otlp[OTLP file] -->|import-otlp| storage
  capture -->|one record per run| storage[(.runproof/*.jsonl)]
  storage --> analysis[analysis: totals, prices, rules]
  storage --> evaluation[evaluation: pairs, gates]
  analysis --> evaluation
  analysis --> reporting[terminal, JSON, HTML]
  evaluation --> reporting
  reporting --> cli[CLI and library]
  analysis --> agent[agent session]
  evaluation --> agent
  agent -->|MCP over stdio| host[Coding assistant]
```

| Package | Responsibility | May import |
|---|---|---|
| `domain` | Immutable records and results, validation, JSON form | Standard library |
| `capture` | Timing, context, lifecycle, privacy at the source | `domain` |
| `storage` | Sinks, atomic files, strict reader | `domain` |
| `analysis` | Totals, prices, rules | `domain` |
| `evaluation` | Pairing, deltas, intervals, gates, manifests | `domain`, `analysis` |
| `suite` | Case register, injected faults, suggestions, health, order | `domain`, `storage` |
| `reporting` | Terminal, JSON and HTML from one result object | `domain`, `analysis` |
| `adapters` | OpenAI, LangGraph, OTLP | `domain`, `capture`, `api` |
| `agent` | Bounded tool results, opaque handles, redaction | The services above |
| `mcp_server` | Protocol only | `agent` |
| `hosts` | Host profiles, format-preserving editor, installer | `agent`, `storage` |

[test_architecture.py](../tests/unit/test_architecture.py) enforces the imports, the standard-library rule and the absence of network modules.

## One trace from start to finish

This is what happens in the [quickstart](quickstart.md) example.

1. `client.run(case_id="case-001", variant="baseline")` creates a random run ID, notes the UTC start and reads a monotonic clock. Nothing is written.
2. Each `run.tool("lookup", read_only=True, operation_key="read-1")` opens a span. The recorder maps the key to the number 1, the first distinct key in this run. The second call gets the same number.
3. `run.model(...)` opens a model span, and `call.usage(...)` adds token counts to it.
4. `run.evaluate(passed=True)` stores the quality result, separately from the execution status.
5. When the block ends, the recorder freezes a `RunRecord` and the sink appends one JSON line. [trace.json](examples/trace.json) shows a complete record.
6. `runproof report` reads and validates every line. D001 groups successful reads by name and number, finds two in one group, and reports one extra call.
7. `runproof compare` pairs this run with the candidate's `case-001`, computes deltas for complete pairs, and evaluates the gates.

The runtime view is partial. RunProof sees operations that ran and were recorded. It does not know other paths your agent could take, and it does not claim that one step used the output of another.

## Failure behavior

- A recording problem never changes your application's result. You get a warning, at most once per minute for each kind, without any recorded data.
- `RunProof(strict=True)` raises `InstrumentationError` instead. It is meant for tests and never hides an exception from your code.
- A span that is still open when its run ends is marked `incomplete`, and strict comparisons refuse that run.
- Runs keep at most 1,000 spans and 1 MiB. Longer runs are marked `truncated`.
- `close()` can be called repeatedly. `flush()` asks the system to write buffered data.

## Configuration order

`RUNPROOF_DISABLED=1` always wins and turns recording off. After that come explicit options, then `RUNPROOF_DIR`, then the default `.runproof` directory. The CLI resolves `--project` the same way.

## Trace format and compatibility

The format is described by [trace-v1.schema.json](../src/runproof/schemas/trace-v1.schema.json). Every line has a `schema_version`.

- A release reads the versions it names and refuses others with a clear error. It never guesses.
- Within version 1.x, fields may be added only together with a new minor version.
- A breaking change gets a new major version and a converter in the same release.
- Report and tool result schemas have their own versions. Before 1.0 of the package, a minor release may change the Python API. The [changelog](../CHANGELOG.md) lists every such change.

## Limits

| Limit | Value |
|---|---|
| Runs per dataset | 100,000 |
| Trace file | 512 MiB |
| Files per directory | 1,000 |
| One line | 4 MiB |

Datasets are loaded into memory. Split larger ones by project or date.

## Overhead

Median time added per call, measured with [overhead.py](../benchmarks/overhead.py) on an NVIDIA GB10 (Cortex-X925 and A725), Linux, Python 3.12.3, 20,000 rounds after a warm-up:

| Workload | Disabled | In memory | JSONL file | p95, JSONL |
|---|---|---|---|---|
| Trivial function | 0.3 µs | 6.2 µs | 11 µs | 13 µs |
| Run with five spans | 4.7 µs | 38 µs | 50 µs | 54 µs |

The target was under 1 ms for five spans. A trace line takes 1,642 bytes for that run. Your numbers will differ, so run the script on your machine. Full results: [results-linux-aarch64.json](../benchmarks/results-linux-aarch64.json).

## Decisions

- **One JSON line per completed run.** A crash can lose the active run but cannot damage earlier ones.
- **No locking between processes.** Shards are simpler and work on every file system.
- **No invented prices.** Cost is a recorded charge, an estimate from your table, or unknown.
- **The assistant interface returns handles, not paths.** An assistant can only name data that the server already offered.

## Not in this release: sending data anywhere

RunProof has no upload, account or remote server. If a hosted service is ever added, it must keep this boundary:

- Export is a separate command that the developer runs. It shows the exact content first.
- The export holds only totals in a versioned format. It never holds traces, labels, source code or content.
- Every local feature keeps working without it.
- A remote server needs its own threat model, tenant isolation, sign-in, retention and deletion rules.
