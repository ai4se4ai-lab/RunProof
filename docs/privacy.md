# Privacy

RunProof stores measurements about your agent, not its content. Everything stays on your machine: the package has no network code, no telemetry, no account and no update check.

## What is never stored

RunProof does not read function arguments, return values, prompts, model messages, tool payloads, credentials, environment variables, exception messages or tracebacks. There is no option to turn this on.

**Labels are the exception.** Whatever you pass as a project, name, case, variant, repetition, evaluator, model or provider label is stored as you wrote it. Use opaque labels such as `case-001`. Never use a customer name, an email address or a question as a label.

## Every stored field

| Field | Where | Content |
|---|---|---|
| `schema_version`, `record_type`, `sdk_version` | run | Format and package versions |
| `run_id`, `span_id`, `parent_id` | run, span | Random identifiers and hierarchy |
| `project`, `name` | run, span | Your labels, or the function's qualified name |
| `case_id`, `repetition_id`, `variant` | run | Your optional labels |
| `started_at` | run | UTC start time |
| `duration_ns`, `start_offset_ns` | run, span | Monotonic timings in nanoseconds |
| `status` | run, span | `ok`, `error`, `cancelled` or `incomplete` |
| `error_class` | run, span | A class name such as `TimeoutError`, never the message |
| `quality` | run | `passed` (true or false) and an optional `evaluator` label |
| `truncated`, `dropped_spans`, `incomplete_spans` | run | Completeness counters |
| `synthetic` | run | Whether the run came from bundled demo data |
| `spans` | run | The list of child operations |
| `kind` | span | `function`, `tool` or `model` |
| `tool` | span | `read_only`, `operation`, `retry_group` and `attempt` |
| `model` | span | `model`, `provider`, `input_tokens`, `output_tokens`, `cached_input_tokens`, `cache_write_tokens`, `usage_source`, `charge` and `charge_currency` |

`operation` and `retry_group` are small numbers. When you pass `operation_key="customer-42"`, RunProof keeps the key in memory until the run ends and stores only "the first distinct key in this run", which is `1`.

## The case register is different

`runproof-cases.json` **does hold content**: the inputs and expected answers of your test cases. You write it, and it belongs in your repository, so use only synthetic or sanitized data. RunProof never copies its content into traces, comparisons or messages. Reviewer labels are stored as you wrote them, so do not use an email address. A strength report has names, counts and short hashes. [Details](test-suite-design.md#5-how-strong-is-the-suite).

## Where data goes

- Traces go to `.runproof/<project>.jsonl`, relative to the working directory when the first run completes. `RUNPROOF_DIR` or `path=` changes that.
- On Linux and macOS the directory is created with mode 0700 and files with 0600. On Windows the directory's inherited permissions apply.
- The directory contains its own `.gitignore`, so git skips it.
- RunProof refuses to write through a symbolic link.

## Retention and deletion

RunProof never deletes traces. To remove them, stop your application and delete the files:

```bash
rm .runproof/support.jsonl      # one project
rm -r .runproof                 # everything, including assistant receipts
```

If you registered an assistant, run `runproof agent remove --host HOST --apply` first. It needs the receipt in that directory.

Set `RUNPROOF_DISABLED=1` to stop recording. It always wins over options in code and causes no file writes.

## Sharing results

HTML and JSON reports hold your labels, counts and timings. They leave out local paths. Read a report before you share it, and never attach raw traces to a public issue.

## Coding assistants

The local MCP server makes no network requests, but **your assistant may send tool results to its model provider**. For that reason results contain only counts, timings, code-level operation names and opaque references. Case names, file names, model names, project names and unusual variant names are replaced. Start the server with `--expose-labels` only if you accept that project and variant names reach the assistant.

The server reads the project's `.runproof` directory and any directory that you add with `--evidence-dir`. Tool arguments cannot widen that list.

If your policy forbids sending results to a hosted assistant, do not register the server. The CLI offers the same analysis: `runproof report`, `runproof compare` and `runproof agent demo`.

## Limits of this design

- Operation names come from your code. A function named after a customer reveals that name.
- Timings and token counts can reveal something about the work. Treat traces as internal data.
- Other processes running as your user can read your traces.
