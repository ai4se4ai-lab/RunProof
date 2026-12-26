# Quickstart

You need Python 3.10 or later. Nothing here uses a network, an account or an API key.

## 1. Install from a checkout

RunProof is not on PyPI. The PyPI project named `runproof` is **unrelated**, so do not run `pip install runproof`.

```bash
git clone https://github.com/ai4se4ai-lab/RunProof.git
cd RunProof
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
python -m pip install .
```

## 2. See it work

```bash
runproof demo
```

The demo runs a small support agent on 20 synthetic cases and writes `./runproof-demo`. It compares a baseline with a cheaper version, and then with a shortcut that is just as cheap but wrong in two cases. Open `runproof-demo/demo-report.html` for the full report.

## 3. Record your own function

Create `app.py`:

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

The trace is in `.runproof/support.jsonl`, readable only by you and ignored by git.

One decorator sees how long the call took and whether it raised. It cannot see tool calls, token usage or whether the answer was right. The report lists each unknown and the code that fills it.

## 4. Record what matters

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
runproof report --input support.jsonl
```

The report now names a repeated read. The token counts in this example are made up. In your code, copy them from the provider's response.

- `case_id` must be the same for the same test case in every version. Use opaque labels.
- `operation_key` marks equal calls. Only a per-run number is stored.
- `run.evaluate` needs an answer you can check independently of the agent.

## 5. Compare two versions

Run the same cases with your change, using `variant="candidate"` and another file. Then:

```bash
runproof compare baseline.jsonl candidate.jsonl --require-complete --max-new-failures 0
```

| Exit code | Meaning |
|---|---|
| 0 | Every requested gate passed, or you requested none |
| 1 | A gate failed, for example a case that used to pass now fails |
| 2 | Invalid input or arguments |
| 3 | Not enough evidence, for example a missing case or quality check |

## Next

- Add costs, or connect the OpenAI SDK, LangGraph or OpenTelemetry: [integrations](integrations.md)
- Ask your coding assistant instead: [host guides](hosts/README.md)
- Run the check on every pull request: [evaluation](evaluation.md#in-ci)
- Try a small app with a real regression: [agent playground](../examples/agent-playground/README.md)
