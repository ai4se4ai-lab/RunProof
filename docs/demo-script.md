# 90-second demo

Everything shown is synthetic. Say so at the start. Prepare a clean directory with RunProof installed.

| Time | Do | Say |
|---|---|---|
| 0:00 | Show a terminal | "This agent answers 20 support questions. I want it cheaper, without breaking answers." |
| 0:10 | `runproof demo` | "Synthetic data, no account, no key." |
| 0:20 | Point at the finding | "It looks up the same order twice in every run." |
| 0:30 | Point at the diff | "The change reuses the first lookup and sends the record once." |
| 0:40 | Point at the table | "20 of 20 still correct. Half the lookups. Estimated cost down 22.22%." |
| 0:55 | Run the comparison below, then `echo $?` | "This shortcut is just as cheap, and two answers are wrong. Exit code 1." |
| 1:10 | `runproof policy init --dry-run` | "This file and one command make it a pull request check." |
| 1:25 | Stop | "Next, record your own agent with one decorator." |

```bash
runproof compare runproof-demo/baseline.jsonl runproof-demo/shortcut.jsonl --require-complete --max-new-failures 0
```

With an assistant, ask "Show me RunProof", then "Show me the regression example".
