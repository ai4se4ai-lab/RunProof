# Troubleshooting

Start with `runproof check`. It uses no network and prints no environment values.

| Problem | Cause and fix |
|---|---|
| `runproof: command not found` | The virtual environment is not active. Activate it, or use `python -m runproof` |
| The help text describes another tool | The unrelated PyPI package `runproof` is installed. Uninstall it and install from this repository. The command `srvmind-runproof` always belongs to this project |
| `input file not found` for `--project` | The report looks in `.runproof` below the current directory. Change to the directory where the application ran, or set `RUNPROOF_DIR` for both |
| No trace file appears | Check that `RUNPROOF_DISABLED` is not set, that the function was called, and that the client was closed. Run with `strict=True` to see recording errors |
| `RunProofWarning: could not store a completed run` | The directory is not writable or a path is a symbolic link. Your application was not affected |
| "place the monitor decorator below @classmethod" | Swap the order: `@classmethod` first, `@monitor(...)` below it |
| "monitor does not support generator functions" | Wrap the code that consumes the stream. See [integrations](integrations.md#generators-and-streams) |
| Cost is unknown | Pass `--prices`, and check that `model` and `provider` match the table exactly |
| Quality is unknown | Call `run.evaluate(passed=...)` with an independent check |
| `compare` exits with 3 | Read the reason in the output. Usual causes are a missing case, a missing evaluation or unknown cost |
| `compare` exits with 2 and names a line | That line is not a valid record. A gated comparison refuses damaged input. `report` skips the line and says so |
| Nothing is recorded in a worker thread | New threads start without the run context. See [asyncio and threads](integrations.md#asyncio-and-threads) |
| Report files are not overwritten | Add `--force`. It replaces only files that RunProof wrote |

## Coding assistants

| Problem | Fix |
|---|---|
| The server does not start | `runproof agent check --host HOST` names the component that fails |
| "the MCP server needs Python 3.11" | Install RunProof with the `mcp` extra in a Python 3.11+ environment and run setup from there |
| The environment moved or was rebuilt | Run `runproof agent setup --host HOST --apply` again. It updates its own entry |
| The assistant finds no traces | The server reads `.runproof` of the registered project only. `runproof agent check` shows which project that is |
| Setup says "a different 'runproof' server" | Another tool uses that name. Rename or remove its entry first |
| The assistant never uses RunProof | Restart the host, approve the server, then ask explicitly: "Use RunProof to compare my agent versions". Some hosts hide skill descriptions from the model |

Report a bug with the smallest synthetic example you can build. Never attach real traces.
