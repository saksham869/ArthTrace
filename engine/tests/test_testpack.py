"""The test pack's market is real: every trade traces to NSE's own numbers for that day."""
import csv
from collections import defaultdict
from datetime import date
from decimal import Decimal

import make_pack

from arth_engine.packs.capital_markets.keys import parse_derivative_symbol


def tradebook(packs, name: str, case: str = "clean") -> list[dict]:
    with (packs / case / name).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def market():
    quotes = make_pack.load_market()
    return quotes, {(quote.segment, quote.symbol, quote.day): quote for quote in quotes}


def signed(row: dict) -> Decimal:
    return Decimal(row["quantity"]) * (1 if row["trade_type"] == "buy" else -1)


def test_every_trade_is_at_a_real_nse_price_for_that_day(packs):
    _, book = market()
    for name, segment in ((make_pack.EQ_FILE, "CM"), (make_pack.FO_FILE, "FO")):
        for row in tradebook(packs, name):
            quote = book[(segment, row["symbol"], date.fromisoformat(row["trade_date"]))]
            assert Decimal(row["price"]) in {price for _, price in quote.prices}
            quantity = Decimal(row["quantity"])
            assert quantity == quantity.to_integral_value() and quantity % quote.lot == 0
            if segment == "CM":
                assert row["isin"] == quote.isin
            else:
                assert row["expiry_date"] == quote.expiry.isoformat()


def test_market_days_and_expiries_are_trading_days():
    quotes, _ = market()
    days = sorted({quote.day for quote in quotes})
    assert len(days) == 13 and days[-1] == make_pack.LAST_TRADING_DAY
    for quote in quotes:
        assert make_pack.is_trading_day(quote.day)
        if quote.expiry is not None:
            assert make_pack.is_trading_day(quote.expiry), f"{quote.symbol} expires on {quote.expiry}"


def test_market_prices_sit_inside_each_days_range():
    quotes, _ = market()
    for quote in quotes:
        price = dict(quote.prices)
        middle = (price["open"], price["close"], price["last"])
        assert 0 < price["low"] <= min(middle) and max(middle) <= price["high"], quote.symbol


def test_nse_contract_names_read_the_same_with_the_engine():
    with make_pack.MARKET_FILE.open(encoding="utf-8", newline="") as handle:
        rows = [row for row in csv.DictReader(handle) if row["Sgmt"] == "FO"]
    assert rows
    for row in rows:
        parts = parse_derivative_symbol(row["FinInstrmNm"], date.fromisoformat(row["XpryDt"]))
        assert parts.underlying == row["TckrSymb"]
        if row["FinInstrmTp"] == "IDF":
            assert parts.kind == "FUT"
        else:
            assert (parts.kind, parts.strike, parts.option_type) == ("OPT", Decimal(row["StrkPric"]), row["OptnTp"])


def test_held_contracts_keep_their_expiry_and_lot_size():
    quotes, _ = market()
    by_symbol = defaultdict(list)
    for quote in quotes:
        if quote.segment == "FO":
            by_symbol[quote.symbol].append(quote)
    for symbol, days in by_symbol.items():
        assert len(days) in (1, 2), symbol
        assert len({quote.expiry for quote in days}) == 1 and len({quote.lot for quote in days}) == 1, symbol


def test_clean_year_closes_every_position_before_the_last_trading_day(packs):
    positions = defaultdict(Decimal)
    for name in (make_pack.EQ_FILE, make_pack.FO_FILE):
        for row in tradebook(packs, name):
            assert row["trade_date"] < make_pack.LAST_TRADING_DAY.isoformat()
            positions[row["symbol"]] += signed(row)
    assert set(positions.values()) == {0}


def test_no_stock_is_held_across_a_price_jump(packs):
    """HDFC Bank went ex-bonus 1:1 on 26 August 2025, so its price halves between two market days."""
    quotes, book = market()
    days = make_pack.clean_days(quotes)
    rows = tradebook(packs, make_pack.EQ_FILE)
    jumps = 0
    for symbol in make_pack.STOCKS:
        for before, after in zip(days, days[1:]):
            ratio = book[("CM", symbol, after)].price("close") / book[("CM", symbol, before)].price("close")
            if make_pack.JUMP[0] <= ratio <= make_pack.JUMP[1]:
                continue
            jumps += 1
            held = sum(signed(row) for row in rows if row["symbol"] == symbol and row["trade_date"] <= before.isoformat())
            assert held == 0, f"{symbol} is held from {before} to {after}, across a price jump"
    assert jumps >= 1


def test_trade_and_order_numbers_rise_through_the_year(packs):
    for name in (make_pack.EQ_FILE, make_pack.FO_FILE):
        rows = tradebook(packs, name)
        trade_ids = [int(row["trade_id"]) for row in rows]
        assert trade_ids == sorted(trade_ids) and len(set(trade_ids)) == len(trade_ids)
        first_seen = list(dict.fromkeys(row["order_id"] for row in rows))
        assert first_seen == sorted(first_seen)
