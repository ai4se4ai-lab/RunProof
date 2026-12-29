# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/). Before 1.0, minor releases may change the Python API.

## 0.1.0 (unreleased)

First version.

- Recording with `@monitor`, `RunProof`, `current_run` and async, thread and process support
- Local JSONL traces with a published schema and no recorded content
- Seven diagnostic rules with evidence, limits and next steps
- Exact costs from recorded charges or a local price table
- Paired comparison with quality and cost gates, documented exit codes and bootstrap intervals
- `runproof suite` and `runproof.suite`: a reviewed case register, injected faults that show what the cases miss, suggested cases, health checks and ordering. `compare --cases` refuses to pass when a case is missing
- Terminal, JSON and offline HTML reports
- Offline demo with a passing change and a failing shortcut
- OpenAI usage helper, LangGraph node decorator and OTLP/JSON importer
- Read-only MCP server with six tools, one portable skill, and setup for eight coding assistants
- Local model lab with deterministic, replay and live modes
- Static website in `website/`, with five recorded everyday changes, a gate lab, a test case walkthrough, step-by-step diagrams, assistant setup and recorded MCP replies
