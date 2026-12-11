from datetime import date
from decimal import Decimal

import pytest

from arth_engine.kernel import canonical, money
from arth_engine.kernel.ids import finding_id, record_id
from arth_engine.kernel.keys import InstrumentKeyError, derivative_key, equity_key, parse_derivative_symbol


def test_canonical_sorts_keys_and_keeps_decimal_scale():
    assert canonical.canonical_bytes({"b": Decimal("1.50"), "a": 1}) == b'{"a":1,"b":"1.50"}'


def test_canonical_refuses_floats():
    with pytest.raises(canonical.NotCanonical):
        canonical.canonical_bytes({"price": 1.5})


def test_negative_zero_is_written_as_zero():
    assert canonical.canonical_bytes([Decimal("-0.00")]) == b'["0.00"]'


@pytest.mark.parametrize("text", ["1e3", "1,000", "", " ", "NaN", "12.", ".5", "Rs10", "₹10"])
def test_parse_decimal_refuses_anything_but_plain_numbers(text):
    with pytest.raises(money.NotExact):
        money.parse_decimal(text)


def test_fix_scale_pads_but_never_rounds():
    assert str(money.fix_scale(Decimal("120.05"), money.PRICE)) == "120.050000"
    with pytest.raises(money.NotExact):
        money.fix_scale(Decimal("1.0000001"), money.PRICE)


def test_quantity_must_be_whole():
    assert money.parse_quantity("75") == 75
    assert money.parse_quantity("75.000000") == 75
    with pytest.raises(money.NotExact):
        money.parse_quantity("7.5")


def test_ids_come_from_content():
    assert record_id("trade", "abc", None, 2) == record_id("trade", "abc", None, 2)
    assert record_id("trade", "abc", None, 2) != record_id("trade", "abc", None, 3)
    assert finding_id("R2", "0.1.0", "E4", ["b", "a"]) == finding_id("R2", "0.1.0", "E4", ["a", "b"])


def test_monthly_option_key():
    parts = parse_derivative_symbol("NIFTY25APR22500CE", date(2025, 4, 24))
    assert derivative_key("NSE", parts) == "NFO|OPT|NIFTY|2025-04-24|22500|CE"


def test_weekly_option_key():
    parts = parse_derivative_symbol("NIFTY2541722500PE", date(2025, 4, 17))
    assert derivative_key("NSE", parts) == "NFO|OPT|NIFTY|2025-04-17|22500|PE"


def test_weekly_code_for_october_to_december():
    parts = parse_derivative_symbol("NIFTY25N0425500CE", date(2025, 11, 4))
    assert derivative_key("NFO", parts) == "NFO|OPT|NIFTY|2025-11-04|25500|CE"


def test_future_key_and_underlying_with_symbols():
    parts = parse_derivative_symbol("M&M25MAYFUT", date(2025, 5, 29))
    assert derivative_key("NSE", parts) == "NFO|FUT|M&M|2025-05-29"


def test_half_strike_keeps_its_decimal():
    parts = parse_derivative_symbol("TATASTEEL25APR152.5CE", date(2025, 4, 24))
    assert derivative_key("NSE", parts) == "NFO|OPT|TATASTEEL|2025-04-24|152.5|CE"


def test_symbol_that_disagrees_with_expiry_is_refused():
    with pytest.raises(InstrumentKeyError):
        parse_derivative_symbol("NIFTY25APR22500CE", date(2025, 5, 29))


def test_equity_key():
    assert equity_key("nse", "infy") == "NSE|EQ|INFY"
    with pytest.raises(InstrumentKeyError):
        equity_key("MCX", "GOLD")
