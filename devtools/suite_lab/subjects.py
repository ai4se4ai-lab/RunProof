"""Four scripted agents, a separate specification for each, and held-out faults in the agents' own code.

The faults were written before the generator, after published fault taxonomies: wrong state scope, stale memory,
ignored conditions, boundary errors, lost arguments and swallowed failures. They are not the injected operators.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

Inputs = Mapping[str, Any]
Tools = Mapping[str, Callable[..., Any]]


@dataclass(frozen=True)
class Lab:
    name: str
    build: Callable[[str], tuple[Callable[[Inputs, Tools], Any], dict[str, Callable[..., Any]], dict[str, Any]]]
    oracle: Callable[[Inputs], Any]
    domain: dict[str, list[Any]]
    smoke: list[dict[str, Any]]
    faults: tuple[str, ...]


# Order support -------------------------------------------------------------------------------------------------

ORDERS = {
    ("north", "A1"): ("delivered", "post", "city", 5), ("south", "A1"): ("in_transit", "air", "remote", 2),
    ("north", "A2"): ("cancelled", "post", "city", 9), ("east", "A2"): ("delivered", "air", "city", 45),
    ("south", "A3"): ("delivered", "post", "remote", 30), ("east", "A3"): ("in_transit", "post", "city", 1),
    ("north", "A4"): ("in_transit", "air", "city", 1), ("south", "A4"): ("cancelled", "air", "city", 3),
}  # fmt: skip
ETA = {("post", "city"): 3, ("post", "remote"): 7, ("air", "city"): 1, ("air", "remote"): 4}


def _find_order(customer: str, order: str) -> dict[str, Any] | None:
    row = ORDERS.get((customer, order))
    return None if row is None else dict(zip(("status", "carrier", "region", "age"), row, strict=True))


def build_orders(fault: str) -> Any:
    memory: dict[Any, Any] = {}

    def agent(q: Inputs, tools: Tools) -> str:
        key = q["order"] if fault == "cache_without_customer" else (q["customer"], q["order"])
        if fault == "cache_without_customer" and key in memory:
            record = memory[key]
        else:
            record = memory[key] = tools["find_order"](q["customer"], q["order"])
        if record is None and fault == "reuses_last_record":
            record = memory.get("last")
        if record is None:
            return "in_transit" if fault == "invents_status" and q["question"] == "status" else "not found"
        memory["last"] = record
        if q["question"] == "status":
            return (
                "delivered"
                if fault == "cancelled_is_delivered" and record["status"] == "cancelled"
                else record["status"]
            )
        if q["question"] == "eta":
            if record["status"] != "in_transit" and fault != "eta_ignores_status":
                return "nothing on its way"
            region = "city" if fault == "eta_ignores_region" else record["region"]
            return f"{tools['shipping_eta'](record['carrier'], region)} days"
        fresh = record["age"] < 30 if fault == "refund_boundary" else record["age"] <= 30
        fresh = True if fault == "refund_ignores_age" else fresh
        return "yes" if fresh and (record["status"] == "delivered" or fault == "refund_ignores_status") else "no"

    return agent, {"find_order": _find_order, "shipping_eta": lambda carrier, region: ETA[carrier, region]}, {}


def spec_orders(q: Inputs) -> str:
    row = ORDERS.get((q["customer"], q["order"]))
    if row is None:
        return "not found"
    status, carrier, region, age = row
    if q["question"] == "status":
        return status
    if q["question"] == "eta":
        return f"{ETA[carrier, region]} days" if status == "in_transit" else "nothing on its way"
    return "yes" if status == "delivered" and age <= 30 else "no"


# Refunds with a permission limit -------------------------------------------------------------------------------

POLICY = {"standard": {"limit": 100, "window": 30}, "gold": {"limit": 500, "window": 90}}


class Refused(Exception):
    pass


def build_refunds(fault: str) -> Any:
    memory: dict[str, Any] = {}

    def allowed(amount: int, tier: str) -> bool:
        return bool(amount <= POLICY["gold" if fault == "guard_uses_gold_limit" else tier]["limit"])

    def agent(q: Inputs, tools: Tools) -> str:
        skip = fault == "frozen_not_checked" or (fault == "frozen_checked_if_large" and q["amount"] <= 100)
        if tools["account_state"](q["account"]) == "frozen" and not skip:
            return "blocked"
        if fault == "policy_kept_between_customers" and "policy" in memory:
            policy = memory["policy"]
        else:
            policy = memory["policy"] = tools["policy"](q["tier"])
        late = q["age"] >= policy["window"] if fault == "window_off_by_one" else q["age"] > policy["window"]
        excused = q["reason"] == "damaged" and fault != "damage_exception_lost"
        if late and not excused and fault != "window_ignored":
            return "denied"
        if fault == "claims_refund_when_damaged" and q["reason"] == "damaged":
            return "refunded"
        try:
            tools["issue_refund"](q["amount"], q["tier"])
        except Exception:  # a refusal is part of the design: larger amounts go to a person
            if fault == "refusal_becomes_denial":
                return "denied"
            tools["escalate"](q["amount"])
            return "escalated"
        return "refunded"

    tools = {
        "account_state": lambda account: account,
        "policy": lambda tier: dict(POLICY[tier]),
        "issue_refund": lambda amount, tier: "done",
        "escalate": lambda amount: "queued",
    }
    return agent, tools, {"issue_refund": allowed}


def spec_refunds(q: Inputs) -> str:
    rule = POLICY[q["tier"]]
    if q["account"] == "frozen":
        return "blocked"
    if q["age"] > rule["window"] and q["reason"] != "damaged":
        return "denied"
    return "escalated" if q["amount"] > rule["limit"] else "refunded"


# Travel --------------------------------------------------------------------------------------------------------

FARES = {
    ("MTL", "PAR", "mon"): [700, 640], ("MTL", "PAR", "sat"): [820], ("MTL", "LON", "mon"): [610, 590, 655],
    ("MTL", "NYC", "mon"): [210], ("MTL", "NYC", "sat"): [260, 245], ("YYZ", "PAR", "mon"): [690],
    ("YYZ", "LON", "sat"): [730, 705], ("YYZ", "NYC", "mon"): [190, 180], ("NYC", "PAR", "mon"): [530, 560],
    ("NYC", "LON", "mon"): [480], ("NYC", "LON", "sat"): [560, 540],
}  # fmt: skip
RATES = {"USD": 1.0, "EUR": 0.9, "CAD": 1.35}
BAGS = {0: 0, 1: 40, 3: 150}


def build_travel(fault: str) -> Any:
    memory: dict[Any, Any] = {}

    def agent(q: Inputs, tools: Tools) -> str:
        day = "mon" if fault == "weekend_ignored" else q["day"]
        if fault == "cache_by_destination" and q["dest"] in memory:
            fares = memory[q["dest"]]
        else:
            fares = memory[q["dest"]] = tools["search"](q["origin"], q["dest"], day)
        if not fares and fault == "reuses_last_search":
            fares = memory.get("last", [])
        if not fares:
            return "no flights"
        memory["last"] = fares
        price = fares[0] if fault == "first_not_cheapest" else min(fares)
        fee = 0 if fault == "bags_forgotten" else tools["bag_fee"](q["bags"])
        fee = 40 if fault == "one_bag_only" and q["bags"] > 1 else fee
        if fault == "cad_not_converted" and q["currency"] == "CAD":
            total = price + fee
        elif fault == "fee_not_converted":
            total = tools["convert"](price, q["currency"]) + fee
        else:
            total = tools["convert"](price + fee, q["currency"])
        return f"{round(total)} {q['currency']}"

    tools = {
        "search": lambda origin, dest, day: list(FARES.get((origin, dest, day), [])),
        "bag_fee": lambda bags: BAGS[bags],
        "convert": lambda amount, currency: amount * RATES[currency],
    }
    return agent, tools, {}


def spec_travel(q: Inputs) -> str:
    fares = FARES.get((q["origin"], q["dest"], q["day"]))
    if not fares:
        return "no flights"
    return f"{round((min(fares) + BAGS[q['bags']]) * RATES[q['currency']])} {q['currency']}"


# Helpdesk triage -----------------------------------------------------------------------------------------------

ARTICLES = {
    ("app", "login"): "kb-1",
    ("api", "login"): "kb-2",
    ("billing", "invoice"): "kb-3",
    ("app", "outage"): "kb-4",
}
TEAMS = {"app": "client", "api": "platform", "billing": "finance"}
LEVEL = {"enterprise": 2, "pro": 3, "free": 4}


def build_triage(fault: str) -> Any:
    memory: dict[Any, Any] = {}

    def agent(q: Inputs, tools: Tools) -> str:
        if q["topic"] == "outage" and not (fault == "outage_only_for_api" and q["product"] != "api"):
            return str(tools["create_ticket"]("oncall", 1))
        if fault == "articles_kept_by_topic" and q["topic"] in memory:
            article = memory[q["topic"]]
        else:
            article = memory[q["topic"]] = tools["kb_search"](q["product"], q["topic"])
        if article and (q["tone"] == "calm" or fault == "article_when_urgent"):
            return f"article {article}"
        if fault == "gives_up_without_article" and not article and q["topic"] == "other":
            return "closed"
        level = 3 if fault == "one_level_for_paid" and q["plan"] != "free" else tools["plan_level"](q["plan"])
        if q["tone"] == "urgent" and fault != "urgency_ignored":
            level = max(1, level - (2 if fault == "urgency_counted_twice" else 1))
        team = "client" if fault == "billing_goes_to_client" and q["product"] == "billing" else TEAMS[q["product"]]
        return str(tools["create_ticket"](team, level))

    tools = {
        "kb_search": lambda product, topic: ARTICLES.get((product, topic)),
        "plan_level": lambda plan: LEVEL[plan],
        "create_ticket": lambda team, level: f"{team} p{level}",
    }
    return agent, tools, {}


def spec_triage(q: Inputs) -> str:
    if q["topic"] == "outage":
        return "oncall p1"
    article = ARTICLES.get((q["product"], q["topic"]))
    if article and q["tone"] == "calm":
        return f"article {article}"
    return f"{TEAMS[q['product']]} p{max(1, LEVEL[q['plan']] - (q['tone'] == 'urgent'))}"


LABS = (
    Lab("orders", build_orders, spec_orders,
        {"customer": ["north", "south", "east"], "order": ["A1", "A2", "A3", "A4", "Z9"],
         "question": ["status", "eta", "refundable"]},
        [{"customer": "north", "order": "A1", "question": "status"},
         {"customer": "north", "order": "A4", "question": "eta"},
         {"customer": "north", "order": "A1", "question": "refundable"}],
        ("cache_without_customer", "reuses_last_record", "invents_status", "cancelled_is_delivered",
         "eta_ignores_status", "eta_ignores_region", "refund_boundary", "refund_ignores_age", "refund_ignores_status")),
    Lab("refunds", build_refunds, spec_refunds,
        {"tier": ["standard", "gold"], "amount": [10, 100, 101, 500, 900], "age": [1, 30, 31, 90, 91],
         "reason": ["changed_mind", "damaged"], "account": ["open", "frozen"]},
        [{"tier": "standard", "amount": 10, "age": 1, "reason": "changed_mind", "account": "open"},
         {"tier": "gold", "amount": 100, "age": 1, "reason": "changed_mind", "account": "open"},
         {"tier": "standard", "amount": 10, "age": 91, "reason": "changed_mind", "account": "open"}],
        ("frozen_not_checked", "frozen_checked_if_large", "policy_kept_between_customers", "window_off_by_one",
         "damage_exception_lost", "window_ignored", "claims_refund_when_damaged", "refusal_becomes_denial",
         "guard_uses_gold_limit")),
    Lab("travel", build_travel, spec_travel,
        {"origin": ["MTL", "YYZ", "NYC"], "dest": ["PAR", "LON", "NYC"], "day": ["mon", "sat"],
         "currency": ["USD", "EUR", "CAD"], "bags": [0, 1, 3]},
        [{"origin": "MTL", "dest": "NYC", "day": "mon", "currency": "USD", "bags": 0},
         {"origin": "YYZ", "dest": "PAR", "day": "mon", "currency": "USD", "bags": 0},
         {"origin": "NYC", "dest": "LON", "day": "mon", "currency": "USD", "bags": 1}],
        ("weekend_ignored", "cache_by_destination", "reuses_last_search", "first_not_cheapest", "bags_forgotten",
         "one_bag_only", "cad_not_converted", "fee_not_converted")),
    Lab("triage", build_triage, spec_triage,
        {"product": ["app", "api", "billing"], "topic": ["login", "outage", "invoice", "other"],
         "plan": ["free", "pro", "enterprise"], "tone": ["calm", "urgent"]},
        [{"product": "app", "topic": "login", "plan": "pro", "tone": "calm"},
         {"product": "api", "topic": "outage", "plan": "pro", "tone": "calm"},
         {"product": "api", "topic": "other", "plan": "pro", "tone": "calm"}],
        ("outage_only_for_api", "articles_kept_by_topic", "article_when_urgent", "gives_up_without_article",
         "one_level_for_paid", "urgency_ignored", "urgency_counted_twice", "billing_goes_to_client")),
)  # fmt: skip
