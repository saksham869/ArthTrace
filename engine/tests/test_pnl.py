"""First-in-first-out P&L and ICAI turnover, on trades small enough to check by hand."""
from datetime import date
from decimal import Decimal

from arth_engine.packs.capital_markets import compute
from arth_engine.packs.capital_markets.compute.fifo import add_months, is_long_term
from arth_engine.kernel.canonical import canonical_bytes
from arth_engine.model import SourceLocation
from arth_engine.packs.capital_markets.model import Trade

DOC = "d" * 64


def trade(row, side, quantity, price, day, time="10:00:00", *, symbol="NIFTY25APR22500CE", key=None, isin=None, expiry="2025-04-24"):
    equity = isin is not None
    return Trade(
        id=f"t{row:03d}",
        raw_row_id=f"r{row:03d}",
        trade_id=str(1000 + row),
        order_id=str(2000 + row),
        instrument_key=key or (f"NSE|EQ|{symbol}" if equity else f"NFO|OPT|NIFTY|{expiry}|22500|CE"),
        symbol=symbol,
        isin=isin,
        exchange="NSE",
        segment="EQ" if equity else "FO",
        side=side,
        quantity=quantity,
        price=Decimal(price).quantize(Decimal("0.000001")),
        trade_date=day,
        trade_time=f"{day}T{time}+05:30",
        expiry_date=None if equity else expiry,
        settlement_date=None,
        source=SourceLocation(DOC, None, row),
    )


def stock(row, side, quantity, price, day, time="10:00:00"):
    return trade(row, side, quantity, price, day, time, symbol="INFY", isin="INE009A01021")


def run(*trades):
    return compute.run(tuple(trades), "2025-26")


def test_the_engine_specs_worked_example():
    """Engine Spec, calculation 4: two option trades, a small loss, and turnover far above it."""
    result = run(
        trade(1, "BUY", 75, "120.50", "2025-04-16", symbol="NIFTY25APR22500CE"),
        trade(2, "SELL", 75, "135.25", "2025-04-17", symbol="NIFTY25APR22500CE"),
        trade(3, "BUY", 75, "98.00", "2025-04-16", symbol="NIFTY25APR22000PE", key="NFO|OPT|NIFTY|2025-04-24|22000|PE"),
        trade(4, "SELL", 75, "80.00", "2025-04-17", symbol="NIFTY25APR22000PE", key="NFO|OPT|NIFTY|2025-04-24|22000|PE"),
    )
    assert sorted(match.pnl for match in result.matches) == [Decimal("-1350"), Decimal("1106.25")]
    fo = result.totals["fo"]
    assert fo["realised_pnl"] == Decimal("-243.75")
    assert fo["turnover_trade_basis"] == fo["turnover_contract_basis"] == Decimal("2456.25")


def test_a_closing_trade_closes_the_oldest_lots_first():
    result = run(
        trade(1, "BUY", 75, "100", "2025-04-16", "09:20:00"),
        trade(2, "BUY", 75, "110", "2025-04-16", "09:30:00"),
        trade(3, "SELL", 100, "120", "2025-04-16", "14:00:00"),
    )
    assert [(match.quantity, match.buy.price, match.pnl) for match in sorted(result.matches, key=lambda m: m.buy.trade)] == [
        (75, Decimal("100"), Decimal("1500")),
        (25, Decimal("110"), Decimal("250")),
    ]
    (position,) = result.open_positions
    assert (position.side, position.quantity, position.lots[0].trade) == ("long", 50, "t002")


def test_a_short_position_closes_on_the_later_buy():
    (match,) = run(trade(1, "SELL", 50, "200", "2025-04-16"), trade(2, "BUY", 50, "150", "2025-04-17")).matches
    assert (match.opened_by, match.pnl) == ("SELL", Decimal("2500"))


def test_a_trade_bigger_than_the_position_flips_it():
    result = run(trade(1, "BUY", 50, "100", "2025-04-16"), trade(2, "SELL", 75, "110", "2025-04-17"))
    (match,) = result.matches
    assert match.pnl == Decimal("500")
    (position,) = result.open_positions
    assert (position.side, position.quantity) == ("short", 25)


def test_one_contract_whose_expiry_date_moved_is_still_one_position():
    """NSE moved NIFTY25SEPFUT from 25 to 30 September 2025 while it traded; the symbol stayed."""
    result = run(
        trade(1, "BUY", 75, "25000", "2025-07-09", symbol="NIFTY25SEPFUT", key="NFO|FUT|NIFTY|2025-09-25", expiry="2025-09-25"),
        trade(2, "SELL", 75, "25100", "2025-08-20", symbol="NIFTY25SEPFUT", key="NFO|FUT|NIFTY|2025-09-30", expiry="2025-09-30"),
    )
    (match,) = result.matches
    assert match.pnl == Decimal("7500") and result.open_positions == ()


def test_same_day_equity_is_speculative_and_the_rest_is_delivery():
    """Held 10 from day 1. Day 2 buys 5 and sells 8: 5 are same-day, 3 close the oldest held shares."""
    result = run(
        stock(1, "BUY", 10, "100", "2025-04-16"),
        stock(2, "BUY", 5, "105", "2025-05-28", "09:30:00"),
        stock(3, "SELL", 8, "110", "2025-05-28", "14:00:00"),
    )
    by_bucket = {match.bucket: match for match in result.matches}
    intraday, delivery = by_bucket["equity_intraday"], by_bucket["equity_delivery"]
    assert (intraday.quantity, intraday.pnl) == (5, Decimal("25"))
    assert (delivery.quantity, delivery.pnl, delivery.term, delivery.holding_days) == (3, Decimal("30"), "short", 42)
    (position,) = result.open_positions
    assert (position.bucket, position.quantity) == ("equity_delivery", 7)


def test_listed_shares_are_long_term_only_after_twelve_months():
    assert not is_long_term(date(2024, 4, 16), date(2025, 4, 16))
    assert is_long_term(date(2024, 4, 16), date(2025, 4, 17))
    assert add_months(date(2024, 2, 29), 12) == date(2025, 2, 28)
    assert not is_long_term(date(2024, 2, 29), date(2025, 2, 28))
    assert is_long_term(date(2024, 2, 29), date(2025, 3, 1))


def test_a_long_term_sale_is_counted_as_long_term():
    result = run(stock(1, "BUY", 10, "100", "2024-04-16"), stock(2, "SELL", 10, "150", "2025-04-17"))
    delivery = result.totals["equity_delivery"]
    assert (delivery["long_term_gain"], delivery["short_term_gain"]) == (Decimal("500"), Decimal("0"))
    assert (delivery["sale_value"], delivery["cost"]) == (Decimal("1500"), Decimal("1000"))


def test_a_sale_with_no_purchase_in_the_files_is_listed_not_guessed():
    result = run(stock(1, "SELL", 10, "150", "2025-06-18"))
    assert result.matches == ()
    (sale,) = result.unmatched_sales
    assert (sale.quantity, sale.price, sale.trade) == (10, Decimal("150"), "t001")


def test_the_two_turnover_bases_differ_when_a_contract_has_a_profit_and_a_loss():
    """Two round trips in one stock on one day: +100 and -50. Trade basis 150; contract basis 50."""
    result = run(
        stock(1, "BUY", 10, "100", "2025-06-18", "09:30:00"),
        stock(2, "SELL", 10, "110", "2025-06-18", "10:00:00"),
        stock(3, "BUY", 10, "120", "2025-06-18", "11:00:00"),
        stock(4, "SELL", 10, "115", "2025-06-18", "12:00:00"),
    )
    intraday = result.totals["equity_intraday"]
    assert intraday["realised_pnl"] == Decimal("50")
    assert intraday["turnover_trade_basis"] == Decimal("150")
    assert intraday["turnover_contract_basis"] == Decimal("50")


def test_open_positions_raise_e13_and_say_when_the_expiry_has_passed():
    result = run(
        trade(1, "BUY", 75, "100", "2025-04-16", expiry="2025-04-24"),
        trade(2, "BUY", 75, "100", "2026-03-18", symbol="NIFTY26APR22500CE", key="NFO|OPT|NIFTY|2026-04-28|22500|CE", expiry="2026-04-28"),
    )
    findings = sorted(compute.findings(result), key=lambda finding: finding.detail["expiry_date"])
    assert [(finding.code, finding.severity) for finding in findings] == [("E13", "info"), ("E13", "info")]
    assert findings[0].detail["what"].startswith("open past its expiry")
    assert findings[1].detail["what"] == "open at year end"


def test_the_same_trades_give_the_same_ids_and_bytes():
    trades = (stock(1, "BUY", 10, "100", "2025-04-16"), stock(2, "SELL", 4, "120", "2025-05-28"), trade(3, "SELL", 75, "50", "2025-04-16"))
    first, second = run(*trades), run(*reversed(trades))
    as_bytes = lambda result: canonical_bytes(
        [[item.to_canonical() for item in group] for group in (result.matches, result.open_positions, result.unmatched_sales)]
        + [result.totals]
    )
    assert as_bytes(first) == as_bytes(second)
