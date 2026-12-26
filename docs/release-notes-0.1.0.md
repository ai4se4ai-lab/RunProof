# RunProof 0.1.0

**Draft. Not published.**

RunProof by SRVMIND records runs of a Python AI agent, points out repeated reads, retries, slow steps and input growth, and compares two versions on your own test cases. A version that is cheaper but breaks a case that worked fails.

## Highlights

- One decorator to start, an explicit client for tools, tokens and quality
- Seven diagnostic rules, each with evidence, limits and a next step
- A comparison with documented exit codes for CI
- Terminal, JSON and offline HTML reports
- A demo that needs no key or network
- A skill and a local read-only MCP server for eight coding assistants

## Requirements

Python 3.10 to 3.14 without dependencies. The assistant tools need Python 3.11 and the `mcp` extra.

## Known limits

- The PyPI name `runproof` belongs to an unrelated project. Install this version from the release files only.
- Not every assistant was tested with a real model. See [compatibility](hosts/compatibility.md).
- Tested on Linux aarch64. Windows and macOS are covered only by the CI configuration, which has not run yet.
- Generators, automatic tracing of libraries, live OpenTelemetry collection and hosted storage are not included.

## Verify

Compare the files with `SHA256SUMS` before you install them. Full results: [validation report](../VALIDATION_REPORT.md).
