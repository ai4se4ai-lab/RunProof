# RunProof by SRVMIND

**Did your change make your AI agent cheaper, or did it break something?** RunProof runs offline and answers that question for Python agents.

You shorten a prompt, switch to a cheaper model or remove a tool call. RunProof compares the old and new versions on the same test cases and tells you `PASS` or `FAIL`:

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

This is real output from the built-in demo. Its data and prices are **synthetic**, so do not expect the same savings.

**What you can do with it**

- **Find waste:** repeated reads, retries, slow steps, growing inputs and budget overruns
- **Check a change:** if a case that used to pass now fails, the result is `FAIL`, even if the new version is cheaper
- **Find missing test cases:** see which mistakes your cases would not notice, and get suggestions for new ones
- **Protect your main branch:** run the same check on every pull request

It needs no account and sends no telemetry. Recorded runs hold no prompts, arguments, results or error messages.

> **Status:** 0.1.0 beta. RunProof is not on PyPI. The PyPI package named `runproof` is an **unrelated project**, so install from this repository.

## Install and try the demo

You need Python 3.10 or later.

```bash
git clone https://github.com/ai4se4ai-lab/RunProof.git
cd RunProof
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
python -m pip install .
runproof demo
```

For the full report, open `runproof-demo/demo-report.html`.

## Use it in your code

Each step below is a complete script that you can copy and run. No API key is needed.

### Step 1: Record a function

Save this as `app.py`:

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

The decorator records **time and exceptions only**. The report lists what is still unknown and how to add it. Traces go to `.runproof/`, which git ignores.

### Step 2: Record tools, tokens and correctness

Save this as `explicit.py`:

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

```bash
python explicit.py
runproof report --input support.jsonl
```

The report now points out that `lookup` read the same thing twice. In your own code:

| Write | To record |
|---|---|
| `client.run(case_id=..., variant=...)` | One test case, run by one version of your agent |
| `run.tool(..., operation_key=...)` | A tool call. Equal keys mark the same call, so repeats can be found |
| `call.usage(...)` | Token counts. Copy them from the provider's response. The ones here are made up |
| `run.evaluate(passed=...)` | Whether the answer was right. You supply this check |

### Step 3: Compare two versions

This script runs the same two cases with either version. The baseline reads each order twice, and the candidate reads it once. Save it as `agent.py`:

```python
import sys

from runproof import RunProof

ORDERS = {"A1": "delivered", "B2": "in transit"}
CASES = [  # case label, input, correct answer
    ("case-001", "A1", "Status is delivered"),
    ("case-002", "B2", "Status is in transit"),
]


def answer(run, order_id, reads):
    for _ in range(reads):
        with run.tool("lookup", read_only=True, operation_key=order_id):
            status = ORDERS[order_id]
    with run.model("example-model") as call:  # your real model call goes here
        text = f"Status is {status}"
        call.usage(input_tokens=100 * reads, output_tokens=10)  # copy from the provider's response
    return text


variant = sys.argv[1]  # "baseline" or "candidate"
reads = 2 if variant == "baseline" else 1  # the change: read each order once

with RunProof(project="support", path=f"./{variant}.jsonl") as client:
    for case_id, order_id, expected in CASES:
        with client.run(case_id=case_id, variant=variant) as run:
            run.evaluate(passed=answer(run, order_id, reads) == expected)
```

```bash
python agent.py baseline
python agent.py candidate
runproof compare baseline.jsonl candidate.jsonl --require-complete --max-new-failures 0
```

The result is `PASS`: 2 of 2 answers are still correct, with half the tool calls. Cost is `unknown` because the script gives no prices. To add them, see [integrations](docs/integrations.md).

**Now break it.** Change `ORDERS[order_id]` to `ORDERS["A1"]`, delete `candidate.jsonl`, and run the last two commands again. The result is `FAIL`, and it names `case-002`.

> Delete the old trace file before each rerun. New runs are added to the file, and duplicate cases give `INSUFFICIENT EVIDENCE`.

### What the result means

| Result | Exit code | What to do |
|---|---|---|
| `PASS` | 0 | Your cases still pass. Review the change as usual |
| `FAIL` | 1 | Look at the newly failing cases before you merge |
| Invalid input | 2 | Fix the file or the command |
| `INSUFFICIENT EVIDENCE` | 3 | Something is missing, such as a case or a quality check. This is **not** a pass |

### Step 4: Strengthen your test cases

A `PASS` is only as good as your cases. RunProof can break your agent on purpose, one small fault at a time, and suggest inputs that expose the faults your cases miss. Try it from this repository:

```bash
python examples/test_suite/improve_suite.py
```

The example starts with one easy case and shows why that is not enough:

| | 1 case | 6 cases |
|---|---|---|
| Injected faults caught | 10 of 33 | 21 of 33 |
| A cheaper agent that forgets a rule | `PASS` | `FAIL` |

You decide the right answer for each suggested case. In the example, that review also finds a bug in the current agent. Suggestions use the Python API, because RunProof cannot start your agent by itself.

**Keep a list of reviewed cases**, so that nobody can leave one out unnoticed. This uses the files from step 3. If you broke the agent there, undo that, delete `candidate.jsonl` and run the candidate again first:

```bash
runproof suite init --runs baseline.jsonl --apply        # every case starts as a draft
runproof suite approve case-001 --by reviewer-1 --expected '"Status is delivered"' --apply
runproof suite approve case-002 --by reviewer-1 --expected '"Status is in transit"' --apply
runproof suite check --runs baseline.jsonl               # broken, outdated, missing or redundant cases
runproof compare baseline.jsonl candidate.jsonl --cases runproof-cases.json --require-complete --max-new-failures 0
```

If an approved case has no result, the last command cannot return `PASS`. The list is saved in `runproof-cases.json`. Unlike recorded runs, it **holds the inputs and answers you write**, so use only synthetic or sanitized data. [How it works, and its limits](docs/test-suite-design.md).

### Step 5: Check every pull request

Exit codes make the command work as a CI check. Start from the [GitHub Actions example](examples/ci/downstream-workflow.yml) and read [evaluation in CI](docs/evaluation.md#in-ci).

## Ask your coding assistant

You can ask questions instead of running commands. RunProof includes a skill and a local, read-only MCP server (Python 3.11+). In your project's environment:

```bash
python -m pip install "/path/to/RunProof[mcp]"
runproof agent setup --host claude-code            # preview, writes nothing
runproof agent setup --host claude-code --apply
```

Restart the assistant and ask:

> Did my change make this agent cheaper without breaking any cases?

| Assistant | `--host` | Tested |
|---|---|---|
| [Claude Code](docs/hosts/claude-code.md) | `claude-code` | Real sessions with a local model |
| [OpenAI Codex CLI](docs/hosts/codex.md) | `codex` | Real sessions with a local model |
| [OpenCode](docs/hosts/opencode.md) | `opencode` | Real sessions with a local model |
| [Gemini CLI](docs/hosts/gemini-cli.md) | `gemini-cli` | Connects. No session with a model yet |
| [Cline](docs/hosts/cline.md) | `cline --scope user` | Connects. No session with a model yet |
| [Cursor](docs/hosts/cursor.md) | `cursor` | Experimental: configuration files only |
| [Copilot in VS Code](docs/hosts/copilot-vscode.md) | `copilot-vscode` | Experimental: configuration files only |
| [Windsurf](docs/hosts/windsurf.md) | `windsurf` | Experimental: configuration files only |

**Privacy:** your assistant may send RunProof's results to its model provider. They hold counts, timings and opaque references, not prompts or case names. [Details](docs/privacy.md#coding-assistants).

## Works with

| Tool | Start here |
|---|---|
| Plain Python | [after.py](examples/plain_python/after.py) |
| asyncio | [asyncio_agent.py](examples/asyncio_agent.py) |
| OpenAI Python SDK (token usage) | [openai_usage.py](examples/openai_usage.py) |
| LangGraph | [langgraph_agent.py](examples/langgraph_agent.py) |
| OpenTelemetry (OTLP/JSON files) | [mapping table](docs/integrations.md#opentelemetry) |

For a small app with one real improvement and one real regression, try the [agent playground](examples/agent-playground/README.md).

## Know the limits

- RunProof sees only what your code records. It does not trace libraries by itself.
- A `PASS` covers your test cases only. [Step 4](#step-4-strengthen-your-test-cases) shows how to find missing ones.
- Searching for new cases can run your agent thousands of times. Use a scripted or local model for that.
- There are no built-in prices. You record charges or provide a price table.
- Case and variant labels are stored as you write them. Use labels like `case-001`, never names, emails or prompts.
- Datasets are read into memory, up to 100,000 runs.
- Savings in real projects, and behavior on Windows and macOS, have not been measured yet.

## How well is it tested?

| Question | Result |
|---|---|
| Does it catch a cheap but wrong version? | Yes. The demo includes one that costs 22.22% less and gets 2 of 20 answers wrong. It fails |
| Are recorded token counts right with real models? | Yes. In 360 runs on two local models, every count matched a separate log |
| Can an assistant use it correctly? | It depends on the model. A 27B local model was right in 72 of 72 graded attempts. A 7B model was right in 42 of 72 and is not recommended |
| Do the suggested cases find more faults? | Yes, on four small scripted agents we wrote: 91.9% of 188 hidden faults, against 78.6% for random cases and 83.3% for varied ones. For one agent, varied cases did as well. Not yet tested on a production agent |
| How much time does recording add? | 50 µs per run with five spans, on the test machine |

To repeat these, see the [validation report](VALIDATION_REPORT.md), the [test case evaluation](docs/test-suite-design.md#10-results) and [local LLM testing](docs/local-llm-testing.md).

## Something not working?

- Run `runproof check` first.
- If `runproof --help` describes a tool for unattended coding agents, you have the unrelated PyPI package. Uninstall it, then install from this repository.
- For anything else, see [troubleshooting](docs/troubleshooting.md).

## Learn more

- **Using it:** [Quickstart](docs/quickstart.md) · [Diagnostics](docs/diagnostics.md) · [Evaluation](docs/evaluation.md) · [Better test cases](docs/test-suite-design.md) · [Integrations](docs/integrations.md) · [Assistants](docs/hosts/README.md) · [MCP server](docs/mcp.md)
- **How it works:** [Architecture](docs/architecture.md) · [Privacy](docs/privacy.md) · [Changelog](CHANGELOG.md)
- **Working on RunProof:** [Contributing](CONTRIBUTING.md) · [Website](website/README.md) · [AGENTS.md](AGENTS.md) for coding agents · [Security](SECURITY.md) for vulnerabilities

Licensed under the [Apache License 2.0](LICENSE).
