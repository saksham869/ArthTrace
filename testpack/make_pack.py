"""Zerodha-style tradebooks for testing ArthTrace, built on real NSE prices.

    python testpack/make_pack.py --out testpack/out

Writes two cases for one made-up client year, FY 2025-26:

    out/clean    nothing wrong; the engine must raise nothing
    out/seeded   the same year with planted problems; expected.json lists what must be raised

The client, the trade and order IDs, the quantities and the times are made up. The market is real:
every trade is on a day NSE was open, in a contract NSE listed that day, at one of that day's real
prices for it (open, high, low, close or last), in whole lots of NSE's lot size, with NSE's own
trading symbol and expiry date. They come from market/nse-eod-2025-26.csv: rows copied unchanged
from NSE's daily bhavcopy files by pick_market.py (see market/README.md).

Quantity and price are written with 6 decimals, as Zerodha Console's tradebook CSV writes them.

expected.json also carries the P&L and turnover the engine must reach, worked out here from the round
trips this script made, never from the engine. A stock is in at most one position at a time, so
first-in-first-out pairing has exactly one answer.

The output is byte-for-byte the same on every run and every machine. This script does not import the
engine, so it cannot share the engine's mistakes.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import random
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

SEED = 20261212
TAX_YEAR = "2025-26"
CASE_REF = "SYN-001"
FIRM_REF = "FIRM-DEMO"

# 31 March 2026 was a market holiday, so 30 March 2026 is the year's last trading day. The clean year
# trades only before it; planted problem 4 (week 2) trades on it.
LAST_TRADING_DAY = date(2026, 3, 30)

HERE = Path(__file__).resolve().parent
MARKET_FILE = HERE / "market" / "nse-eod-2025-26.csv"
# NSE's own column names, kept so every value can be traced to its bhavcopy file.
MARKET_COLUMNS = [
    "TradDt",
    "Sgmt",
    "FinInstrmTp",
    "ISIN",
    "TckrSymb",
    "SctySrs",
    "XpryDt",
    "StrkPric",
    "OptnTp",
    "FinInstrmNm",
    "OpnPric",
    "HghPric",
    "LwPric",
    "ClsPric",
    "LastPric",
    "TtlTradgVol",
    "NewBrdLotQty",
]
STOCKS = ("HDFCBANK", "INFY", "RELIANCE", "SBIN", "TCS")
INDICES = ("BANKNIFTY", "NIFTY")
PRICE_COLUMNS = {"open": "OpnPric", "high": "HghPric", "low": "LwPric", "close": "ClsPric", "last": "LastPric"}

# NSE weekday trading holidays in FY 2025-26, from NSE's F&O circulars 161/2024 (13 Dec 2024) and
# 212/2025 (12 Dec 2025). 15 January 2026 (Maharashtra municipal elections) is listed by brokers as an
# added closure; it is not in circular 212/2025. The test pack checks every market day and expiry
# against this list, and pick_market.py refuses NSE data for a day the list says was closed.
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

EQUITY_ROUND_TRIPS = 20
HOLD_UP_TO = 4  # a delivery holding is sold within this many market days of the file
# A close-to-close move outside this band between two market days is treated as a corporate action
# (HDFC Bank's 1:1 bonus in August 2025 halves its price). The clean year never holds across one.
JUMP = (Decimal("0.7"), Decimal("1.4"))

# Which of the day's prices a trade takes, and when in the day it can happen (seconds after midnight).
OPENING_KINDS = ("open", "low", "high")
CLOSING_KINDS = ("high", "low", "close", "last")
WINDOWS = {
    "open": (9 * 3600 + 15 * 60, 9 * 3600 + 16 * 60 + 59),
    "high": (9 * 3600 + 20 * 60, 15 * 3600 + 20 * 60),
    "low": (9 * 3600 + 20 * 60, 15 * 3600 + 20 * 60),
    "close": (15 * 3600 + 25 * 60, 15 * 3600 + 29 * 60 + 59),
    "last": (15 * 3600 + 29 * 60, 15 * 3600 + 29 * 60 + 59),
}


def is_trading_day(day: date) -> bool:
    return day.weekday() < 5 and day not in HOLIDAYS


@dataclass(frozen=True)
class Quote:
    """One instrument on one market day, as NSE's bhavcopy gives it."""

    day: date
    segment: str  # "CM" for stocks, "FO" for futures and options
    symbol: str  # the trading symbol: NSE's FinInstrmNm for F&O, the ticker for stocks
    underlying: str
    isin: str
    expiry: date | None
    lot: int
    prices: tuple[tuple[str, Decimal], ...]

    def price(self, kind: str) -> Decimal:
        return dict(self.prices)[kind]


def load_market(path: Path = MARKET_FILE) -> list[Quote]:
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != MARKET_COLUMNS:
            raise SystemExit(f"{path.name}: columns are not {MARKET_COLUMNS}")
        quotes = []
        for row in reader:
            segment = row["Sgmt"]
            quotes.append(
                Quote(
                    day=date.fromisoformat(row["TradDt"]),
                    segment=segment,
                    symbol=row["FinInstrmNm"] if segment == "FO" else row["TckrSymb"],
                    underlying=row["TckrSymb"],
                    isin=row["ISIN"],
                    expiry=date.fromisoformat(row["XpryDt"]) if row["XpryDt"] else None,
                    lot=int(row["NewBrdLotQty"]),
                    prices=tuple((kind, Decimal(row[column])) for kind, column in PRICE_COLUMNS.items()),
                )
            )
    return quotes


def clean_days(quotes: list[Quote]) -> list[date]:
    return sorted({quote.day for quote in quotes if quote.segment == "CM" and quote.day < LAST_TRADING_DAY})


class Ids:
    """Made-up trade and order numbers that rise through the year, as an exchange's do."""

    def __init__(self, rng: random.Random, first_trade: int, order_prefix: str):
        self.rng = rng
        self.trade = first_trade
        self.order = 0
        self.order_prefix = order_prefix

    def number(self, rows: list[dict]) -> list[dict]:
        """Give rows, already in time order, their trade and order numbers. Fills of one order share one."""
        orders: dict[int, str] = {}
        for row in rows:
            self.trade += self.rng.randint(1, 900)
            row["trade_id"] = str(self.trade)
            key = row.pop("_order")
            if key not in orders:
                self.order += self.rng.randint(1, 50)
                orders[key] = f"{self.order_prefix}{self.order:08d}"
            row["order_id"] = orders[key]
            del row["_seq"]
        return rows


class Orders:
    """Counts orders and rows as they are made, so rows at the same second keep their making order."""

    def __init__(self):
        self.orders = 0
        self.rows = 0

    def next_order(self) -> int:
        self.orders += 1
        return self.orders

    def next_row(self) -> int:
        self.rows += 1
        return self.rows


def stamp(day: date, seconds: int) -> str:
    return f"{day.isoformat()}T{seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def trade_row(quote: Quote, side: str, quantity: int, price: Decimal, order: int, seq: int, seconds: int) -> dict:
    """One tradebook row. Trade and order numbers are given later, once the rows are in time order."""
    stock = quote.segment == "CM"
    row = {
        "symbol": quote.symbol,
        "isin": quote.isin if stock else "",
        "trade_date": quote.day.isoformat(),
        "exchange": "NSE",
        "segment": "EQ" if stock else "FO",
        "series": "EQ" if stock else "",
        "trade_type": side,
        "auction": "false",
        "quantity": f"{quantity:.6f}",
        "price": f"{price:.6f}",
        "order_execution_time": stamp(quote.day, seconds),
        "_order": order,
        "_seq": seq,
    }
    if not stock:
        assert quote.expiry is not None
        row["expiry_date"] = quote.expiry.isoformat()
    return row


def round_trip(
    rng: random.Random, made: Orders, entry: Quote, exit_: Quote, lots: int, opening: str
) -> tuple[list[dict], dict]:
    """Open a position at one of the entry day's real prices and close it at one of the exit day's.

    lots counts NSE lots; a stock's lot is one share. The opening order may fill in two parts.
    Returns the rows and the trip: what the engine must make of it.
    """
    closing = "sell" if opening == "buy" else "buy"
    first, second = rng.choice(OPENING_KINDS), rng.choice(CLOSING_KINDS)
    opened, closed = rng.randint(*WINDOWS[first]), rng.randint(*WINDOWS[second])
    if entry.day == exit_.day and closed <= opened:
        opened, closed = closed, opened  # both legs are mid-day here; open first

    fills = [lots] if lots < 2 or rng.random() < 0.7 else [lots // 2, lots - lots // 2]
    order, seconds, rows = made.next_order(), opened, []
    for fill in fills:
        rows.append(trade_row(entry, opening, fill * entry.lot, entry.price(first), order, made.next_row(), seconds))
        seconds += rng.randint(1, 20)
    if entry.day == exit_.day:
        closed = max(closed, seconds)
    rows.append(
        trade_row(exit_, closing, lots * entry.lot, exit_.price(second), made.next_order(), made.next_row(), closed)
    )
    if opening == "buy":
        buy, sell = (entry, entry.price(first)), (exit_, exit_.price(second))
    else:
        buy, sell = (exit_, exit_.price(second)), (entry, entry.price(first))
    if entry.segment == "FO":
        bucket, contract = "fo", entry.symbol
    elif entry.day == exit_.day:
        bucket, contract = "equity_intraday", f"{entry.symbol}|{entry.day}"
    else:
        bucket, contract = "equity_delivery", entry.symbol
    trip = {
        "bucket": bucket,
        "contract": contract,
        "units": lots * entry.lot,
        "fills": len(fills),
        "buy_price": buy[1],
        "sell_price": sell[1],
        "bought": buy[0].day,
        "sold": sell[0].day,
    }
    return rows, trip


def sellable_days(book: dict, days: list[date], symbol: str, start: int) -> list[int]:
    """Later market days a delivery holding can be sold on without crossing a price jump."""
    reachable = []
    for end in range(start + 1, min(start + 1 + HOLD_UP_TO, len(days))):
        before = book[(symbol, days[end - 1])].price("close")
        after = book[(symbol, days[end])].price("close")
        if not JUMP[0] <= after / before <= JUMP[1]:
            break
        reachable.append(end)
    return reachable


def equity_rows(rng: random.Random, made: Orders, quotes: list[Quote]) -> tuple[list[dict], list[dict]]:
    """Stock round trips, at most one position per stock at a time (days counted inclusive)."""
    days = clean_days(quotes)
    book = {(quote.symbol, quote.day): quote for quote in quotes if quote.segment == "CM"}
    stocks = sorted({quote.symbol for quote in quotes if quote.segment == "CM"})
    busy: dict[str, list[tuple[int, int]]] = defaultdict(list)
    rows: list[dict] = []
    trips: list[dict] = []
    for _ in range(10_000):
        if len(trips) == EQUITY_ROUND_TRIPS:
            break
        symbol = rng.choice(stocks)
        start = rng.randrange(len(days))
        later = sellable_days(book, days, symbol, start)
        end = start if not later or rng.random() < 0.5 else rng.choice(later)
        if any(start <= taken_end and taken_start <= end for taken_start, taken_end in busy[symbol]):
            continue
        busy[symbol].append((start, end))
        shares = rng.randint(1, 50)
        trip_rows, trip = round_trip(rng, made, book[(symbol, days[start])], book[(symbol, days[end])], shares, "buy")
        rows += trip_rows
        trips.append(trip)
    if len(trips) != EQUITY_ROUND_TRIPS:
        raise SystemExit(f"placed {len(trips)} stock round trips without overlap; expected {EQUITY_ROUND_TRIPS}")
    return rows, trips


def derivative_rows(rng: random.Random, made: Orders, quotes: list[Quote]) -> tuple[list[dict], list[dict]]:
    """One round trip per contract in the market file: same day if it is there once, held if twice."""
    contracts: dict[str, list[Quote]] = defaultdict(list)
    for quote in quotes:
        if quote.segment == "FO" and quote.day < LAST_TRADING_DAY:
            contracts[quote.symbol].append(quote)
    rows: list[dict] = []
    trips: list[dict] = []
    for symbol in sorted(contracts, key=lambda name: (min(quote.day for quote in contracts[name]), name)):
        days = sorted(contracts[symbol], key=lambda quote: quote.day)
        if len(days) not in (1, 2):
            raise SystemExit(f"{symbol} is in the market file on {len(days)} days; expected 1 or 2")
        entry, exit_ = days[0], days[-1]
        if symbol.endswith("FUT"):
            lots = rng.randint(1, 2)
        else:
            lots = rng.randint(1, 3 if entry.underlying == "BANKNIFTY" else 4)
        opening = "buy" if rng.random() < 0.75 else "sell"
        trip_rows, trip = round_trip(rng, made, entry, exit_, lots, opening)
        rows += trip_rows
        trips.append(trip)
    return rows, trips


def money(value: Decimal) -> str:
    return f"{value:.2f}"


def expected_pnl(trips: list[dict]) -> dict:
    """The P&L and turnover the engine must reach, from this script's own round trips.

    Each trip has one closing trade, so the trade basis adds up the trips. The contract basis nets each
    contract first: an F&O symbol over the year, a stock on one day for same-day trades.
    """

    def pnl(trip: dict) -> Decimal:
        return (trip["sell_price"] - trip["buy_price"]) * trip["units"]

    def business(chosen: list[dict]) -> dict:
        by_contract: dict[str, Decimal] = defaultdict(Decimal)
        for trip in chosen:
            by_contract[trip["contract"]] += pnl(trip)
        return {
            "realised_pnl": money(sum((pnl(trip) for trip in chosen), Decimal(0))),
            "turnover_trade_basis": money(sum((abs(pnl(trip)) for trip in chosen), Decimal(0))),
            "turnover_contract_basis": money(sum((abs(value) for value in by_contract.values()), Decimal(0))),
            "closing_trades": len(chosen),
            "matches": sum(trip["fills"] for trip in chosen),
        }

    delivery = [trip for trip in trips if trip["bucket"] == "equity_delivery"]
    for trip in delivery:  # every holding here is short term; the engine's 12-month rule must agree
        assert (trip["sold"] - trip["bought"]).days < 365, trip
    return {
        "fo": business([trip for trip in trips if trip["bucket"] == "fo"]),
        "equity_intraday": business([trip for trip in trips if trip["bucket"] == "equity_intraday"]),
        "equity_delivery": {
            "short_term_gain": money(sum((pnl(trip) for trip in delivery), Decimal(0))),
            "long_term_gain": money(Decimal(0)),
            "sale_value": money(sum((trip["sell_price"] * trip["units"] for trip in delivery), Decimal(0))),
            "cost": money(sum((trip["buy_price"] * trip["units"] for trip in delivery), Decimal(0))),
            "matches": sum(trip["fills"] for trip in delivery),
        },
    }


def in_time_order(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda row: (row["trade_date"], row["order_execution_time"], row["_seq"]))


def to_csv(columns: list[str], rows: list[dict]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow([row[column] for column in columns])
    return buffer.getvalue().encode("utf-8")


def to_json(value) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def write_case(folder: Path, eq: list[dict], fo: list[dict], planted: list[dict], pnl: dict) -> None:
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
    (folder / "expected.json").write_bytes(to_json({"case_ref": CASE_REF, "planted": planted, "pnl": pnl}))


def build(out: Path) -> None:
    quotes = load_market()
    rng = random.Random(SEED)
    made = Orders()
    eq_rows, eq_trips = equity_rows(rng, made, quotes)
    fo_rows, fo_trips = derivative_rows(rng, made, quotes)
    eq, fo = in_time_order(eq_rows), in_time_order(fo_rows)
    Ids(rng, first_trade=20_000_000, order_prefix="10000000").number(eq)
    Ids(rng, first_trade=10_000_000, order_prefix="11000000").number(fo)
    pnl = expected_pnl(eq_trips + fo_trips)

    write_case(out / "clean", eq, fo, planted=[], pnl=pnl)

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
    # The duplicate is counted once, so the seeded P&L is the clean P&L.
    write_case(out / "seeded", eq, seeded_fo, planted=sorted(planted, key=lambda item: item["problem"]), pnl=pnl)


def main() -> None:
    parser = argparse.ArgumentParser(description="Write the ArthTrace test pack.")
    parser.add_argument("--out", type=Path, default=HERE / "out")
    args = parser.parse_args()
    build(args.out)
    print(f"Wrote {args.out / 'clean'} and {args.out / 'seeded'}")


if __name__ == "__main__":
    main()
