"""The credit for tax withheld abroad on dividends, under FTC (packs/india_tax/ftc.py).

The tax on a dividend is withheld when the dividend is paid, so each dividend's tax is converted at
SBI's rate for the last day of the month before its payment date. The treaty limit is the treaty rate
the CA gives for the country times the gross dividend, rounded up to the cent, since a payer withholds
whole cents; tax above it gets no credit, and raises E14.

The dividends from one country on which tax was withheld are one source. Their creditable tax, added
up, is set against the Indian tax on their income: that income in rupees (as FSI-DIVIDENDS converts
it) times the rate of Indian tax the CA gives, rounded to the paisa. The credit is the lower of the
two. Without the CA's rate of Indian tax, or a country's treaty rate, the credit waits: everything
else is worked out, and E14 says what the CA has to give.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal, localcontext
from typing import Any

from arth_engine.kernel.fx import Conversion, RateTable
from arth_engine.kernel.ids import finding_id
from arth_engine.model import Finding
from arth_engine.workflow import CaInput

from ..india_tax import ftc
from .model import Dividend

PAISA = CENT = Decimal("0.01")
INDIAN_TAX_RATE = "indian_tax_rate"
TREATY_RATE = "treaty_rate."  # followed by the country's two-letter code

_PERCENT = re.compile(r"\d{1,3}(\.\d{1,4})?")


def percent(value: str) -> str:
    """Why a percentage is refused, or "" when it is fine."""
    if not _PERCENT.fullmatch(value):
        return "give a percentage such as 31.2, with at most four decimals"
    if Decimal(value) > 100:
        return "a percentage cannot be more than 100"
    return ""


CA_INPUTS = (
    CaInput(
        name=INDIAN_TAX_RATE,
        pattern=re.escape(INDIAN_TAX_RATE),
        label="Rate of Indian tax on this income",
        unit="%",
        help="The rate at which you work out the Indian tax on these dividends, with surcharge and cess "
        "(31.2 for the 30% slab with 4% cess). The credit for each country is the lower of its foreign tax "
        "and this rate times its income. The rules do not say whether the rate is an average or a "
        "marginal one: you decide.",
        check=percent,
    ),
    CaInput(
        name=f"{TREATY_RATE}<country>",
        pattern=re.escape(TREATY_RATE) + r"[A-Z]{2}",
        label="Treaty rate for dividends from a country",
        unit="%",
        help="The most India's tax treaty with the country lets it tax these dividends, as a percentage of "
        "the gross dividend, for this taxpayer. Tax withheld above it gets no credit.",
        check=percent,
    ),
)


def _exactly(work: Callable[[], Decimal]) -> Decimal:
    with localcontext() as context:
        context.prec = 60
        return work()


def _paisa(amount: Decimal, rate: Decimal) -> Decimal:
    return _exactly(lambda: amount * rate).quantize(PAISA, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class TaxLine:
    """One dividend on which tax was withheld, and what the credit makes of that tax."""

    dividend: Dividend
    income: Decimal  # the dividend in rupees, as FSI-DIVIDENDS rounds it
    conversion: Conversion  # the tax withheld, in rupees, under FTC
    treaty_rate: Decimal | None  # the CA's, in per cent; None until given
    allowed: Decimal | None  # in the dividend's currency: the most the treaty allows, rounded up to the cent

    @property
    def withheld(self) -> Decimal:
        return self.dividend.tax_withheld.amount

    @property
    def rupees(self) -> Decimal:
        return self.conversion.converted.amount.quantize(PAISA, rounding=ROUND_HALF_UP)

    @property
    def creditable(self) -> Decimal | None:
        return None if self.allowed is None else min(self.withheld, self.allowed)

    @property
    def creditable_rupees(self) -> Decimal | None:
        creditable = self.creditable
        return None if creditable is None else _paisa(creditable, self.conversion.rate.value)

    @property
    def above_treaty(self) -> bool:
        return self.allowed is not None and self.withheld > self.allowed

    def to_canonical(self) -> dict[str, Any]:
        return {
            "dividend": self.dividend.id,
            "conversion": self.conversion.id,
            "country": self.dividend.country,
            "pay_date": self.dividend.pay_date,
            "currency": self.dividend.gross.currency,
            "gross": self.dividend.gross.amount,
            "withheld": self.withheld,
            "treaty_rate": self.treaty_rate,
            "allowed": self.allowed,
            "creditable": self.creditable,
            "income_rupees": self.income,
            "rupees": self.rupees,
            "creditable_rupees": self.creditable_rupees,
        }


@dataclass(frozen=True)
class ForeignTaxCredit:
    """What FTC hands to the working paper: each taxed dividend, the figures by country, and the statement."""

    lines: tuple[TaxLine, ...]  # by payment date, then file and row
    totals: dict[str, Any]
    indian_tax_rate: Decimal | None
    statement: ftc.Statement
    findings: tuple[Finding, ...]

    @property
    def conversions(self) -> tuple[Conversion, ...]:
        return tuple(line.conversion for line in self.lines)


def _place(dividend: Dividend) -> dict[str, Any]:
    source = dividend.source
    return {
        "record": dividend.id,
        "document_sha256": source.document_sha256,
        "page": source.page,
        "row": source.row,
        "role": "tax withheld",
    }


def _finding(check: str, record_ids: Iterable[str], detail: dict[str, Any]) -> Finding:
    ids = tuple(sorted(record_ids))
    return Finding(
        id=finding_id(check, ftc.VERSION, "E14", ids),
        check_id=check,
        check_version=ftc.VERSION,
        code="E14",
        severity="medium",
        record_ids=ids,
        detail=detail,
    )


def _sum(values: Iterable[Decimal | None]) -> Decimal | None:
    listed = list(values)
    if any(value is None for value in listed):
        return None
    return sum(listed, Decimal("0.00"))


def run(
    lines: Iterable[tuple[Dividend, Conversion]], tax_year: str, rates: RateTable, ca_inputs: dict[str, str]
) -> ForeignTaxCredit:
    """lines: each dividend with its income conversion (FSI-DIVIDENDS), in the order the paper lists them."""
    indian_rate = Decimal(ca_inputs[INDIAN_TAX_RATE]) if INDIAN_TAX_RATE in ca_inputs else None
    treaty_rates = {
        name.removeprefix(TREATY_RATE): Decimal(value) for name, value in ca_inputs.items() if name.startswith(TREATY_RATE)
    }

    taxed: list[TaxLine] = []
    for dividend, income in lines:
        if dividend.tax_withheld.amount == 0:
            continue
        conversion = ftc.convert(
            dividend.tax_withheld, paid=date.fromisoformat(dividend.pay_date), tax_year=tax_year, table=rates,
            inputs=(dividend.id,),
        )  # fmt: skip
        treaty = treaty_rates.get(dividend.country)
        allowed = None
        if treaty is not None:
            gross = dividend.gross.amount
            allowed = _exactly(lambda: gross * treaty / 100).quantize(CENT, rounding=ROUND_CEILING)
        income_rupees = income.converted.amount.quantize(PAISA, rounding=ROUND_HALF_UP)
        taxed.append(TaxLine(dividend, income_rupees, conversion, treaty, allowed))

    by_country: dict[str, dict[str, Any]] = {}
    for country in sorted({line.dividend.country for line in taxed}):
        here = [line for line in taxed if line.dividend.country == country]
        income = sum((line.income for line in here), Decimal("0.00"))
        foreign_tax = sum((line.rupees for line in here), Decimal("0.00"))
        creditable = _sum(line.creditable_rupees for line in here)
        indian_tax = None if indian_rate is None else _exactly(lambda: income * indian_rate / 100).quantize(
            PAISA, rounding=ROUND_HALF_UP
        )
        by_country[country] = {
            "dividends": len(here),
            "income_inr": income,
            "foreign_tax_inr": foreign_tax,
            "treaty_rate": treaty_rates.get(country),
            "creditable_inr": creditable,
            "above_treaty_inr": None if creditable is None else foreign_tax - creditable,
            "indian_tax_inr": indian_tax,
            "credit_inr": None if creditable is None or indian_tax is None else min(creditable, indian_tax),
        }

    findings: list[Finding] = []
    for line in taxed:
        if line.above_treaty:
            dividend = line.dividend
            currency = dividend.gross.currency
            share = _exactly(lambda: line.withheld * 100 / dividend.gross.amount).quantize(CENT, rounding=ROUND_HALF_UP)
            findings.append(
                _finding(
                    "FTC-TREATY-LIMIT",
                    (dividend.id,),
                    {
                        "what": (
                            f"tax withheld above the treaty rate: {line.withheld} {currency} is {share}% of the gross "
                            f"{dividend.gross.amount}, and the treaty rate given for {dividend.country} is "
                            f"{line.treaty_rate}%, which allows {line.allowed}; the {line.withheld - line.allowed} "
                            f"{currency} above it gets no credit here (it may be refundable in {dividend.country})"
                        ),
                        "country": dividend.country,
                        "pay_date": dividend.pay_date,
                        "currency": currency,
                        "withheld": line.withheld,
                        "allowed": line.allowed,
                        "lines": [_place(dividend)],
                    },
                )
            )
    for country, figures in by_country.items():
        if figures["treaty_rate"] is None:
            here = [line.dividend for line in taxed if line.dividend.country == country]
            count = f"{len(here)} dividend{'s' if len(here) != 1 else ''}"
            findings.append(
                _finding(
                    "FTC-TREATY-RATE",
                    (dividend.id for dividend in here),
                    {
                        "what": (
                            f"tax was withheld in {country} on {count}, and no treaty rate is given for {country}: "
                            f"give the treaty's rate for these dividends as the CA input {TREATY_RATE}{country}. "
                            f"Until then the credit for {country} waits. (Where India has no tax treaty with a "
                            "country, section 91 applies instead, which this version does not work out.)"
                        ),
                        "country": country,
                        "lines": [_place(dividend) for dividend in here],
                    },
                )
            )
    if taxed and indian_rate is None:
        findings.append(
            _finding(
                "FTC-INDIAN-RATE",
                (line.dividend.id for line in taxed),
                {
                    "what": (
                        "the credit is the lower of the foreign tax and the Indian tax on the same income: give the "
                        f"rate of Indian tax on this income as the CA input {INDIAN_TAX_RATE}. Until then the credit waits"
                    ),
                    "lines": [_place(line.dividend) for line in taxed],
                },
            )
        )

    chosen = ftc.statement(tax_year)
    foreign_tax = sum((line.rupees for line in taxed), Decimal("0.00"))
    totals = {
        "dividends": len(taxed),
        "income_inr": sum((line.income for line in taxed), Decimal("0.00")),
        "foreign_tax_inr": foreign_tax,
        "creditable_inr": _sum(figures["creditable_inr"] for figures in by_country.values()),
        "above_treaty_inr": _sum(figures["above_treaty_inr"] for figures in by_country.values()),
        "indian_tax_rate": indian_rate,
        "indian_tax_inr": _sum(figures["indian_tax_inr"] for figures in by_country.values()),
        "credit_inr": _sum(figures["credit_inr"] for figures in by_country.values()),
        "by_country": by_country,
        "waiting_for": sorted(
            ([INDIAN_TAX_RATE] if taxed and indian_rate is None else [])
            + [f"{TREATY_RATE}{country}" for country, figures in by_country.items() if figures["treaty_rate"] is None]
        ),
        "rates_from_an_earlier_date": sum(1 for line in taxed if line.conversion.note),
        "statement": {
            **chosen.to_canonical(),
            "accountant_needed_for_these": (
                None if chosen.accountant_threshold is None else foreign_tax >= chosen.accountant_threshold
            ),
        },
    }
    return ForeignTaxCredit(
        lines=tuple(taxed),
        totals=totals,
        indian_tax_rate=indian_rate,
        statement=chosen,
        findings=tuple(findings),
    )
