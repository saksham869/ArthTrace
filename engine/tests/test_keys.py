"""Instrument keys and NSE's contract names (packs/capital_markets/keys.py)."""

from datetime import date

import pytest

from arth_engine.packs.capital_markets.keys import InstrumentKeyError, derivative_key, equity_key, parse_derivative_symbol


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
