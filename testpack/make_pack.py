"""Synthetic Zerodha files for testing ArthTrace.

    python testpack/make_pack.py --out testpack/out

Writes two cases for one made-up client year, FY 2025-26:

    out/clean    nothing wrong; the engine must raise nothing
    out/seeded   the same year with planted problems; expected.json lists what must be raised

Every name, ID and price here is made up, and so are the lot sizes. Trading days skip NSE's
holidays, and an expiry that falls on a holiday moves to the previous trading day, as on the
exchange. The output is byte-for-byte the same on every run and every machine. This script does not
import the engine, so it cannot share the engine's mistakes.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import random
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

SEED = 20261212
TAX_YEAR = "2025-26"
CASE_REF = "SYN-001"
FIRM_REF = "FIRM-DEMO"
FY_START = date(2025, 4, 1)
LAST_DAY = date(2026, 3, 27)  # the clean year stops here; problem 4 (week 2) trades on 30 March 2026

# NSE weekday trading holidays in FY 2025-26, from NSE's F&O circulars 161/2024 (13 Dec 2024) and
# 212/2025 (12 Dec 2025). 31 March 2026 is a holiday, so 30 March 2026 is the year's last trading
# day. 15 January 2026 (Maharashtra municipal elections) is listed by brokers as an added closure;
# it is not in circular 212/2025, and leaving it out of the synthetic year costs nothing.
HOLIDAYS = frozenset(
    {
        date(2025, 4, 10),
        date(2025, 4, 14),
        date(2025, 4, 18),
        date(2025, 5, 1),
        date(2025, 8, 15),
        date(2025, 8, 27),
        date(2025, 10, 2),
        date(2025, 10, 21),
        date(2025, 10, 22),
        date(2025, 11, 5),
        date(2025, 12, 25),
        date(2026, 1, 15),
        date(2026, 1, 26),
        date(2026, 3, 3),
        date(2026, 3, 26),
        date(2026, 3, 31),
    }
)

EQ_FILE = "tradebook-EQ-2025-26.csv"
FO_FILE = "tradebook-FO-2025-26.csv"
EQ_COLUMNS = [
    "symbol",
    "isin",
    "trade_date",
    "exchange",
    "segment",
    "series",
    "trade_type",
    "auction",
    "quantity",
    "price",
    "trade_id",
    "order_id",
    "order_execution_time",
]
FO_COLUMNS = EQ_COLUMNS + ["expiry_date"]

STOCKS = [
    ("INFY", "INE009A01021", Decimal("1500")),
    ("TCS", "INE467B01029", Decimal("3400")),
    ("RELIANCE", "INE002A01018", Decimal("1400")),
    ("HDFCBANK", "INE040A01034", Decimal("1900")),
    ("SBIN", "INE062A01020", Decimal("800")),
]
MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
WEEKLY_MONTH = {1: "1", 2: "2", 3: "3", 4: "4", 5: "5", 6: "6", 7: "7", 8: "8", 9: "9", 10: "O", 11: "N", 12: "D"}
TICK = Decimal("0.05")
CONSENT = {
    "notice_version": "synthetic-v1",
    "purposes": ["tax_working_paper"],
    "data_categories": ["broker_statements"],
    "given_at": "2026-12-12T10:00:00+05:30",
    "channel": "synthetic test pack",
}
LATER = [
    (1, "A trade missing from the contract notes", "E1", "planted in week 2, with the contract-note files"),
    (3, "A charges treatment that changes the broker's Tax P&L", "E5", "planted in week 2, with the funds ledger"),
    (
        4,
        "A trade on the year's last trading day, settled in April (30 March 2026: 31 March is a market holiday)",
        "E11",
        "planted in week 2, with contract-note settlement dates",
    ),
    (5, "An AIS entry with no broker match", "E9", "planted in week 3, with the AIS file"),
    (6, "A foreign dividend with tax withheld (GIFT test)", "E14", "planted in week 4, from the GIFT worked example"),
]


def is_trading_day(day: date) -> bool:
    return day.weekday() < 5 and day not in HOLIDAYS


def trading_days(start: date, end: date) -> list[date]:
    days, day = [], start
    while day <= end:
        if is_trading_day(day):
            days.append(day)
        day += timedelta(days=1)
    return days


def previous_trading_day(day: date) -> date:
    while not is_trading_day(day):
        day -= timedelta(days=1)
    return day


DAYS = trading_days(FY_START, LAST_DAY)


def expiry_weekday(year: int, month: int) -> int:
    """NSE index expiries: Thursday before September 2025, Tuesday from then on."""
    return 3 if (year, month) < (2025, 9) else 1


def monthly_expiry(year: int, month: int) -> date:
    """The last expiry weekday of the month, moved back if it is a holiday."""
    following = date(year + (month == 12), month % 12 + 1, 1)
    day = following - timedelta(days=1)
    while day.weekday() != expiry_weekday(year, month):
        day -= timedelta(days=1)
    return previous_trading_day(day)


def weekly_expiries(monthly: list[date]) -> list[date]:
    """Every other expiry weekday in the year, moved back if it is a holiday."""
    nominal, day = [], FY_START
    while day <= LAST_DAY:
        if day.weekday() == expiry_weekday(day.year, day.month):
            nominal.append(day)
        day += timedelta(days=1)
    moved = {previous_trading_day(day) for day in nominal}
    return sorted(day for day in moved if day not in monthly and date(2025, 4, 9) <= day <= LAST_DAY)


def tick(value: Decimal) -> Decimal:
    return max(TICK, (value / TICK).to_integral_value() * TICK).quantize(Decimal("0.01"))


def move(rng: random.Random, value: Decimal, low: int, high: int) -> Decimal:
    """value changed by a random amount between low and high basis points."""
    return tick(value * (1 + Decimal(rng.randint(low, high)) / Decimal(10000)))


class Ids:
    def __init__(self, rng: random.Random):
        self.rng = rng
        self.trade = 10_000_000
        self.order = 0

    def next_trade(self) -> str:
        self.trade += self.rng.randint(1, 900)
        return str(self.trade)

    def next_order(self) -> str:
        self.order += self.rng.randint(1, 50)
        return f"11000000{self.order:08d}"


def clock(rng: random.Random, start: int, end: int) -> int:
    """Seconds after midnight, between start and end."""
    return rng.randint(start, end)


def stamp(day: date, seconds: int) -> str:
    return f"{day.isoformat()}T{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


MORNING = (9 * 3600 + 15 * 60, 12 * 3600 + 59 * 60)
AFTERNOON = (13 * 3600, 15 * 3600 + 29 * 60)


def equity_rows(rng: random.Random, ids: Ids) -> list[dict]:
    rows = []
    for _ in range(18):
        symbol, isin, base = rng.choice(STOCKS)
        start = rng.randrange(len(DAYS) - 45)
        buy_day = DAYS[start]
        intraday = rng.random() < 0.5
        sell_day = buy_day if intraday else DAYS[start + rng.randint(3, 40)]
        quantity = rng.randint(1, 50)
        buy_price = move(rng, base, -800, 800)
        sell_price = move(rng, buy_price, -500, 600)

        fills = [quantity] if quantity < 2 or rng.random() < 0.7 else [quantity // 2, quantity - quantity // 2]
        order, seconds = ids.next_order(), clock(rng, *MORNING)
        for fill in fills:
            rows.append(_eq(symbol, isin, buy_day, "buy", fill, buy_price, ids.next_trade(), order, seconds))
            seconds += rng.randint(1, 20)
        sell_seconds = clock(rng, *AFTERNOON)
        rows.append(_eq(symbol, isin, sell_day, "sell", quantity, sell_price, ids.next_trade(), ids.next_order(), sell_seconds))
    return rows


def _eq(symbol, isin, day, side, quantity, price, trade_id, order_id, seconds) -> dict:
    return {
        "symbol": symbol,
        "isin": isin,
        "trade_date": day.isoformat(),
        "exchange": "NSE",
        "segment": "EQ",
        "series": "EQ",
        "trade_type": side,
        "auction": "false",
        "quantity": str(quantity),
        "price": f"{price:.2f}",
        "trade_id": trade_id,
        "order_id": order_id,
        "order_execution_time": stamp(day, seconds),
    }


def option_symbol(underlying: str, expiry: date, monthly: bool, strike: int, kind: str) -> str:
    year = f"{expiry.year % 100:02d}"
    code = f"{year}{MONTHS[expiry.month - 1]}" if monthly else f"{year}{WEEKLY_MONTH[expiry.month]}{expiry.day:02d}"
    return f"{underlying}{code}{strike}{kind}"


def future_symbol(underlying: str, expiry: date) -> str:
    return f"{underlying}{expiry.year % 100:02d}{MONTHS[expiry.month - 1]}FUT"


def round_trip(rng, ids, symbol, expiry, quantity, open_price, close_price) -> list[dict]:
    window = [day for day in DAYS if expiry - timedelta(days=21) <= day <= expiry]
    entry = rng.choice(window[:-1])
    exit_day = rng.choice([day for day in window if day > entry])
    opening = "buy" if rng.random() < 0.75 else "sell"
    closing = "sell" if opening == "buy" else "buy"
    return [
        _fo(symbol, entry, opening, quantity, open_price, ids.next_trade(), ids.next_order(), clock(rng, *MORNING), expiry),
        _fo(symbol, exit_day, closing, quantity, close_price, ids.next_trade(), ids.next_order(), clock(rng, *AFTERNOON), expiry),
    ]


def _fo(symbol, day, side, quantity, price, trade_id, order_id, seconds, expiry) -> dict:
    return {
        "symbol": symbol,
        "isin": "",
        "trade_date": day.isoformat(),
        "exchange": "NSE",
        "segment": "FO",
        "series": "",
        "trade_type": side,
        "auction": "false",
        "quantity": str(quantity),
        "price": f"{price:.2f}",
        "trade_id": trade_id,
        "order_id": order_id,
        "order_execution_time": stamp(day, seconds),
        "expiry_date": expiry.isoformat(),
    }


def derivative_rows(rng: random.Random, ids: Ids) -> list[dict]:
    months = [(2025, month) for month in range(4, 13)] + [(2026, month) for month in range(1, 4)]
    monthly = [monthly_expiry(year, month) for year, month in months]
    monthly = [day for day in monthly if day <= LAST_DAY]
    weekly = sorted(rng.sample(weekly_expiries(monthly), 6))

    rows: list[dict] = []
    nifty_lot, banknifty_lot = 75, 35  # synthetic lot sizes
    for expiry in sorted(rng.sample(monthly, 8)) + weekly:
        is_monthly = expiry in monthly
        for _ in range(2):
            strike = 50 * rng.randint(440, 520)
            symbol = option_symbol("NIFTY", expiry, is_monthly, strike, rng.choice(["CE", "PE"]))
            premium = tick(Decimal(rng.randint(2000, 30000)) / 100)
            rows += round_trip(rng, ids, symbol, expiry, nifty_lot * rng.randint(1, 4), premium, move(rng, premium, -6000, 8000))
    for expiry in sorted(rng.sample(monthly, 4)):
        strike = 100 * rng.randint(500, 570)
        symbol = option_symbol("BANKNIFTY", expiry, True, strike, rng.choice(["CE", "PE"]))
        premium = tick(Decimal(rng.randint(5000, 60000)) / 100)
        rows += round_trip(rng, ids, symbol, expiry, banknifty_lot * rng.randint(1, 3), premium, move(rng, premium, -6000, 8000))
    for expiry in sorted(rng.sample(monthly, 3)):
        price = tick(Decimal(rng.randint(22000, 26000)) + Decimal(rng.randint(0, 19)) * TICK)
        rows += round_trip(rng, ids, future_symbol("NIFTY", expiry), expiry, nifty_lot * rng.randint(1, 2), price, move(rng, price, -300, 300))
    return rows


def sort_rows(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda row: (row["trade_date"], row["order_execution_time"], int(row["trade_id"])))


def to_csv(columns: list[str], rows: list[dict]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow([row[column] for column in columns])
    return buffer.getvalue().encode("utf-8")


def to_json(value) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def write_case(folder: Path, eq: list[dict], fo: list[dict], planted: list[dict]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    # write_bytes, never write_text: the bytes are hashed, so line endings must not change by platform
    (folder / EQ_FILE).write_bytes(to_csv(EQ_COLUMNS, eq))
    (folder / FO_FILE).write_bytes(to_csv(FO_COLUMNS, fo))
    case = {
        "firm_ref": FIRM_REF,
        "case_ref": CASE_REF,
        "tax_year": TAX_YEAR,
        "consent": CONSENT,
        "documents": [EQ_FILE, FO_FILE],
    }
    (folder / "case.json").write_bytes(to_json(case))
    (folder / "expected.json").write_bytes(to_json({"case_ref": CASE_REF, "planted": planted}))


def build(out: Path) -> None:
    rng = random.Random(SEED)
    ids = Ids(rng)
    eq = sort_rows(equity_rows(rng, ids))
    fo = sort_rows(derivative_rows(rng, ids))

    write_case(out / "clean", eq, fo, planted=[])

    # Problem 2: a duplicate row. Row 10 of the F&O file appears twice.
    index = 9
    seeded_fo = fo[: index + 1] + [dict(fo[index])] + fo[index + 1 :]
    planted = [
        {
            "problem": 2,
            "what": "A duplicate row",
            "must_raise": "E4",
            "status": "planted",
            "file": FO_FILE,
            "lines": [index + 2, index + 3],  # the header is line 1
            "trade_id": fo[index]["trade_id"],
        }
    ]
    planted += [
        {"problem": number, "what": what, "must_raise": code, "status": status}
        for number, what, code, status in LATER
    ]
    write_case(out / "seeded", eq, seeded_fo, planted=sorted(planted, key=lambda item: item["problem"]))


def main() -> None:
    parser = argparse.ArgumentParser(description="Write the synthetic ArthTrace test pack.")
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "out")
    args = parser.parse_args()
    build(args.out)
    print(f"Wrote {args.out / 'clean'} and {args.out / 'seeded'}")


if __name__ == "__main__":
    main()
