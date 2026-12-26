"""The same application with RunProof. Compare it with before.py.

python examples/plain_python/after.py
runproof report --project plain-python
"""

from runproof import RunProof, current_run

ORDERS = {"A1": "delivered", "B2": "in transit"}
EXPECTED = {"A1": "Status is delivered", "B2": "Status is in transit", "C3": "Status is unknown"}


def lookup(order_id: str) -> str:
    with current_run().tool("lookup", read_only=True, operation_key=order_id):
        return ORDERS.get(order_id, "unknown")


def write_reply(status: str) -> dict:
    """Stand-in for a model call. Real providers return token usage with the text."""
    with current_run().model("example-model") as call:
        reply = {"text": f"Status is {status}", "input_tokens": 40 + len(status), "output_tokens": 4}
        call.usage(input_tokens=reply["input_tokens"], output_tokens=reply["output_tokens"], source="synthetic")
    return reply


def answer(order_id: str) -> str:
    status = lookup(order_id)
    if status != "unknown":
        status = lookup(order_id)  # someone added a second "just to be safe" read
    return write_reply(status)["text"]


if __name__ == "__main__":
    with RunProof(project="plain-python") as client:
        for case_id, order_id in (("case-001", "A1"), ("case-002", "B2"), ("case-003", "C3")):
            with client.run(name="answer", case_id=case_id, variant="baseline") as run:
                reply = answer(order_id)
                run.evaluate(passed=reply == EXPECTED[order_id])
            print(case_id, reply)
