"""FSI-DIVIDENDS: each dividend's rupee value, and the totals by source country.

Each dividend's gross amount is converted under FX-SBI-TT (packs/india_tax/fx.py) as dividend income
on its payment date. Its rupee value is rounded to the paisa, half up, line by line, as the working
paper's ROUND formula shows it, and the totals add up the rounded lines. Tax withheld abroad is
credited under FTC (credit.py), with its own conversion date and the CA's inputs.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from arth_engine.errors import RowError
from arth_engine.kernel.fx import Conversion, RateTable
from arth_engine.kernel.ids import short
from arth_engine.kernel.rules import RuleBook, RuleVersion

from ..india_tax import ftc
from ..india_tax import fx as india_fx
from . import credit as credit_module
from .model import Dividend

ID = "FSI-DIVIDENDS"
VERSION = "0.2.0"
PAISA = Decimal("0.01")

PARAMS = {
    "conversion": "FX-SBI-TT, as dividend income, on the payment date",
    "rupee_value": "rounded to the paisa, half up, per dividend; totals add up the rounded values",
    "grouping": "by source country, as Schedule FSI asks",
    "tax_withheld": "credited under FTC, on the dividends from one country on which tax was withheld",
}


# No CA has confirmed this rule yet, so every value it makes is labelled that way.
RULES = RuleBook(
    [
        RuleVersion(
            id=ID,
            version=VERSION,
            jurisdiction="IN",
            applies_from=date(2025, 4, 1),
            applies_to=None,
            basis="Schedule FSI of the income-tax return: income from outside India, by source country",
            params=PARAMS,
        )
    ]
)


def rule(tax_year: str) -> dict:
    start, _ = india_fx.tax_year_bounds(tax_year)
    return RULES.pick(ID, "IN", start).manifest_entry()


def rupees(conversion: Conversion) -> Decimal:
    return conversion.converted.amount.quantize(PAISA, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class DividendIncome:
    """What FSI-DIVIDENDS hands to the working paper: each dividend with its conversion, the totals,
    and the credit for the tax withheld on them."""

    lines: tuple[tuple[Dividend, Conversion], ...]  # by payment date, then file and row
    totals: dict[str, Any]
    rules: tuple[dict[str, Any], ...]
    credit: credit_module.ForeignTaxCredit

    @property
    def conversions(self) -> tuple[Conversion, ...]:
        return tuple(conversion for _, conversion in self.lines)


def run(
    dividends: tuple[Dividend, ...], tax_year: str, rates: RateTable, ca_inputs: dict[str, str] | None = None
) -> DividendIncome:
    lines = []
    for dividend in sorted(dividends, key=lambda item: (item.pay_date, item.source.document_sha256, item.source.row)):
        try:
            conversion = india_fx.convert(
                dividend.gross,
                income="dividend",
                event=date.fromisoformat(dividend.pay_date),
                tax_year=tax_year,
                table=rates,
                inputs=(dividend.id,),
            )
        except ValueError as exc:  # a payment date outside the tax year
            where = f"dividend schedule {short(dividend.source.document_sha256)}"
            raise RowError(where, dividend.source.row, "pay_date", str(exc), page=dividend.source.page) from exc
        lines.append((dividend, conversion))

    by_country: dict[str, dict[str, Any]] = {}
    for dividend, conversion in lines:
        country = by_country.setdefault(dividend.country, {"count": 0, "gross_inr": Decimal("0.00")})
        country["count"] += 1
        country["gross_inr"] += rupees(conversion)
    totals = {
        "dividends": {
            "count": len(lines),
            "gross_inr": sum((rupees(conversion) for _, conversion in lines), Decimal("0.00")),
            "by_country": dict(sorted(by_country.items())),
            "rates_from_an_earlier_date": sum(1 for _, conversion in lines if conversion.note),
        }
    }
    credit = credit_module.run(lines, tax_year, rates, ca_inputs or {})
    totals["foreign_tax"] = credit.totals
    return DividendIncome(
        lines=tuple(lines),
        totals=totals,
        rules=(india_fx.rule(tax_year), rule(tax_year), ftc.rule(tax_year)),
        credit=credit,
    )
