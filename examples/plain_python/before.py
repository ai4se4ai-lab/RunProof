"""A small application before instrumentation."""

ORDERS = {"A1": "delivered", "B2": "in transit"}


def lookup(order_id: str) -> str:
    return ORDERS.get(order_id, "unknown")


def write_reply(status: str) -> dict:
    """Stand-in for a model call. Real providers return token usage with the text."""
    return {"text": f"Status is {status}", "input_tokens": 40 + len(status), "output_tokens": 4}


def answer(order_id: str) -> str:
    status = lookup(order_id)
    if status != "unknown":
        status = lookup(order_id)  # someone added a second "just to be safe" read
    return write_reply(status)["text"]


if __name__ == "__main__":
    for case_id, order_id in (("case-001", "A1"), ("case-002", "B2"), ("case-003", "C3")):
        print(case_id, answer(order_id))
