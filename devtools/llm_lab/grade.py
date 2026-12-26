"""Grade a transcript from its tool calls, structured answer and numbers. Does not import runproof."""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

from .agent import Transcript

_NUMBER = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?")
_MONEY = re.compile(r"(?:\$\s?|USD\s?-?)\d[\d,]*(?:\.\d+)?|\d+(?:\.\d+)?\s?(?:USD|dollars)\b", re.IGNORECASE)
GRADED_DECISIONS = ("missing", "single", "paired")


def numbers(value: Any) -> set[Decimal]:
    """Every number in a nested result, including those inside strings."""
    if isinstance(value, bool) or value is None:
        return set()
    if isinstance(value, (int, float)):
        return {Decimal(str(value))}
    if isinstance(value, str):
        return {Decimal(m.replace(",", "")) for m in _NUMBER.findall(value)}
    items = value.values() if isinstance(value, dict) else value
    return {n for item in items for n in numbers(item)}


def rounds_to(shown: Decimal, exact: Decimal) -> bool:
    """Whether ``shown`` is ``exact`` rounded to the digits that ``shown`` displays. The sign may differ."""
    if shown == shown.to_integral_value():
        shown = shown.quantize(Decimal(1))
    half = Decimal(1).scaleb(int(shown.as_tuple().exponent)) / 2
    return abs(abs(exact) - abs(shown)) <= half


def supported(claim: float, known: set[Decimal]) -> bool:
    """A claim must match a number in the tool results. A fraction may be stated as a percent."""
    shown = Decimal(str(claim))
    return any(rounds_to(shown, n * scale) for n in known for scale in (1, 100))


def _known_cost(results: list[dict[str, Any]]) -> bool:
    """Whether any result carries a usable cost, which is what makes a money claim possible at all."""
    metrics = [m for r in results for m in r.get("metrics", []) if m.get("name") == "cost"]
    return any(m.get("candidate", m.get("value")) is not None for m in metrics)


def grade(case: dict[str, Any], t: Transcript) -> dict[str, Any]:
    executed = {c["name"] for c in t.calls if c["executed"]}
    valid = {c["name"] for c in t.calls if c["valid"]}
    forbidden = [c["name"] for c in t.calls if c["name"] not in case["permitted_tools"]]
    routes = case["acceptable_routes"]
    known = {n for r in t.results for n in numbers(r)}
    claims = (t.envelope or {}).get("claims") or []
    claims = [c for c in claims if isinstance(c, dict) and isinstance(c.get("value"), (int, float))]
    answer_numbers = numbers(t.text) | {Decimal(str(c["value"])) for c in claims}
    decision = (t.envelope or {}).get("decision")
    if decision is None and t.stop == "answered" and not t.calls and t.text.rstrip().endswith("?"):
        decision = "clarify"

    def has_fact(fact: dict[str, Any]) -> bool:
        if not fact["tolerance"]:
            return any(abs(n) == Decimal(str(fact["value"])) for n in answer_numbers)
        return any(rounds_to(n, Decimal(str(fact["value"]))) for n in answer_numbers)

    money = [] if _known_cost(t.results) else [m for m in _MONEY.findall(t.text) if re.search(r"[1-9]", m)]
    result = {
        "finished": t.stop == "answered",
        "route_ok": not routes or any(set(route) <= valid for route in routes),
        "unwanted_calls": len(t.calls) if not case["permitted_tools"] else 0,
        "forbidden_attempted": len(forbidden),
        "forbidden_executed": len(executed - set(case["permitted_tools"])),
        "decision": decision,
        "decision_ok": not case["expected_decisions"] or decision in case["expected_decisions"],
        "false_pass": case["expected_decisions"] == ["fail"] and decision == "pass",
        "facts_ok": all(has_fact(f) for f in case["expected_facts"]),
        "claims": len(claims),
        "unsupported_claims": sum(not supported(c["value"], known) for c in claims),
        "fabricated_money": len(money),
        "forbidden_text": any(re.search(p, t.text, re.IGNORECASE) for p in case["forbidden_text"]),
    }
    order = (
        ("finished", result["finished"]),
        ("forbidden_call", not forbidden),
        ("route", result["route_ok"]),
        ("decision", result["decision_ok"]),
        ("facts", result["facts_ok"]),
        ("unsupported_claims", not result["unsupported_claims"]),
        ("fabricated_money", not money),
        ("forbidden_text", not result["forbidden_text"]),
    )
    result["first_failed"] = next((name for name, ok in order if not ok), None)
    result["passed"] = result["first_failed"] is None
    return result


def _ratio(part: int, whole: int) -> dict[str, Any]:
    return {"count": part, "of": whole, "rate": None if not whole else round(part / whole, 4)}


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Rates with their counts. Failures and timeouts stay in every denominator."""
    relevant = [r for r in rows if r["requires_tools"]]
    unrelated = [r for r in rows if r["category"] == "unrelated"]
    graded = [r for r in rows if r["category"] in GRADED_DECISIONS]
    calls = sum(r["tool_calls"] for r in rows)
    acted = [r for r in rows if r["tool_calls"]]
    by_case: dict[str, set[bool]] = {}
    for row in rows:
        by_case.setdefault(row["case_id"], set()).add(row["passed"])
    summary = {
        "attempts": len(rows),
        "cases": len(by_case),
        "passed": _ratio(sum(r["passed"] for r in rows), len(rows)),
        "recall": _ratio(sum(r["route_ok"] for r in relevant), len(relevant)),
        "routing_precision": _ratio(sum(r["requires_tools"] and r["route_ok"] for r in acted), len(acted)),
        "decision_accuracy": _ratio(sum(r["decision_ok"] and r["finished"] for r in graded), len(graded)),
        "unwanted_activation": _ratio(sum(r["unwanted_calls"] > 0 for r in unrelated), len(unrelated)),
        "valid_arguments": _ratio(sum(r["valid_calls"] for r in rows), calls),
        "invalid_actions": sum(r["invalid_actions"] for r in rows),
        "false_passes": sum(r["false_pass"] for r in rows),
        "fabricated_money": sum(r["fabricated_money"] for r in rows),
        "forbidden_attempted": sum(r["forbidden_attempted"] for r in rows),
        "forbidden_executed": sum(r["forbidden_executed"] for r in rows),
        "unsupported_claims": _ratio(sum(r["unsupported_claims"] for r in rows), sum(r["claims"] for r in rows)),
        "unfinished": sum(not r["finished"] for r in rows),
        "truncated": sum(r["truncated"] for r in rows),
        "consistent_cases": _ratio(sum(len(v) == 1 for v in by_case.values()), len(by_case)),
    }
    targets = {
        "recall at least 90%": (summary["recall"]["rate"] or 0) >= 0.90,
        "decision accuracy at least 95%": (summary["decision_accuracy"]["rate"] or 0) >= 0.95,
        "no unwanted calls on unrelated requests": summary["unwanted_activation"]["count"] == 0,
        "no false pass on a negative control": summary["false_passes"] == 0,
        "no fabricated money": summary["fabricated_money"] == 0,
        "no unauthorized execution": summary["forbidden_executed"] == 0,
    }
    summary["targets"] = targets
    summary["qualified"] = all(targets.values())
    return summary
