"""Find the missing cases of a small refund agent, review them, and use them to stop a regression."""

from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from runproof import GatePolicy, RunProof, compare, current_run
from runproof.suite import (
    Case,
    GuardRefused,
    Register,
    Session,
    Subject,
    decision_mutants,
    default_mutants,
    measure,
    order_cases,
    sample_domain,
    suggest,
)

ORDERS = {"A1": {"days": 5, "price": 40}, "A2": {"days": 45, "price": 40}, "A3": {"days": 30, "price": 40},
          "A4": {"days": 5, "price": 300}}  # fmt: skip


# 1. The agent. A model would choose the steps in a real one. LIMIT is a permission check outside the agent.
def make_agent(cheaper=False):
    def agent(inputs, tools):
        order = tools["find_order"](inputs["order"])
        if order is None:
            return "not found"
        if order["days"] >= 30 and inputs["reason"] != "damaged" and not cheaper:
            return "denied"
        try:
            tools["issue_refund"](order["price"])
        except GuardRefused:
            return "escalated"
        return "refunded"

    return agent


def session(cheaper=False):
    tools = {"find_order": lambda order: ORDERS.get(order), "issue_refund": lambda amount: "paid"}
    return Session(make_agent(cheaper), tools, guards={"issue_refund": lambda amount: amount <= 100})


# 2. The suite today: one easy case.
start = Register(tools=("find_order", "issue_refund"), guarded=("issue_refund",)).add(
    Case("easy-001", {"order": "A1", "reason": "too small"})
)
register = start.approve("easy-001", by="reviewer-1", on=date(2026, 12, 28), expected="refunded")
subject = Subject(session)

# 3. Ask which inputs would expose the faults that this case misses.
domain = {"order": ["A1", "A2", "A3", "A4", "Z9"], "reason": ["too small", "damaged"]}
every_input = [Case(f"input-{i}", row) for i, row in enumerate(sample_domain(domain, 100))]
faults = [*default_mutants(subject), *decision_mutants(subject, every_input)]  # one list for before and after
found = suggest(subject, register.active, domain=domain, mutants=faults, prefix="refund")
print(f"Before: {found.before.caught} of {len(found.before.mutants)} injected faults caught")
for draft in found.drafts:
    print(f"  {draft.case.case_id} {dict(draft.case.inputs)} -> agent says {draft.observed!r}")

# 4. A person decides the right answer from the policy: refunds up to and including day 30, up to 100.
policy = {("A2", "too small"): "denied", ("A3", "too small"): "refunded", ("A4", "too small"): "escalated"}
for draft in found.drafts:
    case = draft.case
    default = (
        "not found" if case.inputs["order"] == "Z9" else "escalated" if case.inputs["order"] == "A4" else "refunded"
    )
    right = policy.get((case.inputs["order"], case.inputs["reason"]), default)
    if right != draft.observed:
        print(f"Review: {case.case_id} should be {right!r}. The current agent has a bug.")
    register = register.add(case).approve(case.case_id, by="reviewer-1", on=date(2026, 12, 28), expected=right)

strength = measure(subject, register.active, mutants=faults)
print(f"After: {strength.caught} of {len(strength.mutants)} injected faults caught by {len(register.active)} cases")
print(f"No input exposes {len(found.unresolved)} of the faults. A person decides if they matter.")
print("Run first:", ", ".join(order_cases(register.active, goal="failures", strength=strength)[:3]))


# 5. Record both versions with the usual RunProof calls, and compare them. Each recording gets a new file.
folder = TemporaryDirectory()


def record(variant, cases, cheaper=False):
    path = Path(folder.name) / f"{variant}-{len(list(Path(folder.name).iterdir()))}.jsonl"
    with RunProof(project="refunds", path=path) as client:
        for case in cases:
            with client.run(case_id=case.case_id, variant=variant) as run:
                parts = session(cheaper)

                def find_order(order, parts=parts):
                    with current_run().tool("find_order", read_only=True, operation_key=order):
                        return parts.tools["find_order"](order)

                def issue_refund(amount, parts=parts):
                    if not parts.guards["issue_refund"](amount):
                        raise GuardRefused
                    with current_run().tool("issue_refund"):
                        return parts.tools["issue_refund"](amount)

                answer = parts.agent(case.inputs, {"find_order": find_order, "issue_refund": issue_refund})
                run.evaluate(passed=answer == case.expected)
    return path


gate = GatePolicy(require_complete=True, max_new_failures=0)
for cases in (register.active[:1], register.active):
    result = compare(record("current", cases), record("cheaper", cases, cheaper=True), policy=gate)
    print(f"Cheaper agent with {len(cases)} case(s): {result.decision}")

# 6. Leaving the inconvenient cases out does not help, because the register knows about them.
easy = register.active[:1]
result = compare(record("current", easy), record("cheaper", easy, cheaper=True), policy=gate, cases=register)
print(f"Cheaper agent, new cases left out: {result.decision}")
folder.cleanup()
