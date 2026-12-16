"""FX-SBI-TT (packs/india_tax/fx.py): which SBI rate and which date, under rules 115 and 206.
The rates below are made up for the tests; they are not SBI's published rates."""

from datetime import date
from decimal import Decimal

import pytest

from arth_engine.kernel import fx
from arth_engine.kernel.money import Money
from arth_engine.packs.india_tax.fx import RATE_KIND, basis, convert, rule, specified_date

RATES = b"date,currency,rate\n2026-02-27,USD,82.2500\n2026-03-31,USD,83.0000\n"


def test_month_before_incomes_take_the_last_day_of_the_previous_month():
    assert specified_date("dividend", date(2026, 3, 15), "2025-26") == date(2026, 2, 28)
    assert specified_date("capital_gains", date(2025, 4, 1), "2025-26") == date(2025, 3, 31)
    assert specified_date("salary", date(2028, 3, 10), "2027-28") == date(2028, 2, 29)  # a leap year
    assert specified_date("interest_on_securities", date(2026, 1, 1), "2025-26") == date(2025, 12, 31)


def test_house_property_business_and_other_sources_take_the_last_day_of_the_tax_year():
    for income in ("house_property", "business", "other_sources"):
        assert specified_date(income, date(2025, 6, 9), "2025-26") == date(2026, 3, 31)


def test_other_incomes_events_outside_the_year_and_odd_tax_years_are_refused():
    with pytest.raises(ValueError):
        specified_date("shipping", date(2025, 6, 9), "2025-26")  # a non-resident's shipping income: not covered
    with pytest.raises(ValueError):
        specified_date("dividend", date(2026, 4, 1), "2025-26")
    with pytest.raises(ValueError):
        specified_date("dividend", date(2025, 6, 9), "2025-27")


def test_the_law_follows_the_tax_year():
    assert basis("2025-26") == "rule 115, Income-tax Rules 1962"
    assert basis("2026-27") == "rule 206, Income-tax Rules 2026"


def test_a_weekend_month_end_takes_the_last_published_rate_and_says_so():
    assert date(2026, 2, 28).weekday() == 5  # a Saturday, so no rate for that day in this file
    rates = fx.read_rates(RATES, "sbi-tt.csv", quote="INR", kind=RATE_KIND)
    dividend = convert(
        Money(Decimal("250.00"), "USD"),
        income="dividend",
        event=date(2026, 3, 15),
        tax_year="2025-26",
        table=rates,
        inputs=("dividend-line",),
    )
    assert (dividend.specified_date, dividend.rate_date) == ("2026-02-28", "2026-02-27")
    assert dividend.converted == Money(Decimal("20562.50"), "INR")  # 250.00 x 82.25
    assert (dividend.rule_id, dividend.basis) == ("FX-SBI-TT", "rule 115, Income-tax Rules 1962")
    assert "last published rate" in dividend.note and dividend.inputs == ("dividend-line",)


def test_year_end_income_uses_the_rate_for_31_march():
    rates = fx.read_rates(RATES, "sbi-tt.csv", quote="INR", kind=RATE_KIND)
    interest = convert(
        Money(Decimal("40"), "USD"), income="other_sources", event=date(2025, 11, 3), tax_year="2025-26", table=rates
    )
    assert (interest.specified_date, interest.rate_date, interest.note) == ("2026-03-31", "2026-03-31", "")
    assert interest.converted == Money(Decimal("3320"), "INR")


def test_the_rule_is_versioned_and_awaits_ca_confirmation():
    described = rule()
    assert (described["id"], described["version"], described["ca_confirmed"]) == ("FX-SBI-TT", "0.1.0", False)
    assert len(described["params_sha256"]) == 64
