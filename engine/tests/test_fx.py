"""Money with a currency, and exchange-rate conversion that keeps its evidence (kernel/money.py,
kernel/fx.py). The rates below are made up for the tests; they are not SBI's published rates."""

from datetime import date
from decimal import Decimal

import pytest

from arth_engine.errors import RateMissing, RowError
from arth_engine.kernel import fx
from arth_engine.kernel.canonical import canonical_bytes
from arth_engine.kernel.ids import document_id
from arth_engine.kernel.money import CurrencyMismatch, Money, NotExact

RATES = (
    b"date,currency,rate\n"
    b"2025-08-29,USD,80.0000\n"
    b"2025-09-30,USD,81.5000\n"
    b"2026-02-27,USD,82.2500\n"
    b"2026-03-31,USD,83.0000\n"
    b"2025-09-30,GBP,100.1250\n"
)
RULE = dict(into="INR", kind="TEST_TT", rule_id="FX-TEST", rule_version="0.1.0", basis="test basis")


def table(blob: bytes = RATES) -> fx.RateTable:
    return fx.read_rates(blob, "rates.csv", quote="INR", kind="TEST_TT")


def test_money_needs_an_exact_amount_and_a_currency_code():
    assert Money(Decimal("10.50"), "USD").to_canonical() == {"amount": Decimal("10.50"), "currency": "USD"}
    with pytest.raises(NotExact):
        Money(10.5, "USD")
    for code in ("usd", "US", "USDT", "", "INR "):
        with pytest.raises(ValueError):
            Money(Decimal("1"), code)


def test_money_adds_up_only_in_one_currency():
    assert Money(Decimal("1.25"), "USD") + Money(Decimal("2.75"), "USD") == Money(Decimal("4.00"), "USD")
    assert Money(Decimal("5"), "USD") - Money(Decimal("7"), "USD") == -Money(Decimal("2"), "USD")
    with pytest.raises(CurrencyMismatch):
        Money(Decimal("1"), "USD") + Money(Decimal("1"), "INR")


def test_money_keeps_its_scale_in_canonical_json():
    assert canonical_bytes(Money(Decimal("10.50"), "USD").to_canonical()) == b'{"amount":"10.50","currency":"USD"}'


def test_a_conversion_keeps_every_piece_of_evidence():
    conversion = fx.convert(
        Money(Decimal("123.45"), "USD"), specified=date(2025, 9, 30), table=table(), inputs=("row-b", "row-a"), **RULE
    )
    assert conversion.converted == Money(Decimal("10061.175"), "INR")  # 123.45 x 81.5, exact, not rounded
    record = conversion.to_canonical()
    assert record["original"] == {"amount": Decimal("123.45"), "currency": "USD"}
    rate = record["rate"]
    assert (rate["value"], rate["kind"], rate["base"]) == (Decimal("81.5000"), "TEST_TT", "USD")
    assert rate["source"] == {"document_sha256": document_id(RATES), "page": None, "row": 3}
    assert (record["specified_date"], record["rate_date"]) == ("2025-09-30", "2025-09-30")
    assert record["rule"] == {"id": "FX-TEST", "version": "0.1.0"}
    assert (record["basis"], record["inputs"], record["note"]) == ("test basis", ["row-a", "row-b"], "")
    assert b'"amount":"10061.175000"' in canonical_bytes(record)  # no floats, and the product's full scale


def test_a_date_with_no_rate_is_refused_unless_the_rule_takes_the_last_published_one():
    sunday = date(2025, 8, 31)
    assert sunday.weekday() == 6
    with pytest.raises(RateMissing):
        fx.convert(Money(Decimal("10"), "USD"), specified=sunday, table=table(), **RULE)
    conversion = fx.convert(Money(Decimal("10"), "USD"), specified=sunday, table=table(), last_published=True, **RULE)
    assert (conversion.specified_date, conversion.rate_date) == ("2025-08-31", "2025-08-29")
    assert "the last published rate, for 2025-08-29, is used" in conversion.note
    with pytest.raises(RateMissing):  # nothing published on or before the date
        fx.convert(Money(Decimal("10"), "USD"), specified=date(2025, 8, 1), table=table(), last_published=True, **RULE)
    with pytest.raises(RateMissing):  # the only GBP rate is later
        fx.convert(Money(Decimal("10"), "GBP"), specified=sunday, table=table(), last_published=True, **RULE)


def test_conversion_ids_come_from_content():
    def conversion_id(rate_text: bytes) -> str:
        rates = table(RATES.replace(b"81.5000", rate_text))
        ten_dollars = Money(Decimal("10"), "USD")
        return fx.convert(ten_dollars, specified=date(2025, 9, 30), table=rates, inputs=("r1",), **RULE).id

    assert conversion_id(b"81.5000") == conversion_id(b"81.5000")
    assert conversion_id(b"81.5000") != conversion_id(b"81.5100")


def test_an_amount_already_in_rupees_is_not_converted():
    with pytest.raises(ValueError):
        fx.convert(Money(Decimal("10"), "INR"), specified=date(2025, 9, 30), table=table(), **RULE)


@pytest.mark.parametrize(
    ("blob", "column"),
    [
        (b"day,currency,rate\n", None),
        (b"date,currency,rate\n30-09-2025,USD,81.5\n", "date"),
        (b"date,currency,rate\n2025-09-30,usd,81.5\n", "currency"),
        (b"date,currency,rate\n2025-09-30,USD,1e2\n", "rate"),
        (b"date,currency,rate\n2025-09-30,USD,0\n", "rate"),
        (b"date,currency,rate\n2025-09-30,USD\n", None),
    ],
)
def test_rate_files_are_read_strictly(blob, column):
    with pytest.raises(RowError) as refused:
        table(blob)
    assert refused.value.column == column


def test_two_different_rates_for_one_day_are_refused():
    with pytest.raises(RowError):
        table(b"date,currency,rate\n2025-09-30,USD,81.5\n2025-09-30,USD,81.6\n")
