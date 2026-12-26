"""Exact decimal costs from recorded charges or an explicit, versioned price table."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Any

from ..domain.records import ModelInfo, RunRecord, SpanRecord, clean_currency, clean_label, clean_money
from ..domain.results import Basis, PriceBasis
from ..errors import DataError

MILLION = Decimal(1_000_000)
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
_CATEGORIES = ("input", "cached_input", "cache_write", "output")


@dataclass(frozen=True, slots=True)
class Rate:
    """Price per million units for mutually exclusive categories. None means the price is not known."""

    model: str
    provider: str | None
    input: Decimal | None
    output: Decimal | None
    cached_input: Decimal | None = None
    cache_write: Decimal | None = None


@dataclass(frozen=True, slots=True)
class PriceTable:
    table_id: str
    currency: str
    effective_date: str
    rates: tuple[Rate, ...]
    synthetic: bool
    fingerprint: str

    def find(self, info: ModelInfo) -> Rate | None:
        """Exact model match. An unnamed provider matches only when the model name is unambiguous."""
        named = [r for r in self.rates if r.model == info.model]
        if info.provider is not None:
            exact = [r for r in named if r.provider == info.provider]
            return exact[0] if exact else next((r for r in named if r.provider is None), None)
        return named[0] if len(named) == 1 else None

    def basis(self, repriced: bool = False) -> PriceBasis:
        return PriceBasis(self.table_id, self.fingerprint, self.currency, self.effective_date, self.synthetic, repriced)


def parse_price_table(data: Any) -> PriceTable:
    try:
        if not isinstance(data, dict) or data.get("schema_version") != "1.0":
            raise ValueError("schema_version must be 1.0")
        if data.get("unit") != "per_million_tokens":
            raise ValueError("unit must be per_million_tokens")
        date = data.get("effective_date")
        if not isinstance(date, str) or not _DATE.match(date):
            raise ValueError("effective_date must use YYYY-MM-DD")
        if not isinstance(data.get("rates"), list) or not data["rates"]:
            raise ValueError("rates must be a non-empty array")
        rates = tuple(_parse_rate(item) for item in data["rates"])
        if len({(r.provider, r.model) for r in rates}) != len(rates):
            raise ValueError("rates contain a duplicate provider and model")
        synthetic = data.get("synthetic", False)
        if not isinstance(synthetic, bool):
            raise ValueError("synthetic must be true or false")
        canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)
        return PriceTable(
            table_id=clean_label(data.get("table_id"), "table_id"),
            currency=clean_currency(data.get("currency")),
            effective_date=date,
            rates=rates,
            synthetic=synthetic,
            fingerprint=hashlib.sha256(canonical.encode()).hexdigest(),
        )
    except ValueError as exc:
        raise DataError(f"invalid price table: {exc}") from None


def _parse_rate(item: Any) -> Rate:
    if not isinstance(item, dict) or not set(item) <= {"model", "provider", *_CATEGORIES}:
        raise ValueError("a rate has unknown fields")
    provider = item.get("provider")
    amounts = {c: None if item.get(c) is None else clean_money(item[c], f"{c} rate") for c in _CATEGORIES}
    return Rate(
        model=clean_label(item.get("model"), "rate model"),
        provider=None if provider is None else clean_label(provider, "rate provider"),
        **amounts,
    )


@dataclass(frozen=True, slots=True)
class CallCost:
    amount: Decimal | None
    currency: str | None
    basis: Basis
    reason: str | None = None


def call_cost(info: ModelInfo, table: PriceTable | None, *, reprice: bool = False) -> CallCost:
    """Cost of one call. A recorded charge wins unless both sides are being repriced on purpose."""
    if info.charge is not None and not reprice:
        return CallCost(info.charge, info.charge_currency, "observed")

    def unknown(reason: str) -> CallCost:
        return CallCost(None, None, "unknown", reason)

    if info.input_tokens is None or info.output_tokens is None:
        return unknown("missing_usage")
    if table is None:
        return unknown("missing_prices")
    rate = table.find(info)
    if rate is None:
        return unknown("model_not_priced")
    cached, written = info.cached_input_tokens or 0, info.cache_write_tokens or 0
    plain = info.input_tokens - cached - written
    if plain < 0:
        return unknown("ambiguous_token_categories")
    total = Decimal(0)
    with localcontext() as context:
        context.prec = 50
        for units, price in (
            (plain, rate.input),
            (cached, rate.cached_input),
            (written, rate.cache_write),
            (info.output_tokens, rate.output),
        ):
            if units and price is None:
                return unknown("category_not_priced")
            total += units * (price or Decimal(0)) / MILLION
    return CallCost(total, table.currency, "estimated")


def billable_calls(run: RunRecord) -> tuple[SpanRecord, ...]:
    """Model spans that count once. When model spans nest, usage is taken from the innermost ones."""
    by_id = {s.span_id: s for s in run.spans}
    models = [s for s in run.spans if s.model is not None]
    covered: set[str] = set()  # spans with a descendant that carries usage
    for span in models:
        if span.model is not None and (span.model.has_usage or span.model.charge is not None):
            parent = span.parent_id
            while parent is not None:
                covered.add(parent)
                parent = by_id[parent].parent_id
    result = []
    for span in models:
        if span.span_id in covered:
            continue
        if span.model is not None and not span.model.has_usage and span.model.charge is None:
            parent, counted_above = span.parent_id, False
            while parent is not None:
                ancestor = by_id[parent]
                if ancestor.model is not None and ancestor.span_id not in covered:
                    counted_above = ancestor.model.has_usage or ancestor.model.charge is not None
                    if counted_above:
                        break
                parent = ancestor.parent_id
            if counted_above:
                continue
        result.append(span)
    return tuple(result)


@dataclass(frozen=True, slots=True)
class Cost:
    """A total is present only when every call is priced in one currency. Partial sums stay separate."""

    amount: Decimal | None
    currency: str | None
    basis: Basis
    known_calls: int
    total_calls: int
    partial: Decimal | None
    reasons: tuple[str, ...]


def combine(costs: Iterable[CallCost]) -> Cost:
    items = list(costs)
    known = [c for c in items if c.amount is not None]
    reasons = {c.reason for c in items if c.reason}
    currencies = {c.currency for c in known}
    bases = {c.basis for c in known}
    basis: Basis = "unknown" if not bases else ("mixed" if len(bases) > 1 else next(iter(bases)))
    if not items:
        reasons.add("no_model_calls")
    if len(currencies) > 1:
        return Cost(None, None, basis, len(known), len(items), None, ("mixed_currencies", *sorted(reasons)))
    with localcontext() as context:
        context.prec = 50
        subtotal = sum((c.amount for c in known if c.amount is not None), Decimal(0)) if known else None
    currency = next(iter(currencies), None)
    complete = bool(items) and len(known) == len(items)
    return Cost(
        subtotal if complete else None,
        currency,
        basis,
        len(known),
        len(items),
        subtotal,
        tuple(sorted(reasons)),
    )


def run_cost(run: RunRecord, table: PriceTable | None, *, reprice: bool = False) -> Cost:
    if run.truncated:
        return Cost(None, None, "unknown", 0, len(billable_calls(run)), None, ("truncated_record",))
    return combine(call_cost(s.model, table, reprice=reprice) for s in billable_calls(run) if s.model)
