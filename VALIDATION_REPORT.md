# Validation report

RunProof 0.1.0, unreleased. Checked on 2026-12-25 and 2026-12-26. Nothing here is a customer result.

**Environment:** NVIDIA GB10 (Cortex-X925 and A725, 20 cores), Linux 6.17 aarch64, Python 3.12.3 unless stated, Ollama 0.40.21.

## Summary

| Question | Answer | Label |
|---|---|---|
| Are the calculations correct? | Yes, in every check against an independent reference | Measured |
| Does it catch a cheaper but wrong version? | Yes, in the demo, the playground, and with two real local models | Measured on synthetic cases |
| Can an assistant use it? | Yes for Claude Code, Codex CLI and OpenCode with a 27B local model. No for a 7B model | Measured |
| Does it save money in real projects? | **Not known.** No customer project was tested | Unverified |
| Does it work on Windows and macOS? | **Not known.** CI is configured but has not run | Unverified |

## Tests

| Check | Command | Result |
|---|---|---|
| Tests, Python 3.12 | `python -m pytest -n auto --cov` | 464 passed, 3 skipped. Coverage with branches 96% (minimum 90%) |
| Tests, Python 3.11, 3.13, 3.14 | `python -m pytest` | 464 passed, 3 skipped, on each |
| Tests, Python 3.10 without the MCP extra | `python -m pytest` | 352 passed, 6 skipped |
| Adapters and documentation, with openai and langgraph | `python -m pytest tests/integration/test_adapters.py tests/integration/test_docs.py` | 108 passed, 0 skipped |
| Types, lint, format | `mypy`, `ruff check .`, `ruff format --check .` | No findings |
| Generated bundles | `python -m devtools.build_bundles --check` | Up to date |
| Lab without a model | `python -m devtools.llm_lab test --mode deterministic` | 91 of 91 checks |
| Lab recordings | `python -m devtools.llm_lab test --mode replay` | 96 of 96 give the recorded grade |
| Known vulnerabilities in dependencies | `pip-audit` | None found |
| Wheel and source archive: metadata, installation, demo, gates, removal | `python -m devtools.release` | Passed |

Tests that need a missing optional package are skipped. The adapter tests were run in a separate environment with openai 3.76.1 and langgraph 1.3.6.

Semgrep was not run, because its login was refused.

## Demo and negative control

Synthetic data and prices. `runproof demo`:

| | Baseline | Fixed version | Shortcut |
|---|---|---|---|
| Correct answers | 20 of 20 | 20 of 20 | **18 of 20** |
| Lookups | 40 | 20 | 15 |
| Input tokens | 4,000 | 2,400 | 2,400 |
| Estimated cost | USD 0.01440 | USD 0.01120 | USD 0.01120 |
| Decision | | **pass**, exit 0 | **fail**, exit 1 |

The shortcut costs 22.22% less, like the good fix. It fails because `case-011` and `case-012` were right before and are wrong now.

The [playground](examples/agent-playground/README.md) repeats this with other code: the good version costs 20.69% less and passes 12 of 12, and the shortcut fails `quote-06` and `quote-09`.

## First use

In a copy of the repository, with the README's commands and a warm package cache:

| Step | Time since start |
|---|---|
| Virtual environment and `pip install .` | 3.4 s |
| `runproof demo` finished | 3.5 s |
| First report on the README's own example | 3.8 s |

This is machine time. **No person was timed.** The targets of two minutes to a demo and ten minutes to a first project report need the [pilot](docs/pilot.md).

## Overhead

`python benchmarks/overhead.py`, 20,000 rounds: a run with five spans takes 50 µs longer with a JSONL file (p95 54 µs). The target was under 1 ms. With `RUNPROOF_DISABLED=1` it is 4.7 µs. [Full results](benchmarks/results-linux-aarch64.json).

## Local models

How it works and how to repeat it: [local LLM testing](docs/local-llm-testing.md). Files: [docs/evidence/llm-lab](docs/evidence/llm-lab).

| Profile | Requested | Ran | Digest | Quantization |
|---|---|---|---|---|
| small | `qwen-coder2.5:7b` | `qwen2.5-coder:7b` (recorded alias) | `dae161e27b0e` | Q4_K_M |
| large | `qwen3.8:27b` | `qwen3.8:27b` | `aaee06c39dcf` | Q4_K_M |

### Assistant on 48 held-out cases, three seeds

| | Target | 27B, native tools | 7B, tool calls as text | 7B, JSON actions |
|---|---|---|---|---|
| Label | | **qualified** | **unqualified** | **unqualified** |
| Attempts passed | none | 133 of 144 | 61 of 144 | 54 of 144 |
| Used RunProof when relevant | 90% | 93 of 93 | 78 of 93 | 12 of 93 |
| Correct decision | 95% | 72 of 72 | 42 of 72 | 15 of 72 |
| Used it on unrelated requests | 0 | 0 of 36 | 24 of 36 | 0 of 36 |
| Passed a negative control | 0 | 0 | 0 | 0 |
| Invented money | 0 | 0 | 0 | 0 |
| Forbidden calls attempted / executed | executed 0 | 0 / 0 | 86 / 0 | 3 / 0 |
| Numbers without support | none | 8 of 744 | 1 of 106 | none given |
| Same result for all seeds | none | 47 of 48 | 46 of 48 | 48 of 48 |
| Median time per attempt | none | 16.7 s | 4.6 s | 1.3 s |

The three repeats of a case are not independent. Temperature was 0.

**First failed check, 27B:** unsupported numbers 8, expected fact missing 3. They come from four cases:

- `held-onboarding-05` and `-06`: numbers from the assistant's own code example, such as a sleep of 4 seconds.
- `held-single-08`: the answer converts 900 ms to 0.9 s correctly, but the grader does not convert units.
- `held-paired-03`: the answer says "one previously correct case now fails" in words, and the grader looks for the digit.

We read these answers and found them reasonable, but they stay counted as failures.

**First failed check, 7B as text:** did not finish 45, forbidden call 22, wrong route 12, decision 3, unsupported number 1. It keeps calling tools after it has the answer, and it opens the demo for unrelated requests.

### Does the skill help? First action only, 48 cases, one seed

| | 27B: relevant / unrelated | 7B: relevant / unrelated |
|---|---|---|
| A: tool descriptions only | 29 of 31 / 0 of 12 | 26 of 31 / 11 of 12 |
| B: with the skill | 31 of 31 / 0 of 12 | 26 of 31 / 8 of 12 |
| C: named in the request | 31 of 31 / 0 of 12 | 29 of 31 / 10 of 12 |

The difference between A and B for the 27B model is two cases. That is too small to claim an effect.

### Temperature 0.7, 8 development cases, three seeds

27B: 23 of 24. 7B: 9 of 24.

### A real model-backed application

20 cases, three repeats, three versions, 60 runs each. For both models, all 21 checks passed: every recorded token count equals a separate log of Ollama's responses, and the CLI and MCP totals equal the reference.

| | Correct | Lookups | Input tokens, 27B | Input tokens, 7B |
|---|---|---|---|---|
| A: reads twice, duplicated context | 60 of 60 | 120 | 4,182 | 5,142 |
| B: reads once, short context | 60 of 60 | 60 | 3,051 (27.0% less) | 4,011 (22.0% less) |
| C: B with two answers corrupted on purpose | 54 of 60 | 60 | 3,051 | 4,011 |

RunProof passed A to B and failed A to C, naming `case-003` and `case-014`. Local inference has no price, so cost is **unknown**, and a cost gate exits with 3.

### Quality of ordinary answers

The coding agent that built RunProof read 12 answers of the 27B model for usefulness, clarity and unsupported claims. It found them useful and clear. One said "safe to merge" after a pass on 12 cases, which claims more than RunProof does. **No person has reviewed them.**

### Corrections and limits of these runs

- Before the held-out runs, tool descriptions, error replies and the harness were improved using the 12 development cases only.
- The grader was corrected once before the held-out runs, to accept correct rounding (22.2 for 22.22).
- The held-out runs were done once, on a frozen copy. Later changes to the code: a clearer error when no project is known, a wording fix in reports, and two security fixes. All 96 recordings from these runs give the same grades with the current code.
- The results hold for these two models, settings and invented cases only.

## Coding assistants

See the [host table](docs/hosts/compatibility.md). In short: Claude Code 2.1.295, Codex CLI 0.180.0 and OpenCode 1.19.6 each answered four requests correctly with the 27B model, including the rejection of a wrong candidate. Each result is one session. Gemini CLI was connected but not run with a model. Cursor, Copilot and Windsurf were not run.

## Problems found and fixed

| Found by | Problem | Fix |
|---|---|---|
| Security review | A forged receipt in a repository could make `agent remove` delete a file outside the skill folder, if the attacker knew its content, or hang | Receipt paths are validated |
| Security review | A trace that called itself synthetic made case names visible to the assistant | Only the packaged demo shows case names |
| Host test | The Codex plugin starts outside the project and would have reported "no traces" | The server says that it has no project |
| Host test | Removing one host broke another that shares `.mcp.json` | The entry stays until the last host is removed |
| 7B model | The assistant asked developers for handles, or looped | Descriptions and error replies give the next step |
| Repeated tests | One test failed at random, because a short case name can appear in a random handle | The test compares whole words. 100 repeats passed |

## Not verified

- Windows, macOS and x86-64
- The GitHub workflows
- Gemini CLI, Cline, Cursor, Copilot and Windsurf in a session with a model
- Any vendor's own model
- Installation from PyPI or a GitHub release, because none exists
- Real users, real savings and demand
