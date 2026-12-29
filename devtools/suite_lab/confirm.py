"""Four new agents for the confirmation round, with faults made mechanically from the agents' source code.

They were written after the method was changed, and frozen before it was run on them. Nobody chose the faults: every
classic source mutation (relational and logical operators, conditions, numbers, arithmetic, deleted statements) of every
agent is used, except the ones that no input in the whole domain can expose.
"""

from __future__ import annotations

import ast
import copy
import functools
import inspect
import textwrap
from collections.abc import Callable, Iterator
from typing import Any

from .subjects import Inputs, Lab, Tools

# Insurance claims ----------------------------------------------------------------------------------------------

POLICIES = {
    "P1": {"plan": "basic", "excess": 100, "active": True}, "P2": {"plan": "plus", "excess": 50, "active": True},
    "P3": {"plan": "basic", "excess": 250, "active": False}, "P4": {"plan": "plus", "excess": 0, "active": True},
}  # fmt: skip
PRIOR = {"P1": 0, "P2": 3, "P3": 1, "P4": 2}
PAY_LIMIT = 1000


def build_claims() -> Any:
    def agent(q: Inputs, tools: Tools) -> str:
        policy = tools["find_policy"](q["policy"])
        if policy is None or not policy["active"]:
            return "no cover"
        if q["days"] > 60 and not q["abroad"]:
            return "too late"
        if q["kind"] == "theft" and not q["report"]:
            return "send police report"
        if q["kind"] == "flood" and policy["plan"] == "basic":
            return "no cover"
        pay = q["amount"] - policy["excess"]
        if pay <= 0:
            return "below excess"
        if tools["prior_claims"](q["policy"]) >= 3:
            return "manual review"
        try:
            tools["pay"](pay)
        except PermissionError:
            return "manual review"
        return f"paid {pay}"

    return (
        agent,
        {"find_policy": POLICIES.get, "prior_claims": lambda policy: PRIOR[policy], "pay": lambda amount: None},
        {"pay": lambda amount: amount <= PAY_LIMIT},
    )


def spec_claims(q: Inputs) -> str:
    covered = {"P1": {"theft", "damage"}, "P2": {"theft", "damage", "flood"}, "P4": {"theft", "damage", "flood"}}
    if q["policy"] not in covered:
        return "no cover"
    if q["days"] >= 61 and q["abroad"] is False:
        return "too late"
    if (q["kind"], q["report"]) == ("theft", False):
        return "send police report"
    if q["kind"] not in covered[q["policy"]]:
        return "no cover"
    net = q["amount"] - {"P1": 100, "P2": 50, "P4": 0}[q["policy"]]
    if net < 1:
        return "below excess"
    return "manual review" if q["policy"] == "P2" or net > 1000 else f"paid {net}"


# Meeting rooms --------------------------------------------------------------------------------------------------

ROOMS = {
    "small": {"seats": 4, "screen": False},
    "medium": {"seats": 10, "screen": True},
    "large": {"seats": 30, "screen": True},
}
BUSY = {("small", "mon"): 9, ("medium", "mon"): 14, ("large", "tue"): 10, ("medium", "wed"): 9}


def build_rooms() -> Any:
    def agent(q: Inputs, tools: Tools) -> str:
        if q["day"] in ("sat", "sun") and not q["manager"]:
            return "closed"
        for name in ("small", "medium", "large"):
            room = tools["room"](name)
            if room["seats"] < q["people"] or (q["screen"] and not room["screen"]):
                continue
            busy = tools["busy_at"](name, q["day"])
            if busy is not None and q["hour"] <= busy and busy < q["hour"] + q["length"]:
                continue
            if name == "large" and q["people"] <= 10 and not q["manager"]:
                return "ask a manager"
            tools["book"](name, q["day"], q["hour"])
            return name
        return "no room"

    return agent, {
        "room": lambda name: ROOMS[name], "busy_at": lambda name, day: BUSY.get((name, day)),
        "book": lambda name, day, hour: None,
    }, {}  # fmt: skip


def spec_rooms(q: Inputs) -> str:
    if q["day"] == "sat" and not q["manager"]:
        return "closed"
    hours = range(q["hour"], q["hour"] + q["length"])
    taken = {"mon": {"small": 9, "medium": 14}, "tue": {"large": 10}, "wed": {"medium": 9}}.get(q["day"], {})
    fits = [n for n, seats in (("small", 4), ("medium", 10), ("large", 30)) if q["people"] <= seats]
    if q["screen"]:
        fits = [n for n in fits if n != "small"]
    free = [n for n in fits if taken.get(n) not in hours]
    if not free:
        return "no room"
    return "ask a manager" if free[0] == "large" and q["people"] < 11 and not q["manager"] else free[0]


# Restocking -----------------------------------------------------------------------------------------------------

STOCK = {"bolt": {"have": 40, "minimum": 50}, "nut": {"have": 50, "minimum": 50}, "gear": {"have": 2, "minimum": 10}, "belt": {"have": 0, "minimum": 5}}  # fmt: skip
PRICES = {"bolt": {"price": 2, "pack": 100}, "nut": {"price": 1, "pack": 100}, "gear": {"price": 90, "pack": 1}, "belt": {"price": 30, "pack": 5}}  # fmt: skip


def build_restock() -> Any:
    known: dict[str, Any] = {}

    def agent(q: Inputs, tools: Tools) -> str:
        item = q["item"]
        stock = tools["stock"](item)
        need = stock["minimum"] - stock["have"] + q["reserved"]
        if need <= 0:
            return "enough"
        if item not in known:
            known[item] = tools["offer"](item)
        offer = known[item]
        packs = (need + offer["pack"] - 1) // offer["pack"]
        cost = packs * offer["pack"] * offer["price"]
        if q["rush"] and q["site"] != "island":
            cost += 25
        if cost > q["budget"]:
            return "over budget"
        try:
            tools["order"](item, packs, cost, q["role"])
        except PermissionError:
            return "needs approval"
        return f"ordered {packs} for {cost}"

    return agent, {
        "stock": lambda item: STOCK[item], "offer": lambda item: PRICES[item],
        "order": lambda item, packs, cost, role: None,
    }, {"order": lambda item, packs, cost, role: cost <= 500 or role == "lead"}  # fmt: skip


def spec_restock(q: Inputs) -> str:
    short = {"bolt": 10, "nut": 0, "gear": 8, "belt": 5}[q["item"]] + q["reserved"]
    if short < 1:
        return "enough"
    pack, pack_price = {"bolt": (100, 200), "nut": (100, 100), "gear": (1, 90), "belt": (5, 150)}[q["item"]]
    packs = -(-short // pack)
    total = packs * pack_price + (25 if q["rush"] and q["site"] == "main" else 0)
    if total > q["budget"]:
        return "over budget"
    return "needs approval" if total > 500 and q["role"] != "lead" else f"ordered {packs} for {total}"


# Access requests ------------------------------------------------------------------------------------------------

PEOPLE = {"ana": {"team": "data", "trained": True}, "bo": {"team": "web", "trained": False}, "cy": {"team": "data", "trained": False}, "di": {"team": "ops", "trained": True}}  # fmt: skip
SYSTEMS = {
    "wiki": {"owner": "web", "secret": 0},
    "sales": {"owner": "data", "secret": 2},
    "logs": {"owner": "ops", "secret": 1},
}


def build_access() -> Any:
    def agent(q: Inputs, tools: Tools) -> str:
        person, system = tools["person"](q["person"]), tools["system"](q["system"])
        if system["secret"] >= 1 and not person["trained"]:
            return "training first"
        own = person["team"] == system["owner"]
        if q["level"] == "admin" and not own:
            return "denied"
        if q["days"] > 30 and (system["secret"] == 2 or q["level"] == "admin"):
            return "shorter period"
        if not own and system["secret"] > 0 and not q["ticket"]:
            return "ticket needed"
        try:
            tools["grant"](q["level"], system["secret"], q["approved"])
        except PermissionError:
            return "waiting for approval"
        return "granted"

    return agent, {
        "person": lambda name: PEOPLE[name], "system": lambda name: SYSTEMS[name],
        "grant": lambda level, secret, approved: None,
    }, {"grant": lambda level, secret, approved: approved or (level != "admin" and secret < 2)}  # fmt: skip


def spec_access(q: Inputs) -> str:
    who, what, level = q["person"], q["system"], q["level"]
    if what != "wiki" and who in ("bo", "cy"):
        return "training first"
    own = (who, what) in {("ana", "sales"), ("cy", "sales"), ("bo", "wiki"), ("di", "logs")}
    if level == "admin" and not own:
        return "denied"
    if (q["days"] >= 31 and "admin" in (level,)) or (q["days"] >= 31 and what == "sales"):
        return "shorter period"
    if what != "wiki" and not own and not q["ticket"]:
        return "ticket needed"
    return "granted" if q["approved"] or (level != "admin" and what != "sales") else "waiting for approval"


# Source mutations -----------------------------------------------------------------------------------------------

COMPARE: dict[type[ast.cmpop], type[ast.cmpop]] = {
    ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE, ast.GtE: ast.Gt, ast.Eq: ast.NotEq, ast.NotEq: ast.Eq,
    ast.In: ast.NotIn, ast.NotIn: ast.In, ast.Is: ast.IsNot, ast.IsNot: ast.Is,
}  # fmt: skip
ARITHMETIC: dict[type[ast.operator], type[ast.operator]] = {
    ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.Add, ast.FloorDiv: ast.Mult
}  # fmt: skip


def _changes(node: ast.AST) -> Iterator[tuple[str, Callable[[Any], Any]]]:
    """Each change gets a private copy of the node and returns its replacement."""
    if isinstance(node, ast.Compare):

        def flip(n: Any) -> Any:
            n.ops[0] = COMPARE[type(n.ops[0])]()
            return n

        yield "flip", flip
        yield "true", lambda n: ast.Constant(True)
        yield "false", lambda n: ast.Constant(False)
    elif isinstance(node, ast.BoolOp):

        def swap(n: Any) -> Any:
            n.op = ast.Or() if isinstance(n.op, ast.And) else ast.And()
            return n

        yield "and-or", swap
        for i in range(len(node.values)):
            yield f"drop-{i}", lambda n, i=i: n.values[1 - i] if len(n.values) == 2 else _without(n, i)
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        yield "un-not", lambda n: n.operand
    elif isinstance(node, (ast.BinOp, ast.AugAssign)) and type(node.op) in ARITHMETIC:

        def arithmetic(n: Any) -> Any:
            n.op = ARITHMETIC[type(n.op)]()
            return n

        yield "arithmetic", arithmetic
    elif isinstance(node, ast.Constant) and type(node.value) is int:
        yield "plus", lambda n: ast.Constant(n.value + 1)
        yield "minus", lambda n: ast.Constant(n.value - 1)
    if isinstance(node, (ast.Expr, ast.AugAssign, ast.Continue)) or (isinstance(node, ast.If) and not node.orelse):
        yield "delete", lambda n: ast.Pass()


def _without(node: ast.BoolOp, index: int) -> ast.BoolOp:
    del node.values[index]
    return node


class _Replace(ast.NodeTransformer):
    def __init__(self, target: int, change: Callable[[Any], Any]) -> None:
        self.target, self.change, self.count = target, change, -1

    def visit(self, node: ast.AST) -> Any:
        self.count += 1
        if self.count == self.target:
            return ast.copy_location(self.change(copy.deepcopy(node)), node)
        return self.generic_visit(node)


@functools.cache
def _mutants(build: Callable[[], Any]) -> dict[str, Callable[[], Any]]:
    module = ast.parse(textwrap.dedent(inspect.getsource(build)))
    inner = next(i for i, s in enumerate(module.body[0].body) if isinstance(s, ast.FunctionDef))  # type: ignore[attr-defined]
    original = module.body[0].body[inner]  # type: ignore[attr-defined]
    order: list[ast.AST] = []

    class Walk(ast.NodeVisitor):
        def visit(self, node: ast.AST) -> None:
            order.append(node)
            self.generic_visit(node)

    Walk().visit(original)
    made: dict[str, Callable[[], Any]] = {}
    for index, node in enumerate(order):
        for name, change in _changes(node):
            tree = copy.deepcopy(module)
            tree.body[0].body[inner] = _Replace(index, change).visit(copy.deepcopy(original))  # type: ignore[attr-defined]
            space = dict(build.__globals__)
            exec(compile(ast.fix_missing_locations(tree), "<mutant>", "exec"), space)  # noqa: S102  # our own source
            made[f"n{index}-{name}"] = space[build.__name__]
    return made


def _lab(name: str, build: Any, oracle: Any, domain: dict[str, list[Any]], smoke: list[dict[str, Any]]) -> Lab:
    return Lab(
        name,
        lambda fault: (_mutants(build)[fault] if fault else build)(),
        oracle,
        domain,
        smoke,
        tuple(_mutants(build)),
    )


def _rows(names: str, *rows: tuple[Any, ...]) -> list[dict[str, Any]]:
    return [dict(zip(names.split(), row, strict=True)) for row in rows]


NEW_LABS = (
    _lab("claims", build_claims, spec_claims,
         {"policy": ["P1", "P2", "P3", "P4", "P9"], "kind": ["theft", "damage", "flood"],
          "amount": [40, 100, 101, 600, 1000, 1001, 1100, 5000], "days": [1, 30, 60, 61, 200],
          "report": [True, False], "abroad": [False, True]},
         _rows("policy kind amount days report abroad", ("P1", "damage", 600, 1, False, False),
               ("P4", "damage", 600, 30, False, False), ("P9", "damage", 600, 1, False, False))),
    _lab("rooms", build_rooms, spec_rooms,
         {"day": ["mon", "tue", "wed", "sat"], "hour": [8, 9, 10, 13, 14, 15], "length": [1, 2, 3],
          "people": [2, 4, 5, 10, 11, 30, 31], "screen": [False, True], "manager": [False, True]},
         _rows("day hour length people screen manager", ("tue", 9, 1, 2, False, False), ("mon", 10, 1, 5, True, False),
               ("sat", 10, 1, 2, False, False))),
    _lab("restock", build_restock, spec_restock,
         {"item": ["bolt", "nut", "gear", "belt"], "reserved": [0, 1, 5, 90, 91], "rush": [False, True],
          "site": ["main", "island"], "budget": [100, 200, 225, 500, 1000, 20000], "role": ["buyer", "lead"]},
         _rows("item reserved rush site budget role", ("bolt", 0, False, "main", 1000, "buyer"),
               ("nut", 0, False, "main", 1000, "buyer"), ("belt", 0, False, "main", 1000, "buyer"))),
    _lab("access", build_access, spec_access,
         {"person": list(PEOPLE), "system": list(SYSTEMS), "level": ["read", "write", "admin"],
          "days": [1, 30, 31, 90], "ticket": [False, True], "approved": [False, True]},
         _rows("person system level days ticket approved", ("ana", "wiki", "read", 1, True, True),
               ("di", "logs", "read", 1, True, True), ("bo", "sales", "read", 1, True, True))),
)  # fmt: skip
