"""FX-SBI-TT: the rupee value of foreign-currency income under Indian income-tax law.

Rule 115 of the Income-tax Rules, 1962 (tax years up to 2025-26) and rule 206 of the Income-tax
Rules, 2026 (from tax year 2026-27) both convert at SBI's telegraphic transfer buying rate "as on the
specified date", and both set that date by the kind of income:

    salary                  last day of the month before the month it is due or paid
    interest on securities  last day of the month before the month it is due
    dividend                last day of the month before the month it is declared, distributed or paid
    capital gains           last day of the month before the month the asset is transferred
    house property, business or profession, other sources
                            last day of the tax year

Not covered, so a workflow must handle them before calling this rule: a non-resident's shipping
income; income taxed at source in foreign currency, whose date is the day tax had to be deducted
(rule 26 with rule 115, rule 207 with rule 206); and house-property, business or other-sources income
received in or brought into India before the specified date (rule 115(2), rule 206(3)). Which
amounts a workflow converts this way, such as the sale value and cost of foreign shares, is that
workflow's decision, for a CA to confirm.

Neither rule says what to do when SBI published no rate for the specified date, a weekend or a
holiday. Rule 207, for tax deducted at source, takes "the last such published rate"; this rule does
the same by analogy, writes both dates and a note on the conversion, and stays unconfirmed until a
CA confirms the method.

Checked against the Income Tax Department's pages for rules 115, 206 and 207 on 17 December 2026.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date, timedelta

from arth_engine.kernel import fx
from arth_engine.kernel.canonical import digest
from arth_engine.kernel.money import Money

ID = "FX-SBI-TT"
VERSION = "0.1.0"
RATE_KIND = "SBI_TT_BUYING"
INTO = "INR"

MONTH_BEFORE = ("salary", "interest_on_securities", "dividend", "capital_gains")
YEAR_END = ("house_property", "business", "other_sources")

PARAMS = {
    "rate": "SBI telegraphic transfer buying rate, into INR",
    "month_before": {income: "last day of the month before the month of the event" for income in MONTH_BEFORE},
    "year_end": {income: "last day of the tax year" for income in YEAR_END},
    "no_rate_published": "the last rate published before the specified date, by analogy with rule 207",
    "law": {"to_2025_26": "rule 115, Income-tax Rules 1962", "from_2026_27": "rule 206, Income-tax Rules 2026"},
}

_TAX_YEAR = re.compile(r"(\d{4})-(\d{2})")


def rule() -> dict:
    # No CA has confirmed this rule yet, so every conversion it makes is labelled that way.
    return {"id": ID, "version": VERSION, "params_sha256": digest(PARAMS), "ca_confirmed": False}


def tax_year_bounds(tax_year: str) -> tuple[date, date]:
    """'2025-26' runs from 1 April 2025 to 31 March 2026."""
    found = _TAX_YEAR.fullmatch(tax_year)
    if not found or int(found.group(2)) != (int(found.group(1)) + 1) % 100:
        raise ValueError(f"{tax_year!r} is not a tax year such as 2025-26")
    start = int(found.group(1))
    return date(start, 4, 1), date(start + 1, 3, 31)


def basis(tax_year: str) -> str:
    start, _ = tax_year_bounds(tax_year)
    return PARAMS["law"]["to_2025_26"] if start.year <= 2025 else PARAMS["law"]["from_2026_27"]


def specified_date(income: str, event: date, tax_year: str) -> date:
    """The date whose rate the law asks for. The event is when the income is due, paid, declared or
    transferred, as the kind of income says; it must fall in the tax year."""
    start, end = tax_year_bounds(tax_year)
    if not start <= event <= end:
        raise ValueError(f"{event.isoformat()} is outside tax year {tax_year}")
    if income in MONTH_BEFORE:
        return event.replace(day=1) - timedelta(days=1)
    if income in YEAR_END:
        return end
    raise ValueError(f"{income!r} is not a kind of income this rule covers")


def convert(
    amount: Money, *, income: str, event: date, tax_year: str, table: fx.RateTable, inputs: Iterable[str] = ()
) -> fx.Conversion:
    return fx.convert(
        amount,
        into=INTO,
        specified=specified_date(income, event, tax_year),
        table=table,
        kind=RATE_KIND,
        rule_id=ID,
        rule_version=VERSION,
        basis=basis(tax_year),
        inputs=inputs,
        last_published=True,
    )


class SbiTtRates:
    """Reference data for a run: a file of SBI telegraphic transfer buying rates, in the rate-file
    format of kernel/fx.py (date,currency,rate)."""

    kind = "sbi.tt_buying_rates"

    def read(self, blob: bytes, name: str) -> fx.RateTable:
        return fx.read_rates(blob, name, quote=INTO, kind=RATE_KIND)
