"""A cheaper candidate that breaks one case, compared with the library API.

python examples/failing_comparison.py
"""

from runproof import GatePolicy, MemorySink, RunProof, analyze, compare


def record(variant: str, lookups: int, broken: str | None = None):
    sink = MemorySink()
    with RunProof(project="library-example", sink=sink) as client:
        for number in range(1, 6):
            case_id = f"case-{number:03d}"
            with client.run(case_id=case_id, variant=variant) as run:
                for _ in range(lookups):
                    with run.tool("lookup", read_only=True, operation_key=case_id):
                        pass
                with run.model("example-model") as call:
                    call.usage(input_tokens=100 * lookups, output_tokens=20, source="synthetic")
                    call.charge(f"0.00{lookups}", "USD")
                run.evaluate(passed=case_id != broken)
    return sink.runs


baseline, candidate = record("baseline", 2), record("candidate", 1, broken="case-004")

top = analyze(baseline).findings[0]
print(top.rule_id, top.summary)

result = compare(baseline, candidate, policy=GatePolicy(require_complete=True, max_new_failures=0))
cost = result.metric("cost")
print("cost per run set:", cost.baseline, "->", cost.candidate, cost.unit, "delta", cost.delta)
print("decision:", result.decision, "exit code:", result.exit_code)
print("newly failing:", ", ".join(r.key.case_id for r in result.quality.regressions))
