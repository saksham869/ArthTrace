"""FTC: credit for tax paid abroad, under Indian income-tax law.

Rule 128 of the Income-tax Rules, 1962 (tax years up to 2025-26) and rule 76 of the Income-tax Rules,
2026 (from tax year 2026-27) give a resident credit for foreign tax in the year the income it was paid
on is taxed in India. They agree on the amount:

    per source   the credit is worked out for each source of income from each country, then added
                 up (rule 128(5); rule 76(7))
    lower of     for each, the lower of the Indian tax on that income and the foreign tax paid on it
    treaty       foreign tax above what the tax treaty with that country allows is ignored
    rate         foreign tax is converted at the telegraphic transfer buying rate on the last day of
                 the month before the month in which it was paid or deducted (rule 128(5)(ii); rule
                 76(7)(b)): SBI's rate, as for income (the Explanation to rule 26; rule 207)
    against      tax, surcharge and cess, never interest, fee or penalty
    disputed     no credit for foreign tax under dispute until the dispute is settled

They differ on the statement that claims it. Rule 128 asks for Form 67 by the end of the assessment
year (rule 128(9)). Rule 76 asks for Form 44 within twelve months from the end of the tax year, and an
accountant must verify it where the assessee is a company, or the foreign tax paid in the tax year is
Rs 1,00,000 or more (rule 76(16)). Either way the return must have been filed on time: under section
139(1) or (4), or section 263(1) or (4).

What the rules leave open, this rule does not decide: how to work out the Indian tax on the income (an
average or a marginal rate), what the treaty allows this taxpayer, and whether any of the tax is
disputed. The first two are the CA's inputs; no tax is taken as disputed. A workflow says what it
counts as one source. When SBI published no rate for the date, the last rate published before it is
used, as FX-SBI-TT does, and the conversion says so.

Checked against the Income Tax Department's pages for rule 128 and rule 76 on 18 December 2026. The
two laws are two versions in a rule book (kernel/rules.py), picked by the tax year's first day, from
tax year 2025-26, the first year they have been checked for.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from arth_engine.kernel import fx
from arth_engine.kernel.money import Money
from arth_engine.kernel.rules import RuleBook, RuleVersion

from . import fx as india_fx

ID = "FTC"
VERSION = "0.1.0"

PARAMS = {
    "credit": "for each source of income from each country, the lower of the Indian tax on that income and "
    "the foreign tax paid on it",
    "treaty": "foreign tax above the treaty rate times the gross income, rounded up to the cent, is ignored; "
    "the treaty rate is the CA's input",
    "indian_tax": "the income from the source times the rate of Indian tax the CA gives, rounded to the paisa, half up",
    "rate": "SBI telegraphic transfer buying rate, into INR, on the last day of the month before the month the "
    "tax was paid or deducted",
    "rounding": "each amount of foreign tax in rupees rounded to the paisa, half up; totals add up the rounded amounts",
    "no_rate_published": "the last rate published before that date, as FX-SBI-TT does",
    "disputed": "no foreign tax is taken as disputed",
}

THRESHOLD = Decimal("100000.00")  # Form 44 needs an accountant at or above this much foreign tax in the year

# No CA has confirmed either version yet, so every credit they make is labelled that way.
RULES = RuleBook(
    [
        RuleVersion(
            id=ID,
            version=VERSION,
            jurisdiction="IN",
            applies_from=date(2025, 4, 1),
            applies_to=date(2026, 3, 31),
            basis="rule 128, Income-tax Rules 1962",
            params={
                **PARAMS,
                "law": "rule 128, Income-tax Rules 1962",
                "statement": "Form 67, by the end of the assessment year, if the return was filed under "
                "section 139(1) or 139(4)",
                "verification": "as Form 67 says; the rule sets no amount above which an accountant verifies it",
            },
        ),
        RuleVersion(
            id=ID,
            version=VERSION,
            jurisdiction="IN",
            applies_from=date(2026, 4, 1),
            applies_to=None,
            basis="rule 76, Income-tax Rules 2026",
            params={
                **PARAMS,
                "law": "rule 76, Income-tax Rules 2026",
                "statement": "Form 44, within twelve months from the end of the tax year, if the return was filed "
                "under section 263(1) or 263(4)",
                "verification": "by an accountant for a company, or where the foreign tax paid in the tax year is "
                "Rs 1,00,000 or more",
            },
        ),
    ]
)


@dataclass(frozen=True)
class Statement:
    """The statement that claims the credit, and when it is due."""

    form: str  # "Form 67" or "Form 44"
    law: str  # the rule that asks for it
    due: date  # the last day to furnish it, when the return itself was filed on time
    accountant_threshold: Decimal | None  # foreign tax from which an accountant verifies it; None if the rule sets none

    def to_canonical(self) -> dict:
        return {
            "form": self.form,
            "law": self.law,
            "due": self.due.isoformat(),
            "accountant_threshold": self.accountant_threshold,
        }


def version_for(tax_year: str) -> RuleVersion:
    start, _ = india_fx.tax_year_bounds(tax_year)
    return RULES.pick(ID, "IN", start)


def rule(tax_year: str) -> dict:
    return version_for(tax_year).manifest_entry()


def statement(tax_year: str) -> Statement:
    """Form 67 is due by the end of the assessment year, and Form 44 within twelve months from the end of
    the tax year: for either, the 31 March a year after the tax year ends."""
    _, end = india_fx.tax_year_bounds(tax_year)
    chosen = version_for(tax_year)
    due = date(end.year + 1, 3, 31)
    if chosen.basis.startswith("rule 128"):
        return Statement(form="Form 67", law=chosen.basis, due=due, accountant_threshold=None)
    return Statement(form="Form 44", law=chosen.basis, due=due, accountant_threshold=THRESHOLD)


def specified_date(paid: date) -> date:
    """The last day of the month before the month the tax was paid or deducted."""
    return paid.replace(day=1) - timedelta(days=1)


def convert(amount: Money, *, paid: date, tax_year: str, table: fx.RateTable, inputs: Iterable[str] = ()) -> fx.Conversion:
    """Foreign tax in rupees at SBI's rate for the specified date, or the last rate published before it."""
    chosen = version_for(tax_year)
    return fx.convert(
        amount,
        into=india_fx.INTO,
        specified=specified_date(paid),
        table=table,
        kind=india_fx.RATE_KIND,
        rule_id=chosen.id,
        rule_version=chosen.version,
        basis=chosen.basis,
        inputs=inputs,
        last_published=True,
    )
