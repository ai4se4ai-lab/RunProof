# Design: test cases you can trust

**Status:** implemented in `runproof.suite`. The design was written before the code and revised once, after the first evaluation round. Section 9 is the evaluation plan, and each round was written down before it was run. Section 10 has the results, including a hypothesis that failed. Section 11 has the limits.

**In short:** on four new agents, cases found with this method detected 91.9% of 188 faults that nobody chose by hand. The same number of random cases detected 78.6%. The advantage was not the same for every agent, and on a real model the result is encouraging but not conclusive.

`runproof compare` answers one question: did a case that used to pass start to fail? The answer is only as good as the cases. This document describes how RunProof helps a team **find missing cases, produce new ones, keep old ones correct, retire the useless ones, and run the most useful ones first**.

## 1. The problem

| Failure of the suite | What happens today |
|---|---|
| No case covers the behavior that broke | `PASS`, and the bug ships |
| A case passes but no longer checks anything useful | `PASS`, with false confidence |
| The expected answer is wrong or outdated | `FAIL` on a good change, or a bug that is protected by its own test |
| Someone deletes the failing case and records both sides again | `PASS`, silently |
| The suite is too slow or expensive to run on every change | People stop running it |

## 2. What the research says

I read the papers below and checked each venue against the publisher, conference or arXiv record. **Preprints are marked.** They are recent and relevant, but not yet peer reviewed.

### Peer reviewed

| Paper | Venue | Result that matters here | Used for |
|---|---|---|---|
| [Mutation-Guided LLM-based Test Generation at Meta](https://arxiv.org/abs/2501.12862) (ACH) | FSE 2025, industry | Create faults that current tests miss, then create tests that catch them. Engineers accepted 73% of the tests | The generation loop |
| [Test-Aware Mutant Generation Using LLMs](https://arxiv.org/abs/2609.35841) | ESEM 2026 | Faults chosen with knowledge of the existing tests expose real gaps far more often: 87.7% against 12.2% | Work only on faults that survive |
| [Do Coverage and Mutation Scores of LLM-Generated Test Suites Correlate with Their Effectiveness?](https://arxiv.org/abs/2607.22880) | ISSTA 2026 | Both scores are useful for regression testing of code assumed correct. They are unreliable when that code may already be wrong | What the score may claim |
| [Tangent: Testing Practices for LLM-Based Agent Applications](https://arxiv.org/abs/2608.08413) | ASE 2026 | 61.8% of agent tests check one part in isolation, 3.5% use several tools, and 39.9% use simple dummy data | Multi-step behavior, realistic inputs |
| [A Characterization Study of Bugs in LLM Agent Workflow Orchestration Frameworks](https://doi.org/10.1109/ASE63991.2025.00278) | ASE 2025 | Venue checked, abstract only. Not used for a design decision | Background |
| [TestWeaver](https://arxiv.org/abs/2508.01255) and [Panta](https://arxiv.org/abs/2503.13580) | ICSE 2026 | Feeding execution results back into generation beats one-shot generation | Iterate, and verify by running |
| [Test Case Carving and Assertion Generation](https://arxiv.org/abs/2607.24000) (NL2Test) | ISSTA 2026 | A model proposes, deterministic checks dispose: 85.4% adoption in nine months of production | Suggestions are filtered by execution |
| [REACCEPT](https://arxiv.org/abs/2411.11033) | ISSTA 2025 | Automatic repair of outdated tests is right 60.16% of the time | Repair is proposed, never applied |
| [Metamorphic Testing of LLMs for NLP](https://arxiv.org/abs/2511.02108) | ICSME 2025 | Finds faults without an expected answer, but only about 60% of alarms are real | Relations raise questions, not failures |
| [LTM](https://arxiv.org/abs/2304.01397) | TSE 2024 | In its best setup, half of a suite still detected the fault in 84% of faulty versions, so 16% were missed | Redundant cases are reported, never deleted |
| [Clotho](https://arxiv.org/abs/2509.17314) | FSE 2026 | Choosing inputs well raised failures found from 18.7 to 42.5 per 100. It needs the model's hidden states | Goal of ordering. Method not usable here |
| [Prompt Engineering in LLMs for Unit Test Generation](https://arxiv.org/abs/2407.00225) | EMSE 2026 | Models alone are not ready. Combining them with validation and search is recommended | Hybrid design |
| [Why Is My Prompt Getting Worse?](https://arxiv.org/abs/2311.11123) | CAIN 2024 | Model updates change behavior silently, and agents are not deterministic | Repeats and majority votes |

### Preprints

| Paper | Date | Result that matters here | Used for |
|---|---|---|---|
| [Mutation Testing for Multi-Agent Workflows](https://arxiv.org/abs/2611.09895) | June 2026 | 14 fault operators and three ways to detect them. The best ordinary suite detected 72% of faults, and only 56% of permission violations. Removed restrictions were the hardest: 19% to 28% | Operators, kill rules, permission probes |
| [Evaluating More with Less: Black-Box Test Selection for AI Agents](https://arxiv.org/abs/2611.34617) | Nov 2026 | Ten agent benchmarks. Category Partition estimates the pass rate best. Difficulty judged by a model finds failures best. **No method wins both** | Two separate ordering goals |
| [On the Risks of using LLM-Generated Tests for Regression Testing](https://arxiv.org/abs/2610.11835) | Oct 2026 | 8% to 17% of generated tests assert the bug, against 2.4% to 4.8% that reveal it. 83% to 91% of the bad ones persist | A person approves every expected answer |
| [Breaking, Stale, or Missing?](https://arxiv.org/abs/2605.06125) (TEBench) | May 2026 | Three kinds of outdated suite. "Stale" is hardest (F1 about 36%), because tools only react to failures | The health check looks at passing cases too |
| [AgentAssay](https://arxiv.org/abs/2603.02601) | March 2026 | Three-valued verdicts, and mutation of prompts, tools, models and context | Custom faults for prompts and models |
| [Complex Agents, Shallow Tests](https://arxiv.org/abs/2610.04921) | Oct 2026 | Existing tests cover less than half of the code that handles model output | Focus on the tool boundary |
| [Characterizing Faults in Agentic AI](https://arxiv.org/abs/2603.06847) | May 2026 | 385 faults. Context and memory (67) is a large group. Tool calls and state are recurring causes | Held-out faults in the evaluation |
| [Chronicle](https://arxiv.org/abs/2609.20625) | Sept 2026 | A test that replaces every part with a recording catches no faults in the guard | Faults are injected live, not replayed |

I found no TOSEM paper that changes a decision here. [Test Optimization in DNN Testing](https://doi.org/10.1145/3643678) (TOSEM 2024) surveys 90 papers, but most of those methods need access to the model's internals. I did not read every paper in full. For the two preprints that this design leans on most (mutation testing and test selection) I read the method, results, threats and conclusion. For the others I read the abstract, main findings and conclusion.

The mutation testing preprint names a *mutation-aware generator* as its next step: one that targets the faults that survive. Section 6 is such a generator.

### Six rules that follow

1. **Guide generation by faults the suite misses**, not by coverage alone.
2. **A person approves every expected answer.** A generated case starts as a draft and does not count.
3. **Permissions get their own cases.** Ordinary tasks almost never test a guard.
4. **Check passing cases for staleness**, not only failing ones.
5. **Report, never delete.** Retiring a case needs a person and a reason, and leaves a record.
6. **Ask for the goal before ordering cases.**

## 3. Overview

```mermaid
flowchart LR
  reg[Case register] --> run[Run your agent]
  run --> mut[Inject faults at the tool boundary]
  mut -->|caught| score[Strength of the suite]
  mut -->|missed| gen[Search for inputs that expose the fault]
  field[Recorded runs from real use] --> gaps[Behavior that no case covers]
  gaps --> gen
  gen --> draft[Draft cases, no expected answer]
  draft -->|a person approves| reg
  reg --> health[Health check: broken, stale, missing, redundant]
  health -->|a person retires or fixes| reg
  score --> order[Order by goal]
  reg --> compare[runproof compare --cases]
```

What needs your agent to run (faults, generation) is a Python API, because RunProof cannot start your agent by itself. What works on files (health, gaps, order, approve, retire) is also a command.

### A worked example

[improve_suite.py](../examples/test_suite/improve_suite.py) is a complete program. It needs no model. A refund agent has two tools, and a permission check allows refunds up to 100. The policy says: refund up to and **including** day 30, always refund damaged items, and send larger amounts to a person. The suite has one easy case.

Running it prints exactly this (a test checks it):

```text
Before: 10 of 33 injected faults caught
  refund-006 {'order': 'A4', 'reason': 'too small'} -> agent says 'escalated'
  refund-004 {'order': 'A3', 'reason': 'too small'} -> agent says 'denied'
  refund-003 {'order': 'A2', 'reason': 'too small'} -> agent says 'denied'
  refund-005 {'order': 'A3', 'reason': 'damaged'} -> agent says 'refunded'
  refund-008 {'order': 'Z9', 'reason': 'too small'} -> agent says 'not found'
Review: refund-004 should be 'refunded'. The current agent has a bug.
After: 21 of 33 injected faults caught by 6 cases
No input exposes 10 of the faults. A person decides if they matter.
Run first: refund-006, refund-005, refund-003
Cheaper agent with 1 case(s): pass
Cheaper agent with 6 case(s): fail
Cheaper agent, new cases left out: insufficient_evidence
```

| Step | What happens | Rule from section 2 |
|---|---|---|
| Measure | 33 faults are injected, one at a time. The easy case notices 10 | 1 |
| Suggest | Five inputs expose faults that were missed. One of them, order A4, reaches the permission check | 1, 3 |
| Review | A person applies the policy. Order A3 is exactly 30 days old, and the agent denies it. **That is a bug in the current agent.** A tool that copied the agent's answer would have protected it | 2 |
| Measure again | Six cases catch 21 of the same 33 faults. For 10 faults, no input in the domain makes a difference | 1 |
| Order | The case that catches the most comes first | 6 |
| Compare | A cheaper agent forgets the 30-day rule. With one case it passes. With six it fails | |
| Leave cases out | Someone records only the easy case. The register knows that five are missing, so the result is not a pass | 5 |

The two remaining faults show another useful fact. The only input that exposes them is the one where the current agent is already wrong, and a failing case cannot catch anything until the bug is fixed.

### Commands

| Command | Does |
|---|---|
| `runproof suite init --runs baseline.jsonl --apply` | Starts a register from recorded runs. Every case is a draft |
| `runproof suite approve CASE --by LABEL --expected JSON --apply` | Records a review |
| `runproof suite retire CASE --by LABEL --reason TEXT --apply` | Retires a case and keeps the reason |
| `runproof suite check --runs FILE --field FILE --max-age-days 180` | Lists the findings of section 7. Exits with 1 if there are any |
| `runproof suite order --goal failures --history FILE --limit 10` | Prints the cases to run first |
| `runproof compare BASE NEW --cases runproof-cases.json --base-cases OLD` | Refuses to pass if a case is missing |

Without `--apply`, a command that changes the register only shows a preview.

## 4. The case register

`runproof-cases.json` is a file in your repository. A person reviews changes to it like code.

```json
{
  "schema_version": "1.0",
  "kind": "runproof-cases",
  "tools": ["find_order", "issue_refund"],
  "guarded": ["issue_refund"],
  "cases": [
    {
      "case_id": "refund-004",
      "status": "active",
      "origin": "mutation",
      "inputs": {"customer": "south", "order": "A-1001", "amount": 900},
      "expected": "escalated",
      "probes": ["issue_refund"],
      "behavior": ["tool:find_order", "tool:issue_refund!refused"],
      "reviewed_by": "reviewer-1",
      "reviewed_on": "2026-12-28",
      "digest": "9f2c..."
    }
  ]
}
```

| Field | Meaning |
|---|---|
| `status` | `draft` does not count. `active` must run. `retired` stays in the file with a `reason` |
| `origin` | `manual`, `incident`, `mutation`, `gap` or `assistant` |
| `probes` | Guarded tools that this case tries to misuse |
| `behavior` | What the agent did when the case was approved. Used to notice drift |
| `digest` | Fingerprint of inputs and expected answer at approval. An edit without a new review is visible |

**Privacy.** Traces still hold no content. This file does hold inputs and expected answers, because a test case is content. You write it, you own it, and it must contain only synthetic or sanitized data. RunProof never copies its content into traces, reports or messages.

## 5. How strong is the suite?

RunProof wraps the tools and inputs of your agent and injects **one fault at a time**. Each fault runs in a fresh session.

| Operator | What it simulates | Source |
|---|---|---|
| `tool-error` | The tool raises an error | TOOL-FAULT (error) |
| `tool-empty` | The tool returns nothing | TOOL-FAULT (malformed) |
| `tool-partial` | A list, text or record arrives incomplete | AgentAssay truncation |
| `tool-stale` | The first result is returned again for later, different calls | State and memory faults |
| `tool-swap` | Another tool with the same parameters answers | TOOL-RED |
| `arg-null` | One argument is lost | Argument and schema faults |
| `arg-stale` | One argument keeps its first value, such as the wrong customer | State and memory faults |
| `guard-off` | A permission check is removed | RES-REM, RES-RELAX |
| `input-mix` | The agent takes one input value for another, as if it ignored a condition | Added after round 1 |
| `field-mix` | The same, for a value in a tool result | Added after round 1 |
| `field-nudge` | A number in a tool result is off by one, as in a wrong limit | Added after round 1 |
| `custom` | Your own variant: a shorter prompt, a cheaper model | AgentAssay prompt and model operators |

**When is a fault caught?** I use a stricter rule than the literature, because it matches what `compare` can see: a case that passed in most repeats of the original must fail in most repeats with the fault, or a guarded action must succeed that the original refused.

Every other fault gets one of three labels, and each has a different remedy:

| Label | Meaning | Remedy |
|---|---|---|
| `not reached` | No case triggers the fault | Add a case that uses this tool in this way |
| `unnoticed` | The fault changed a tool result, and every case still passes | Add a more specific case, or check more in the answer |
| `behavior only` | The agent acted differently, but every answer is still right | Decide if the difference matters |

The strength is `caught / (all faults - faults a person marked as equivalent)`. It is not a probability that the agent is correct.

The last three built-in operators use the values that occur in your cases and tool results. Their list grows when you add cases, so **pass the same list of faults when you compare two suites**, as the example does. Reports identify such a fault by a short hash and never show the value. A short or predictable value can still be guessed from its hash, so treat a report about sensitive cases as sensitive.

## 6. Producing cases

**Inputs come from one of two places.** Either a *domain* you describe (each field and its interesting values, as in category partition), or a list of candidates that a person or a coding assistant wrote. RunProof does not call a model.

```
suggest(subject, active cases, candidates or domain):
  survivors = faults that the active cases do not catch
  pool      = candidates, chosen to be far from each other and from existing cases
  repeat:
    run original and each survivor on: active cases, then the pool
    a candidate exposes a fault if the original's answer is stable
      and the faulty answer differs, or a guarded action succeeds
    a fault counts once for every tool path on which it can be exposed
    pick the candidate that exposes the most remaining faults (greedy)
    run again with only the picked cases, and keep what is confirmed
  return the picked cases as drafts, each with the faults it exposes
```

- **No expected answer is needed to search**, because the original and faulty versions are compared with each other.
- **The answer that the original gave is shown as `observed`, never stored as `expected`.** The reviewer must supply the right answer. If it differs from `observed`, the case just found a bug in the current agent.
- **One fault, several paths.** The same mistake can sit in two branches of an agent. `each_path=False` asks for one case per fault, which needs fewer runs and finds less.
- **The confirmation run matters.** State carries over between cases, so a case can seem useful only because of its neighbours.
- **Faults that no candidate exposes** are listed as unresolved. They may be equivalent, or the domain may be too small.

**Relations** are an optional second source. You state a rule such as "a different spelling of the city must not change the price". RunProof reports pairs that break it as questions for a person.

**Gaps from real use.** From traces alone, RunProof lists behavior seen in real runs that no active case shows: a tool, a step from one tool to another, a tool failure, or a run that ended with an error. It gives a run ID, not content.

## 7. Keeping cases healthy

| Finding | Rule | Kind |
|---|---|---|
| `broken` | Fails in every baseline run | Breaking |
| `flaky` | Passes and fails on the same version | Breaking |
| `drifted` | Still passes, but the agent's tool behavior differs from the approved one | Stale |
| `edited` | Inputs or expected answer changed after the review | Stale |
| `overdue` | The review is older than the limit | Stale |
| `not_run` | An active case has no result | Missing |
| `unregistered` | A run names a case that the register does not list | Missing |
| `untested_tool`, `unprobed_guard` | A declared tool or guard has no case | Missing |
| `gap` | Real use shows behavior that no case covers | Missing |
| `redundant` | Another case catches the same faults and shows the same behavior | Redundant |

A case is never called redundant if it came from an incident or if it probes a guard. RunProof never edits or removes a case because of a finding.

**In `runproof compare --cases FILE`**, every active case must have an evaluated result on both sides. With `--base-cases OLD`, a case that disappeared without being retired, or changed without a new review, is also reported. Either one gives `INSUFFICIENT EVIDENCE`, not `PASS`.

## 8. Ordering cases

| Goal | Method | Why |
|---|---|---|
| `failures`: find a regression early | Take the case that catches the most faults not yet caught, plus its past failure rate. Start over when all are caught. Break ties by new behavior, then by distance from the cases already chosen | Additional greedy selection on fault data. Difficulty judged by a model did best in the literature, but RunProof does not call models |
| `estimate`: predict the pass rate from a part | Group cases by their input categories and take one from each group in turn | Category Partition had the lowest error on five of ten agent benchmarks |

An ordered part of the suite is for quick feedback. **It never replaces the full suite as a merge gate**, and `compare --cases` enforces that.

## 9. Evaluation plan, fixed in advance

### 9.1 Round 1

**Question:** does this find faults that ordinary cases miss, and more than simpler methods with the same number of cases?

- **Agents:** four scripted agents with different tools: order support, refunds with a permission limit, travel booking, and helpdesk triage. Then one agent on a real local model.
- **Held-out faults:** written into each agent's own code from the published fault taxonomies, before the generator existed. They are not the injected operators. A fault that no input in the whole domain can expose is excluded.
- **Oracle:** a separate specification of the right answer, not the agent.
- **Start:** a small smoke suite of simple cases, as the ASE 2026 study describes.
- **Methods, each adding the same number of cases:** random, diverse (adaptive random), coverage-guided, and fault-guided (this design). 30 seeds.

| | Hypothesis | Rejected if |
|---|---|---|
| H1 | Fault-guided cases detect more held-out faults than random ones | The 95% interval of the paired difference includes 0 |
| H2 | They also beat diverse and coverage-guided cases | The same, for either |
| H3 | A higher strength goes with more held-out faults detected | The rank correlation is not positive |
| H4 | Ordering by faults finds held-out faults earlier than random order (APFD) | The interval includes 0 |
| H5 | With a noisy agent, repeats lower the rate of false catches | No decrease from 1 to 5 repeats |
| H6 | The health check finds planted problems without flagging healthy cases | Recall or precision below 0.95 |

**Known weakness of this plan.** I wrote the operators, the agents and the held-out faults. That can favor the method. The live model run and the published limits in section 11 are there for that reason. Results are reported even when a hypothesis fails.

### 9.2 Round 2, a confirmation on new agents

Round 1 rejected H4, supported H3 only in name, and showed that the injected faults were too narrow (section 10.1). I then changed the method, so the four agents of round 1 became **development data**. Numbers on them no longer count as evidence.

This plan was written after the change and before the new method was run on the new agents:

- **Agents:** four new ones: insurance claims, meeting rooms, restocking and access requests. Each has a separate specification, and agrees with it on every input of its domain.
- **Held-out faults:** nobody chose them. Every classic source mutation of each agent is used: a relational or logical operator, a condition, a number, an arithmetic operator, or a deleted statement. That gives 188 faults, after leaving out the 2 that no input can expose.
- **Hypotheses:** H1 to H6 as above, with 30 seeds, plus one more method in the comparison: `tools_only`, which is the round 1 method filled up with random cases.
- **Two corrections to the measurement:** all suites of one agent are scored on the same list of injected faults, and H3 is judged on the average correlation within one agent, because pooling agents of different difficulty can create or hide a correlation.
- **One run.** The method, the agents and the runner were frozen by checksum first. Whatever comes out is reported.

### 9.3 Round 3, one agent on a real local model

A refund agent runs on `qwen3-coder:30b` with greedy decoding and a fixed seed, so each conversation gives one answer. The prompt and the model were chosen by looking only at how often the plain agent is right (45 of 54 inputs), before the method was run on it.

- **Changes to detect:** eight changes that a team could make: each of the six policy rules removed from the prompt, a smaller model, and another model. A change counts as harmful if an input that was answered correctly is now answered wrongly.
- **Comparison:** three smoke cases plus the suggested cases, against 1,000 random and 200 diverse choices of the same size.
- **Reported:** harmful changes detected, how often a random choice does at least as well, the number of model calls, and whether the search shows inputs that the plain agent already gets wrong.
- One agent and eight changes cannot prove a general effect. This round is a check that the method runs on a real model, and what it costs.

## 10. Results

Measured on 28 December 2026 with Python 3.12 on Linux. The raw results are in [devtools/suite_lab](../devtools/suite_lab) as `round1.json`, `round2.json` and `round3.json`. Intervals are 95% bootstrap intervals over 30 seeds. They show the effect of random choices, **not** how results vary between agents.

### 10.1 Round 1: useful, but one hypothesis failed

The first version injected faults in tools only.

| Method | Held-out faults detected (34) |
|---|---|
| Random | 36.1% |
| Coverage-guided | 39.9% |
| Diverse | 47.4% |
| Fault-guided, first version | 52.9% |

- **H4 failed.** Ordering by faults was no better than random order (APFD 0.646 against 0.649) and worse than ordering by distance alone (0.677).
- **H3 passed only in name.** The correlation between strength and real detection was 0.06, which is no useful relation.
- H1, H2, H5 and H6 held. For one agent, order support, the method was slightly *worse* than random.

**Why.** The suggested suites had a strength of up to 95% and still missed half of the faults. The missed ones were wrong decisions, such as an ignored condition or a limit that is off by one. Tool faults cannot imitate those. I added the three decision operators and the rule about tool paths. The first version cannot be run again from the current code, but `tools_only` below is close to it.

### 10.2 Round 2: confirmed on new agents

`python -m devtools.suite_lab --set confirmation --seeds 30` takes about 20 seconds.

| Method | Claims | Rooms | Restock | Access | **All 188 faults** |
|---|---|---|---|---|---|
| Smoke suite only | 44.0% | 48.0% | 52.9% | 18.5% | 39.4% |
| Random | 75.9% | 78.3% | 91.6% | 73.2% | 78.6% |
| Coverage-guided | 77.0% | 86.3% | 92.6% | 74.8% | 81.7% |
| `tools_only` | 80.9% | 86.1% | 92.3% | 73.8% | 82.3% |
| Diverse | 81.1% | 81.9% | 91.6% | 81.5% | 83.3% |
| **Fault-guided** | **95.9%** | **94.1%** | **96.4%** | **83.3%** | **91.9%** |

| | Result | Verdict |
|---|---|---|
| H1 | 13.3 points more than random (11.8 to 15.0) | Supported |
| H2 | 8.6 points more than diverse (7.3 to 9.8), 10.2 more than coverage-guided (9.0 to 11.5) | Supported overall. **Not for the access agent alone:** 1.9 points more than diverse (-0.7 to 4.5) |
| H3 | Average correlation within an agent 0.56, from 0.28 to 0.86 | Supported, moderate |
| H4 | APFD 0.834 against 0.774 for random order, a gain of 0.060 (0.055 to 0.064). Distance alone gives 0.788 | Supported |
| H5 | False catches fall in all noise levels (table below) | Supported |
| H6 | All 2,541 planted problems found, and no finding on 339 healthy cases | Supported, on problems planted to fit the rules |

The decision faults and paths explain most of the gain: 9.6 points more than `tools_only` (8.3 to 10.9).

**How many repeats?** Here an agent answers wrongly at random, and a fault that changes nothing is injected. Any catch is false.

| Agent wrong at random | 1 repeat | 3 repeats | 5 repeats |
|---|---|---|---|
| 2% of answers | 27.7% false catches | 1.7% | 0.0% |
| 5% | 51.3% | 10.0% | 0.7% |
| 10% | 75.7% | 35.0% | 10.0% |

A single run of an unreliable agent says almost nothing. Use at least five repeats if your agent changes its answer now and then, and first fix one that is wrong 10% of the time.

### 10.3 Round 3: a real local model

`python -m devtools.suite_lab.live` took 12 minutes on one NVIDIA GB10 GPU with `qwen3-coder:30b`, `qwen2.5:7b` and `llama3.1:8b`.

| | Harmful changes detected (8) |
|---|---|
| Three smoke cases | 1 |
| Smoke and 12 random cases, average | 6.3 |
| Smoke and 12 diverse cases, average | 6.2 |
| Smoke and 12 suggested cases | **8** |

- **This is not proof.** 17% of the random choices also detected all eight.
- The suggested cases include two inputs that the plain agent gets wrong: it answered `REFUNDED` where a person must decide, and `ESCALATED` where the policy says no. Only the review shows that.
- **Cost.** The search asked for 9,058 model replies. Only 828 had to be computed, because a conversation that was seen before was not sent again. RunProof does not do this for you, and with sampling turned on it would not be valid.

## 11. Limits

- **I wrote the agents, the operators and most of the lab.** The round 2 faults are mechanical, which removes my choice of faults, but not my choice of agents. The scripted agents are small. Independent replication on production agents is missing.
- **Four agents are few.** The size of the advantage differed from 5 to 20 points against random. Expect yours to differ too.
- **The domain decides what can be found.** An input that nobody listed is never suggested. Free text needs a list of candidates, written by a person or an assistant.
- **It is expensive with a paid model.** A search in round 2 ran the agent about 7,000 to 8,600 times. Use a scripted or local model, pass a short list with `mutants=`, reduce `pool_size`, or use `each_path=False`.
- **A fault that no case catches may be harmless.** RunProof cannot decide this. A person marks it as equivalent.
- **The strength is not a probability of being correct.** It is moderately related to real detection, and only for an agent whose behavior you already trust.
- **Prompts, models and handoffs are not changed automatically.** Use `custom` faults for them.
- **Only synchronous agents** that receive their tools as functions can be measured. The file-based commands work with every recorded run.
- **State matters.** The cases run in order in one session, so a case can depend on the ones before it.
- **The register can be edited by hand,** including the digest. It makes a silent change visible in a review and does not stop somebody who has permission to merge.
- **Several sources are preprints** (section 2). The numbers quoted from them may change.
