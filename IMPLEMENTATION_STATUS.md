# Implementation status

Version 0.1.0, unreleased. Status on 2026-12-25. Evidence is in [VALIDATION_REPORT.md](VALIDATION_REPORT.md), and the test for each requirement is in [docs/acceptance.md](docs/acceptance.md).

**Done** means implemented and tested here. **Partly verified** means built, with a check that is still open.

| # | Milestone | Status | Open |
|---|---|---|---|
| 1 | Package, public API, records, privacy, local storage | Done | |
| 2 | Demo, prices, seven rules, terminal report | Done | |
| 3 | Fix, independent check, matching, gates | Done | |
| 4 | JSON, HTML, `inspect`, `check`, library API | Done | |
| 5 | OpenAI, LangGraph, OpenTelemetry, concurrency | Done | |
| 6 | Documentation, benchmark, CI files, artifacts | Partly verified | The CI workflows have not run on GitHub. Windows and macOS are untested |
| 7 | MCP server, skill, policy, playground | Done | |
| 8 | Setup and bundles for eight assistants | Partly verified | See the [host table](docs/hosts/compatibility.md) |
| 9 | Local LLM lab | Done | The 27B profile is qualified. The 7B profile is **unqualified** |
| 10 | Final artifacts, clean installation, removal | Done | Rebuild from the commit you release |
| 11 | Release | Not done | Needs decisions by the owner, see [releasing](docs/releasing.md) |

## Left out on purpose

Automatic tracing of libraries, generator decorators, live OpenTelemetry collection, hosted storage, accounts, telemetry and automatic code changes. The specification excludes them or they are not needed for the first release.

## Different from the specification

| Specification | Here | Reason |
|---|---|---|
| Distribution name `runproof` | Kept locally, not usable on PyPI | An unrelated project owns the name. The extra command `srvmind-runproof` avoids a clash |
| MCP server on Python 3.10 | Needs 3.11 | The maintained MCP SDK requires it. The base package supports 3.10 |
| Model `qwen-coder2.5:7b` | `qwen2.5-coder:7b` | The requested tag does not exist locally. The lab records the mapping |
| Two model tool modes | Three | The 7B model writes tool calls as text that Ollama does not parse. This is reported separately and not as native support |
