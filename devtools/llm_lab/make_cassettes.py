"""Turn transcripts of live runs into replay recordings: python -m devtools.llm_lab.make_cassettes RUN_ID [CASE ...]

A recording keeps the model's visible replies and counters. Tool results are left out, because replay asks the
current tools again. Handles are already replaced by aliases, and reasoning text was never saved.
"""

from __future__ import annotations

import json
import sys

from .__main__ import CASSETTES, ROOT


def main(run_id: str, *only: str, seed: int = 11) -> int:
    folder = ROOT / ".runproof-lab/live" / run_id
    rows = {r["key"]: r for r in map(json.loads, (folder / "progress.jsonl").read_text().splitlines())}
    CASSETTES.mkdir(exist_ok=True)
    written = 0
    for key, row in rows.items():
        if row["seed"] != seed or (only and row["case_id"] not in only):
            continue
        tape = json.loads((folder / "transcripts" / f"{key}.json").read_text(encoding="utf-8"))
        kept = {k: tape[k] for k in ("case_id", "condition", "tool_mode", "stop", "replies")}
        kept |= {"seed": seed, "origin": f"live, {row['profile']}", "expected_first_failed": row["first_failed"]}
        name = f"{row['profile']}-{tape['tool_mode']}-{tape['condition']}-{row['case_id']}.json"
        (CASSETTES / name).write_text(json.dumps(kept, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        written += 1
    print(f"{written} recordings written")
    return 0 if written else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
