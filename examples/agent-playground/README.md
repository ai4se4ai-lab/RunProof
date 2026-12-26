# Agent playground

A small shipping-quote agent with three versions. It runs offline with a scripted model, so token counts and prices are simulated.

```bash
cd examples/agent-playground
python app.py baseline
python app.py candidate
python app.py shortcut
```

```text
baseline: 12 of 12 quotes correct, traces in .runproof/shipping-baseline.jsonl
candidate: 12 of 12 quotes correct, traces in .runproof/shipping-candidate.jsonl
shortcut: 10 of 12 quotes correct, traces in .runproof/shipping-shortcut.jsonl
```

**1. Find the waste.** The baseline looks up every parcel twice.

```bash
runproof report --input .runproof/shipping-baseline.jsonl
```

**2. Check the fix.** The candidate looks up each parcel once. It passes and costs 20.69% less.

```bash
runproof compare .runproof/shipping-baseline.jsonl .runproof/shipping-candidate.jsonl --policy runproof-policy.json
```

**3. Catch the wrong fix.** The shortcut costs the same as the candidate and makes even fewer lookups, but two quotes are wrong. The command exits with 1 and names `quote-06` and `quote-09`.

```bash
runproof compare .runproof/shipping-baseline.jsonl .runproof/shipping-shortcut.jsonl --policy runproof-policy.json
```

Why these two? Parcel numbers are unique per customer only, and the shortcut's cache leaves out the customer. Look at `quote` in [app.py](app.py).

**4. Ask your assistant.** Register RunProof for this directory, restart the assistant, and ask "Compare my baseline agent with the shortcut version. Did it break anything?"

```bash
runproof agent setup --host claude-code --apply
```

The assistant sees references such as `case-1a2b3c4d` instead of your case names. The command in step 3 shows the names.

Undo it with `runproof agent remove --host claude-code --apply`.
