"""Exchange-rate conversion with provenance.

The kernel converts; a pack's rule decides which published rate and which date. Each conversion
keeps the original amount and currency, the rate and where it was read (the rate file's SHA-256 and
row), the date the rule asked for, the date of the rate actually used, the rule's id and version,
the law or agreement behind it, and the records the amount came from. A CA can check every
converted figure against the rate file without ArthTrace.

A rate file is plain CSV with the header date,currency,rate: one row per currency per published
date, each rate written exactly as published. The caller says which rate the file holds, such as
SBI's telegraphic transfer buying rate, and which currency it converts into.
"""
from __future__ import annotations

import csv
import io
import re
from bisect import bisect_right
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, Inexact, localcontext
from typing import Any

from ..errors import RateMissing, RowError
from ..model import SourceLocation
from .ids import document_id, record_id, short, value_id
from .money import Money, NotExact, parse_decimal

RATE_HEADER = ("date", "currency", "rate")
_CURRENCY = re.compile(r"[A-Z]{3}")


@dataclass(frozen=True)
class Rate:
    id: str
    base: str  # the currency being converted, such as "USD"
    quote: str  # the currency it converts into, such as "INR"
    kind: str  # which published rate, such as "SBI_TT_BUYING"
    on: str  # the date it was published for, YYYY-MM-DD
    value: Decimal  # units of quote for one unit of base, exactly as published
    source: SourceLocation  # the rate file and row it was read from

    def to_canonical(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "base": self.base,
            "quote": self.quote,
            "kind": self.kind,
            "on": self.on,
            "value": self.value,
            "source": self.source.to_canonical(),
        }


class RateTable:
    """Published rates, looked up by currency, kind and date. Two different rates for the same
    currency, kind and date are refused: the file would not say which one applies."""

    def __init__(self, rates: Iterable[Rate]):
        self._rates: dict[tuple[str, str, str], dict[str, Rate]] = {}
        for rate in rates:
            on_date = self._rates.setdefault((rate.base, rate.quote, rate.kind), {})
            earlier = on_date.get(rate.on)
            if earlier is not None and earlier.value != rate.value:
                raise RowError(
                    f"rate file {short(rate.source.document_sha256)}",
                    rate.source.row,
                    "rate",
                    f"{rate.base} on {rate.on} is {rate.value} here and {earlier.value} on row {earlier.source.row}",
                )
            on_date.setdefault(rate.on, rate)
        self._dates = {key: sorted(on_date) for key, on_date in self._rates.items()}

    def published(self, base: str, quote: str, kind: str, on: date) -> Rate | None:
        """The rate published for exactly this date, if there is one."""
        return self._rates.get((base, quote, kind), {}).get(on.isoformat())

    def last_published(self, base: str, quote: str, kind: str, on: date) -> Rate | None:
        """The latest rate published for this date or before it."""
        dates = self._dates.get((base, quote, kind), [])
        position = bisect_right(dates, on.isoformat())
        return self._rates[(base, quote, kind)][dates[position - 1]] if position else None


def read_rates(blob: bytes, name: str, *, quote: str, kind: str) -> RateTable:
    """Reads a rate file. Refuses any other header, a date that is not YYYY-MM-DD, a currency that
    is not a three-letter code, and a rate that is not a plain positive decimal."""
    sha = document_id(blob)
    try:
        rows = list(csv.reader(io.StringIO(blob.decode("utf-8-sig"), newline="")))
    except UnicodeDecodeError as exc:
        raise RowError(name, 1, None, "the file is not UTF-8 text") from exc
    if not rows or tuple(cell.strip() for cell in rows[0]) != RATE_HEADER:
        raise RowError(name, 1, None, f"the header must be {','.join(RATE_HEADER)}")
    rates = []
    for row_number, cells in enumerate(rows[1:], start=2):
        if not cells:
            continue  # a blank line
        if len(cells) != len(RATE_HEADER):
            raise RowError(name, row_number, None, f"expected {len(RATE_HEADER)} cells, found {len(cells)}")
        on_text, currency, rate_text = (cell.strip() for cell in cells)
        try:
            on = date.fromisoformat(on_text)
        except ValueError as exc:
            raise RowError(name, row_number, "date", f"{on_text!r} is not a YYYY-MM-DD date") from exc
        if not _CURRENCY.fullmatch(currency):
            raise RowError(name, row_number, "currency", f"{currency!r} is not a three-letter upper-case code")
        try:
            value = parse_decimal(rate_text)
        except NotExact as exc:
            raise RowError(name, row_number, "rate", str(exc)) from exc
        if value <= 0:
            raise RowError(name, row_number, "rate", f"{rate_text!r} is not a positive rate")
        rates.append(
            Rate(
                id=record_id("rate", sha, None, row_number),
                base=currency,
                quote=quote,
                kind=kind,
                on=on.isoformat(),
                value=value,
                source=SourceLocation(document_sha256=sha, page=None, row=row_number),
            )
        )
    return RateTable(rates)


@dataclass(frozen=True)
class Conversion:
    id: str
    original: Money
    converted: Money  # exact: original amount x rate, never rounded here
    rate: Rate
    specified_date: str  # the date the rule asked for
    rule_id: str
    rule_version: str
    basis: str  # the law or agreement that sets the rate and the date, in words
    inputs: tuple[str, ...]  # the records the amount came from
    note: str = ""  # set when the rate is not from the specified date, saying why

    @property
    def rate_date(self) -> str:
        return self.rate.on

    def to_canonical(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "original": self.original.to_canonical(),
            "converted": self.converted.to_canonical(),
            "rate": self.rate.to_canonical(),
            "specified_date": self.specified_date,
            "rate_date": self.rate.on,
            "rule": {"id": self.rule_id, "version": self.rule_version},
            "basis": self.basis,
            "inputs": sorted(self.inputs),
            "note": self.note,
        }


def _exact_product(amount: Decimal, rate: Decimal) -> Decimal:
    with localcontext() as context:
        context.prec = 60
        context.traps[Inexact] = True
        try:
            return amount * rate
        except Inexact as exc:
            raise NotExact(f"{amount} x {rate} cannot be written exactly") from exc


def convert(
    amount: Money,
    *,
    into: str,
    specified: date,
    table: RateTable,
    kind: str,
    rule_id: str,
    rule_version: str,
    basis: str,
    inputs: Iterable[str] = (),
    last_published: bool = False,
) -> Conversion:
    """Converts at the rate published for the specified date. With last_published, a date with no
    published rate takes the latest earlier one, and the conversion says so."""
    if amount.currency == into:
        raise ValueError(f"an amount in {into} needs no conversion into {into}")
    rate = table.published(amount.currency, into, kind, specified)
    note = ""
    if rate is None and last_published:
        rate = table.last_published(amount.currency, into, kind, specified)
        if rate is not None:
            note = (
                f"no {kind} rate for {amount.currency} was published for {specified.isoformat()}; "
                f"the last published rate, for {rate.on}, is used"
            )
    if rate is None:
        earlier = " or any earlier date" if last_published else ""
        raise RateMissing(f"no {kind} rate for {amount.currency} into {into} for {specified.isoformat()}{earlier}")
    inputs_t = tuple(sorted(inputs))
    what = f"fx|{amount.currency}|{amount.amount}|{into}|{specified.isoformat()}"
    return Conversion(
        id=value_id(rule_id, rule_version, what, inputs_t + (rate.id,)),
        original=amount,
        converted=Money(_exact_product(amount.amount, rate.value), into),
        rate=rate,
        specified_date=specified.isoformat(),
        rule_id=rule_id,
        rule_version=rule_version,
        basis=basis,
        inputs=inputs_t,
        note=note,
    )
