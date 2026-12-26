"""Synthetic orders, cases, expected answers and token blocks."""

from __future__ import annotations

from dataclasses import dataclass

DATASET_VERSION = "support-cases-v1"
ORACLE_VERSION = "support-oracle-v1"
MODEL = "fixture-model"
PROVIDER = "fixture"

CONTEXT_UNITS = 80
QUESTION_UNITS = 40
ANSWER_UNITS = 40

# Two tenants share five order numbers. Two of those have a different status per tenant.
ORDERS: dict[tuple[str, str], str] = {
    ("north", "A-1001"): "delivered",
    ("north", "A-1002"): "cancelled",
    ("north", "A-1003"): "in_transit",
    ("north", "A-1004"): "delivered",
    ("north", "A-1005"): "in_transit",
    ("north", "N-2001"): "delivered",
    ("north", "N-2002"): "cancelled",
    ("north", "N-2003"): "in_transit",
    ("south", "A-1001"): "in_transit",
    ("south", "A-1003"): "in_transit",
    ("south", "A-1004"): "delivered",
    ("south", "A-1005"): "in_transit",
    ("south", "S-3001"): "delivered",
    ("south", "S-3002"): "cancelled",
    ("south", "S-3003"): "in_transit",
}


@dataclass(frozen=True, slots=True)
class Case:
    case_id: str
    tenant: str
    order_id: str
    expected_status: str


def _cases() -> tuple[Case, ...]:
    # Expected answers are written out by hand. They are not read from ORDERS.
    rows = (
        ("north", "A-1001", "delivered"),
        ("north", "A-1002", "cancelled"),
        ("north", "A-1003", "in_transit"),
        ("north", "A-1004", "delivered"),
        ("north", "A-1005", "in_transit"),
        ("north", "N-2001", "delivered"),
        ("north", "N-2002", "cancelled"),
        ("north", "N-2003", "in_transit"),
        ("north", "N-9001", "not_found"),
        ("north", "N-9002", "not_found"),
        ("south", "A-1001", "in_transit"),
        ("south", "A-1002", "not_found"),
        ("south", "A-1003", "in_transit"),
        ("south", "A-1004", "delivered"),
        ("south", "A-1005", "in_transit"),
        ("south", "S-3001", "delivered"),
        ("south", "S-3002", "cancelled"),
        ("south", "S-3003", "in_transit"),
        ("south", "S-9001", "not_found"),
        ("south", "S-9002", "not_found"),
    )
    return tuple(Case(f"case-{i:03d}", *row) for i, row in enumerate(rows, start=1))


CASES = _cases()

PRICES = {
    "schema_version": "1.0",
    "table_id": "runproof-synthetic-fixture",
    "currency": "USD",
    "effective_date": "2025-01-01",
    "unit": "per_million_tokens",
    "synthetic": True,
    "rates": [{"provider": PROVIDER, "model": MODEL, "input": "2", "output": "8"}],
}


def count_units(text: str) -> int:
    """The synthetic token counter: one unit per whitespace-separated word."""
    return len(text.split())


def fixed_block(text: str, units: int) -> str:
    """Pad text to an exact number of synthetic units."""
    words = text.split()
    if len(words) > units:
        raise ValueError("the text does not fit in the block")
    return " ".join(words + ["."] * (units - len(words)))


def lookup_order(tenant: str, order_id: str) -> str:
    """In-memory, read-only lookup. A missing order is a successful lookup with an explicit result."""
    return ORDERS.get((tenant, order_id), "not_found")


def context_block(tenant: str, order_id: str, status: str) -> str:
    return fixed_block(f"record: tenant={tenant} order={order_id} status={status}", CONTEXT_UNITS)


def question_block(tenant: str, order_id: str) -> str:
    return fixed_block(f"question: report the status of order {order_id} for tenant {tenant}", QUESTION_UNITS)


def fake_model(prompt: list[str]) -> str:
    """Repeat the fields of the first record in the prompt. Deterministic and offline."""
    record = next(block for block in prompt if block.startswith("record:"))
    fields = [word for word in record.split() if "=" in word]
    return fixed_block(" ".join(fields), ANSWER_UNITS)


def check_answer(case: Case, answer: str) -> bool:
    """Independent oracle: tenant, order and status must all match the hand-written expectation."""
    fields = dict(word.split("=", 1) for word in answer.split() if "=" in word)
    return fields == {"tenant": case.tenant, "order": case.order_id, "status": case.expected_status}
