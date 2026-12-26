# RunProof by SRVMIND

**Change your AI agent, then check the results.** RunProof finds an expensive or unreliable part of a Python agent and tells you whether your fix kept the right answers. It works offline.

You make the prompt shorter or the model cheaper. Did any case that used to pass break? RunProof runs the comparison on your own test cases and gives a decision you can use in CI:

```text
PASS  baseline -> candidate
  No new failures in 20 evaluated pairs. Estimated synthetic cost changed by
  USD -0.00320 (22.22% less).
  Change: Reuse one stable read per run and send the order record once.

                       Baseline    Candidate  Change
  Correct answers         20/20        20/20  no change
  Tool calls                 40           20  -20 (50.00% less)
  Model calls                20           20  no change
  Input tokens            4,000        2,400  -1,600 (40.00% less)
  Output tokens             800          800  no change
  Total cost        USD 0.01440  USD 0.01120  USD -0.00320 (22.22% less)
```

This is real output of the bundled demo. The demo's data and prices are **synthetic**, so the numbers show how RunProof works, not what you will save.

- **Finds** repeated reads, retry pressure, frequent failures, slow operations, input growth and budget overruns, with the runs that prove it
- **Compares** two versions case by case, and fails when a case that passed before fails now, even if the new version is cheaper
- **Refuses to guess.** Unknown cost is not zero, and missing evidence is not a pass
- **Stays local.** No account, no telemetry, no network code. It never stores prompts, arguments, results or error messages

**Status:** version 0.1.0, beta, not published. The PyPI package named `runproof` is an **unrelated project**. Install from this repository.

## Quickstart

You need Python 3.10 or later and about five minutes.

```bash
git clone https://github.com/ai4se4ai-lab/RunProof.git
cd RunProof
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
python -m pip install .
runproof demo
```

### Record one function

RunProof writes to `.runproof/` in the current directory. The files are readable only by you, and git ignores them.

```python
from runproof import monitor

@monitor(project="support")
def answer(order_id: str) -> str:
    return "delivered" if order_id == "A1" else "unknown"

print(answer("A1"))
```

```bash
python app.py
runproof report --project support
```

One decorator sees **time and exceptions only**. It cannot see tool calls, tokens or whether the answer was right. The report lists what is unknown and the line of code that adds it.

### Record tools, tokens and quality

```python
from runproof import RunProof

def lookup(order_id: str) -> str:
    return {"A1": "delivered"}.get(order_id, "unknown")

with RunProof(project="support", path="./support.jsonl") as client:
    with client.run(case_id="case-001", variant="baseline") as run:
        for _ in range(2):
            with run.tool("lookup", read_only=True, operation_key="read-1"):
                status = lookup("A1")
        with run.model("fixture-model") as call:
            result = f"Status is {status}"
            call.usage(input_tokens=200, output_tokens=40)
        run.evaluate(passed=result == "Status is delivered")
```

`runproof report --input support.jsonl` now points at the repeated read. The token counts here are made up; copy yours from the provider's response.

### Fix it, then prove it

Run the same cases with your change and `variant="candidate"`:

```bash
runproof compare baseline.jsonl candidate.jsonl --require-complete --max-new-failures 0
```

Exit code 0 means pass, 1 a regression, 2 invalid input, 3 not enough evidence. Try it on the demo's shortcut, which is just as cheap and wrong twice:

```bash
runproof compare runproof-demo/baseline.jsonl runproof-demo/shortcut.jsonl --require-complete --max-new-failures 0
```

To run this on every pull request, see [evaluation in CI](docs/evaluation.md#in-ci).

## Ask your coding assistant

RunProof includes a skill and a local, read-only MCP server (Python 3.11+). From a checkout, install it into your project's environment and preview the setup:

```bash
python -m pip install "/path/to/RunProof[mcp]"
runproof agent setup --host claude-code            # preview, writes nothing
runproof agent setup --host claude-code --apply
```

Restart the assistant and ask:

> Did my change make this agent cheaper without breaking any cases?

| Assistant | Setup | Tested |
|---|---|---|
| [Claude Code](docs/hosts/claude-code.md) | `--host claude-code` | In real sessions, with a local model |
| [OpenAI Codex CLI](docs/hosts/codex.md) | `--host codex` | In real sessions, with a local model |
| [OpenCode](docs/hosts/opencode.md) | `--host opencode` | In real sessions, with a local model |
| [Gemini CLI](docs/hosts/gemini-cli.md) | `--host gemini-cli` | Connects. No session with a model yet |
| [Cline](docs/hosts/cline.md) | `--host cline --scope user` | Connects. No session with a model yet |
| [Cursor](docs/hosts/cursor.md), [Copilot in VS Code](docs/hosts/copilot-vscode.md), [Windsurf](docs/hosts/windsurf.md) | `--host cursor`, `copilot-vscode`, `windsurf` | Experimental: configuration files only |

This is a shortened answer from OpenCode with a local 27B model, about a cheaper version of the [playground](examples/agent-playground/README.md) that gives wrong answers (synthetic data):

> **No — the change is cheaper but fails the gate: 2 previously correct cases now break.**
> - Cost: USD 0.000696 → 0.000552 (−20.69%)
> - Correct answers: 12 → 10 of 12 matched cases (−2)
>
> **Next action:** don't merge; review the 2 newly failing cases

Your assistant may send tool results to its model provider. They hold counts, timings and opaque references, not prompts or case names. [Details](docs/privacy.md#coding-assistants).

## How it works

```mermaid
flowchart LR
  A[Your agent] -->|one JSON line per run| B[(.runproof)]
  B --> C[Find problems]
  B --> D[Compare versions]
  C --> E[CLI, HTML, JSON]
  D --> E
  C --> F[Local MCP server]
  D --> F
  F --> G[Coding assistant]
```

The CLI, the Python library and the assistant tools call the same functions, so they give the same decision. The core uses only the standard library. [Architecture](docs/architecture.md) follows one trace through every step.

## Evidence

Each result has a command you can run. [VALIDATION_REPORT.md](VALIDATION_REPORT.md) has environments, failures and what was not tested.

| Question | Result | Repeat it |
|---|---|---|
| Does it catch a cheap but wrong version? | Yes. The demo's shortcut costs 22.22% less and fails, because 2 of 20 answers became wrong | `runproof demo` |
| Are recorded tokens right with a real model? | Yes. In 360 runs of a small app on two local models, every count equals a separate log | [lab](docs/local-llm-testing.md) |
| Can an assistant use it correctly? | A 27B local model made the right decision in 72 of 72 graded attempts and never used RunProof on unrelated requests | [lab](docs/local-llm-testing.md) |
| Does that hold for every model? | **No.** A 7B local model was right in 42 of 72 and is not recommended | [lab](docs/local-llm-testing.md) |
| What does recording cost? | 50 µs per run with five spans, on the test machine | `python benchmarks/overhead.py` |

Not known yet: savings in real projects, and behavior on Windows and macOS.

## Integrations

| Works with | Example |
|---|---|
| Plain Python, asyncio, threads, several processes | [plain_python](examples/plain_python/after.py), [asyncio_agent.py](examples/asyncio_agent.py) |
| OpenAI Python SDK (token usage) | [openai_usage.py](examples/openai_usage.py) |
| LangGraph | [langgraph_agent.py](examples/langgraph_agent.py) |
| OpenTelemetry (OTLP/JSON files) | [mapping table](docs/integrations.md#opentelemetry) |
| GitHub Actions | [downstream-workflow.yml](examples/ci/downstream-workflow.yml) |

The [agent playground](examples/agent-playground/README.md) is a small app with a real improvement and a real regression.

## Limits

- RunProof sees what your code records. It does not trace libraries by itself.
- You supply the test cases and the check for a correct answer. A pass covers those cases only.
- Costs come from recorded charges or a price table you provide. There are no built-in prices.
- Datasets are read into memory, up to 100,000 runs.
- Case and variant labels are stored as you write them. Use opaque labels.

## Troubleshooting

Run `runproof check` first. If the help text describes a tool for unattended coding agents, the unrelated PyPI package is installed: uninstall it, then install from this repository. More: [troubleshooting](docs/troubleshooting.md).

## Documentation

[Quickstart](docs/quickstart.md) · [Diagnostics](docs/diagnostics.md) · [Evaluation](docs/evaluation.md) · [Integrations](docs/integrations.md) · [Assistants](docs/hosts/README.md) · [MCP server](docs/mcp.md) · [Privacy](docs/privacy.md) · [Architecture](docs/architecture.md) · [Local LLM testing](docs/local-llm-testing.md) · [Changelog](CHANGELOG.md)

Coding agents should read [AGENTS.md](AGENTS.md).

## Website

The project page is in [website/](website/README.md). It is static and needs only Python. From the repository root:

```bash
python3 -m http.server 4321 --bind 127.0.0.1 --directory website
```

Open <http://127.0.0.1:4321/>. If the repository is on another machine, see [open it from another machine](website/README.md#open-it-from-another-machine).

## Contributing and license

See [CONTRIBUTING.md](CONTRIBUTING.md), and [SECURITY.md](SECURITY.md) for vulnerabilities. Licensed under the [Apache License 2.0](LICENSE).
