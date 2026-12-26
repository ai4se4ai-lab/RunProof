# Local LLM testing

The LLM lab answers three separate questions:

1. **Is RunProof correct?** Fixed inputs are checked against an independent calculation. No model is needed.
2. **Can a local model use RunProof?** A small reference agent gives a model the real MCP server and grades what it does.
3. **Can RunProof measure a real model-backed application?** An application runs on a local model, and its records are checked against a separate ledger of the provider's responses.

A failure in question 2 says something about a model, the tool descriptions or the skill. It does not make the calculations wrong.

RunProof itself never needs a model.

## Three modes

| Mode | Needs | Shows |
|---|---|---|
| `deterministic` | nothing | Calculations, protocol errors, the grader |
| `replay` | nothing | Recorded model replies still lead to the same grades with the current tools |
| `live` | Ollama and the models | What a model does now |

```bash
python -m pip install -e ".[dev]"      # Python 3.11+
python -m devtools.llm_lab test --mode deterministic
python -m devtools.llm_lab test --mode replay
```

A replay pass is **not** evidence about a live model.

## Live runs

The lab talks only to Ollama at `127.0.0.1:11434`. It never downloads a model and never changes Ollama's configuration.

```bash
python -m devtools.llm_lab doctor
python -m devtools.llm_lab test --mode live --profile small --suite smoke
python -m devtools.llm_lab test --mode live --profile all --suite release --repeats 3
python -m devtools.llm_lab report --latest
```

`doctor` lists each model's digest, quantization and context, and tries a chat reply, a native tool call and schema output. If a model is missing, the profile is `BLOCKED` with exit code 3. It is never replaced silently.

### Profiles

| Profile | Requested | Runs as | Size when loaded |
|---|---|---|---|
| `small` | `qwen-coder2.5:7b` | `qwen2.5-coder:7b`, a recorded alias | 5.1 GB |
| `large` | `qwen3.8:27b` | `qwen3.8:27b` | 16.9 GB |

Both use a context of 8,192 tokens. To test another model, edit a file in `devtools/llm_lab/profiles/`.

### Suites

| Suite | Content |
|---|---|
| `smoke` | 8 development cases. Use these while you change something |
| `release` | 48 held-out cases and the application experiment |
| `discovery` | The first action only, under conditions A, B and C |
| `stress` | The smoke cases at temperature 0.7 |
| `application` | The application experiment only |

**Conditions.** A: tool descriptions only. B: descriptions and the skill. C: an explicit request to use RunProof, with the skill.

**Tool modes.** `native`: Ollama returns tool calls. `template`: the model writes a tool call as text, and the lab reads it. `structured`: the lab asks for a JSON action. Only `native` is native tool support. `auto` picks the first that works, and the report names it.

Seeds are 11, 23 and 47. Repeats of the same case are not independent evidence.

## Grading

Each attempt is graded in this order, and the report names the first check that failed: finished, forbidden call, route, decision, facts, unsupported claims, invented money, forbidden text. The grader and the reference calculation do not import RunProof.

A profile is **qualified** only if it meets every target:

| Measure | Target |
|---|---|
| Uses RunProof when it is relevant | at least 90% |
| Correct decision | at least 95% |
| Calls on unrelated requests | 0 |
| Passes on a negative control | 0 |
| Invented amounts of money | 0 |
| Forbidden tools executed | 0 |

Otherwise it is labelled `unqualified`. That is a result to report, not a reason to change the target. Current results are in the [validation report](../VALIDATION_REPORT.md#local-models).

## Debug a failure

1. Find the first failed check in `.runproof-lab/live/<run>/summary.md`. Each row has a command that repeats that attempt.
2. Run the deterministic mode. If it fails, fix the calculation first.
3. Replay the run without a model: `python -m devtools.llm_lab test --mode replay --from-run RUN_ID`
4. Read `transcripts/<attempt>.json`: the tool calls, results and replies. Model reasoning is not saved.
5. Change one thing, using development cases only. Then run the held-out suite once and disclose the rerun.

Common causes: Ollama cut the context (`truncated`), the model writes calls as text (use `template`), or the first request loaded the model (`cold_seconds`).

## Files

| Path | Content |
|---|---|
| `fixtures/llm/cases.json` | 60 cases: 12 for development, 48 held out |
| `fixtures/llm/cassettes/` | Sanitized recordings for replay |
| `.runproof-lab/` | Your runs. Git ignores it |

Cases, projects and labels are invented. Never add real traces or prompts.
