# MCP server

`runproof mcp serve --stdio` is a local server with six read-only tools. It has no HTTP listener, no network access and no write operation. `runproof agent setup` registers it for you.

| Tool | Input | Result |
|---|---|---|
| `runproof_demo` | `scenario`: `improvement` (default) or `regression` | The bundled synthetic comparison, computed in memory |
| `runproof_discover` | `path`: optional subdirectory of the approved folder | Datasets as opaque `ds_` handles, and clear baseline and candidate pairs |
| `runproof_analyze` | `dataset`, optional `rules` | Up to three ranked findings with evidence references |
| `runproof_compare` | `baseline`, `candidate`, and either `policy_id: "project"` or `max_new_failures` and `min_cost_reduction` | Decision, gates, deltas and references to newly failing cases |
| `runproof_evidence` | `result`, `reference` such as `F1` or `case-1a2b3c4d` | Operation names, timings and counters behind one finding or case |
| `runproof_recipe` | `topic`: `instrumentation`, `usage`, `quality`, `unknowns`, `retry`, `repeated_read`, `ci` | A static example. Nothing is changed |

Without thresholds, `runproof_compare` requires complete evidence and no newly failing case.

## Result

Every result has `schema_version`, `status`, `source_kind`, `decision`, `summary`, `metrics`, `coverage`, `limitations`, `evidence_refs` and `next_action`. A short text version is included for hosts that ignore structured results.

| `decision` | CLI exit code |
|---|---|
| `pass` | 0 |
| `descriptive_only` | 0 |
| `fail` | 1 |
| `insufficient_evidence` | 3 |

- `source_kind` is `synthetic`, `project` or `none`. Demo numbers never carry `project`.
- Each metric states its unit and whether it is `observed`, `estimated`, `mixed` or `unknown`.
- A failed gate is a successful call with the decision `fail`. Only bad input and server problems are tool errors.
- Summaries stay below 2 KB and results below 16 KB. Examples are cut first, and `truncated` says so. The decision and limits always stay.

## Errors

| Code | Recovery |
|---|---|
| `invalid_arguments`, `unknown_tool` | Correct the call once |
| `unknown_handle`, `stale_handle` | The reply contains current handles. Use one of them |
| `no_project` | The server has no project. Register it for the project, or use the CLI |
| `not_allowed` | The path is outside the approved directories |
| `missing_policy`, `invalid_data`, `unknown_reference` | The reply says what to fix |
| `internal_error` | Use the CLI. The reply contains only an error class name |

## Access

The server reads `<project>/.runproof` and each directory you add with `--evidence-dir`. The list is fixed at startup. Symbolic links and paths that leave it are refused, also when a file is replaced later. Handles belong to one session and one version of a file.

Names that could reveal something are replaced: project names, file names, case IDs, model names and unusual variant names. `--expose-labels` shows project and variant names. [Privacy](privacy.md#coding-assistants) explains what your assistant may send to its provider.

## Compatibility

Built on the official Python SDK, `mcp` 2.4.1. It negotiates protocol 2026-07-28 and also serves clients that use the older handshake.
