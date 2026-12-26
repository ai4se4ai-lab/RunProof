from __future__ import annotations

import re
import shlex
from decimal import ROUND_HALF_EVEN, Decimal

from ..domain.results import Delta, Measurement, Number

_UNSAFE = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
_MONEY = re.compile(r"[A-Z]{3}\Z")
FOOTER = "RunProof by SRVMIND"


def clean(text: str) -> str:
    """Neutralize control, bidirectional and invisible characters in untrusted text."""
    return _UNSAFE.sub("?", text)


def quote(path: str) -> str:
    return shlex.quote(clean(path))


def value(number: Number | None, unit: str) -> str:
    """Format for display only. Unknown is always spelled out and never shown as zero."""
    if number is None:
        return "unknown"
    if unit == "ns":
        ns = float(number)
        sign, ns = ("-", -ns) if ns < 0 else ("", ns)
        for size, name in ((1e9, "s"), (1e6, "ms"), (1e3, "us")):
            if ns >= size:
                return f"{sign}{ns / size:.2f} {name}"
        return f"{sign}{ns:.0f} ns"
    if unit == "fraction":
        return percent(number)
    if _MONEY.match(unit):
        return f"{unit} {_money(Decimal(str(number)))}"
    if isinstance(number, int):
        return f"{number:,}"
    return f"{Decimal(str(number)).normalize():,f}"


def _money(amount: Decimal) -> str:
    places = (
        "0.01" if abs(amount) >= 100 else "0.00001" if abs(amount) >= Decimal("0.001") or not amount else "0.00000001"
    )
    text = f"{amount.quantize(Decimal(places), ROUND_HALF_EVEN):,f}"
    while len(text.partition(".")[2]) > 5 and text.endswith("0"):
        text = text[:-1]
    return text


def percent(number: Number) -> str:
    return f"{(Decimal(str(number)) * 100).quantize(Decimal('0.01'), ROUND_HALF_EVEN)}%"


def change(delta: Delta) -> str:
    """Signed change with its relative size, for example '-1,600 (40.00% less)'."""
    if delta.delta is None:
        return "unknown"
    if not delta.delta:
        return "no change"
    text = value(delta.delta, delta.unit)
    if delta.delta > 0:
        text = f"{delta.unit} +{_money(Decimal(str(delta.delta)))}" if _MONEY.match(delta.unit) else f"+{text}"
    if delta.relative_reduction is not None and delta.unit != "runs":
        less = delta.relative_reduction > 0
        text += f" ({percent(abs(Decimal(str(delta.relative_reduction))))} {'less' if less else 'more'})"
    return text


def coverage(m: Measurement) -> str:
    if m.name == "quality_passed" and m.value is not None:
        return f"{m.value} of {m.known} evaluated, {m.total} total"
    if m.known is not None and m.total is not None and m.known != m.total:
        return f"{m.known} of {m.total} reported"
    return ""
