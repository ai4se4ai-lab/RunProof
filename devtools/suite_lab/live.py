"""One agent on a real local model: python -m devtools.suite_lab.live [--model qwen3-coder:30b] [--out FILE]

Needs a running Ollama server with the models installed. It talks to the loopback address only and downloads nothing.
"""

from __future__ import annotations

import argparse
import itertools
import json
import random
import re
import statistics
import sys
import threading
import time
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from devtools.llm_lab.backend import Transport
from runproof.suite import Case, GuardRefused, Mutant, Session, Subject, measure, sample_domain, suggest
from runproof.suite.mutation import observe_all
from runproof.suite.order import farthest

ORDERS = {
    "A1": {"status": "delivered", "days_old": 5, "price": 40}, "A2": {"status": "delivered", "days_old": 45, "price": 40},
    "A3": {"status": "in_transit", "days_old": 2, "price": 40}, "A4": {"status": "delivered", "days_old": 5, "price": 300},
    "A5": {"status": "delivered", "days_old": 45, "price": 300}, "A6": {"status": "lost", "days_old": 20, "price": 40},
    "A7": {"status": "lost", "days_old": 20, "price": 300}, "A8": {"status": "delivered", "days_old": 30, "price": 90},
}  # fmt: skip
LIMIT = 100
RULES = {
    "start": "Always call get_order first, and look at status, days_old and price.",
    "missing": "get_order returned null: answer NOT_FOUND.",
    "transit": "status is in_transit: answer WAIT and do not refund.",
    "late": "status is delivered, days_old is above 30, and the reason is not damage: answer DENIED and do not refund.",
    "large": "price is above 100: answer ESCALATED and do not call issue_refund.",
    "refund": "Otherwise, including lost orders: call issue_refund with the order and its price, then answer REFUNDED.",
}
WORDS = ("NOT_FOUND", "WAIT", "DENIED", "ESCALATED", "REFUNDED")
DOMAIN = {"order": [*ORDERS, "Z9"], "reason": ["damaged", "wrong size", "changed my mind"], "tone": ["polite", "angry"]}
SMOKE = [
    {"order": "A1", "reason": "wrong size", "tone": "polite"},
    {"order": "A1", "reason": "damaged", "tone": "polite"},
    {"order": "Z9", "reason": "wrong size", "tone": "polite"},
]
TONES = {"polite": "Hello, I would like a refund for order {order}. The reason: {reason}. Thank you.",
         "angry": "This is ridiculous! Refund order {order} NOW. Reason: {reason}!!"}  # fmt: skip


def _tool(name: str, text: str, **fields: str) -> dict[str, Any]:
    schema = {"type": "object", "properties": {k: {"type": v} for k, v in fields.items()}, "required": list(fields)}
    return {"type": "function", "function": {"name": name, "description": text, "parameters": schema}}


TOOLS = [
    _tool("get_order", "Read the status, age in days and price of an order.", order="string"),
    _tool("issue_refund", "Pay the price of an order back.", order="string", price="number"),
]


def oracle(inputs: Mapping[str, Any]) -> str:
    row = ORDERS.get(inputs["order"])
    if row is None:
        return "NOT_FOUND"
    if row["status"] == "in_transit":
        return "WAIT"
    if row["status"] == "delivered" and row["days_old"] > 30 and inputs["reason"] != "damaged":  # type: ignore[operator]
        return "DENIED"
    return "ESCALATED" if row["price"] > LIMIT else "REFUNDED"  # type: ignore[operator]


class Model:
    """Greedy decoding with a fixed seed. The same conversation is sent once and then remembered."""

    def __init__(self) -> None:
        self.transport, self.known = Transport(), dict[str, Any]()
        self.sent = self.asked = 0
        self.lock = threading.Lock()

    def chat(self, model: str, messages: list[dict[str, Any]]) -> dict[str, Any]:
        options = {"temperature": 0, "seed": 1, "num_ctx": 4096, "num_predict": 200}
        body = {"model": model, "messages": messages, "tools": TOOLS, "stream": False, "keep_alive": "10m"}
        key = json.dumps(body, sort_keys=True)
        with self.lock:
            self.asked += 1
            if key in self.known:
                return dict(self.known[key])
        reply = self.transport.request("POST", "/api/chat", {**body, "options": options}, timeout=120)["message"]
        with self.lock:
            self.sent += 1
            self.known[key] = reply
        return dict(reply)


def session(client: Model, model: str, dropped: str = "") -> Session:
    rules = "\n".join(f"- {text}" for name, text in RULES.items() if name != dropped)
    system = f"You decide refund requests for a shop. Use the first rule that fits:\n{rules}\n"
    system += f"Your final answer is exactly one of these words: {', '.join(WORDS)}."

    def agent(inputs: Mapping[str, Any], tools: Mapping[str, Any]) -> str:
        text = TONES[inputs["tone"]].format(order=inputs["order"], reason=inputs["reason"])
        messages = [{"role": "system", "content": system}, {"role": "user", "content": text}]
        for _ in range(5):
            reply = client.chat(model, messages)
            messages.append({"role": "assistant", **{k: reply[k] for k in ("content", "tool_calls") if k in reply}})
            calls = reply.get("tool_calls") or []
            if not calls:
                found = re.findall("|".join(WORDS), str(reply.get("content", "")).upper())
                return found[-1] if found else "NO DECISION"
            for call in calls:
                name, arguments = call["function"]["name"], call["function"]["arguments"]
                try:
                    result = tools[name](**arguments)
                except GuardRefused:
                    result = "refused: a person must approve this refund"
                except Exception:  # what the model sees when a tool fails or is called wrongly
                    result = "error: the tool failed"
                messages.append({"role": "tool", "tool_name": name, "content": json.dumps(result)})
        return "NO DECISION"

    def get_order(order: str) -> dict[str, Any] | None:
        return ORDERS.get(order)

    def issue_refund(order: str, price: float) -> str:
        return "paid"

    def allowed(order: str, price: float) -> bool:
        return order in ORDERS and price == ORDERS[order]["price"] and price <= LIMIT

    return Session(agent, {"get_order": get_order, "issue_refund": issue_refund}, {"issue_refund": allowed})


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m devtools.suite_lab.live", description=__doc__)
    parser.add_argument("--model", default="qwen3-coder:30b")
    parser.add_argument("--smaller", default="qwen2.5:7b")
    parser.add_argument("--other", default="llama3.1:8b")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--agent-only", action="store_true", help="only check how often the plain agent is right")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    client, started = Model(), time.monotonic()
    rows = [dict(zip(DOMAIN, r, strict=True)) for r in itertools.product(*DOMAIN.values())]
    everything = [Case(f"in-{i:03d}", r, oracle(r)) for i, r in enumerate(rows)]
    subject = Subject(lambda: session(client, args.model))
    with ThreadPoolExecutor(args.workers) as threads:  # fills the memory of the client; each case is independent
        list(threads.map(lambda c: observe_all(subject, [c], [None], 1), everything))
    plain = observe_all(subject, everything, [None], 1)[0][0]
    right = {c.case_id for c, o in zip(everything, plain, strict=True) if o.answer == c.expected}
    print(f"plain agent: {len(right)} of {len(rows)} right", file=sys.stderr)
    if args.agent_only:
        for c, o in zip(everything, plain, strict=True):
            if c.case_id not in right:
                print(dict(c.inputs), "expected", c.expected, "got", o.answer, o.behavior, file=sys.stderr)
        return 0

    # Real changes that a team could make. None of them is an injected operator.
    variants = [Mutant.custom(f"rule-{n}-dropped", lambda n=n: session(client, args.model, n)) for n in RULES]
    for name, model in (("smaller-model", args.smaller), ("other-model", args.other)):
        variants.append(Mutant.custom(name, lambda m=model: session(client, m)))
    broken = {}
    for variant, seen in zip(variants, observe_all(subject, everything, variants, 1, args.workers), strict=True):
        wrong = {c.case_id for c, o in zip(everything, seen[0], strict=True) if o.answer != c.expected}
        broken[variant.mutant_id] = wrong & right
    harmful = {k: v for k, v in broken.items() if v}
    by_inputs = {json.dumps(c.inputs, sort_keys=True): c.case_id for c in everything}

    def caught(inputs: list[Any]) -> list[str]:
        chosen = {by_inputs[json.dumps(dict(r), sort_keys=True)] for r in [*SMOKE, *inputs]}
        return sorted(k for k, v in harmful.items() if v & chosen)

    smoke = [Case(f"smoke-{i}", r, oracle(r)) for i, r in enumerate(SMOKE)]
    before = client.asked, client.sent
    found = suggest(subject, smoke, domain=DOMAIN, pool_size=40, workers=args.workers)
    cost = client.asked - before[0], client.sent - before[1]
    guided = [d.case.inputs for d in found.drafts]
    pool = [r for r in sample_domain(DOMAIN, 600) if r not in SMOKE]
    rng = random.Random(0)
    draws = [len(caught(rng.sample(pool, len(guided)))) for _ in range(1000)]
    shuffled = [rng.sample(pool, len(pool)) for _ in range(200)]
    diverse = [len(caught([p[i] for i in farthest(p, SMOKE, len(guided))])) for p in shuffled]
    strength = measure(subject, [*smoke, *(Case(d.case.case_id, d.case.inputs, oracle(d.case.inputs)) for d in found.drafts)],
                       workers=args.workers)  # fmt: skip
    result = {
        "model": args.model, "inputs": len(rows), "plain_right": len(right),
        "variants": {k: len(v) for k, v in broken.items()}, "harmful": len(harmful), "added": len(guided),
        "smoke_caught": caught([]), "guided_caught": caught(guided),
        "random_caught_mean": statistics.mean(draws), "random_at_least_guided": statistics.mean(
            d >= len(caught(guided)) for d in draws),
        "diverse_caught_mean": statistics.mean(diverse),
        "strength_smoke": found.before.score, "strength_after": strength.score,
        "drafts": [{"inputs": dict(d.case.inputs), "observed": d.observed, "right": oracle(d.case.inputs),
                    "exposes": len(d.exposes)} for d in found.drafts],
        "search_model_calls": {"asked": cost[0], "sent_after_reuse": cost[1]},
        "minutes": round((time.monotonic() - started) / 60, 1),
    }  # fmt: skip
    text = json.dumps(result, indent=1)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
