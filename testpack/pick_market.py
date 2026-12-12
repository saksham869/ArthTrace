"""Pick the few NSE rows the test pack trades in, from NSE's daily bhavcopy files.

    python testpack/pick_market.py ~/Downloads/nse-small

Reads NSE's "UDiFF Common Bhavcopy Final" files, CM and F&O, as .csv or .csv.zip, one pair per day.
Writes market/nse-eod-2025-26.csv with every value copied unchanged. The raw files stay outside the
repo. The contracts are chosen by fixed rules, never by chance, so the same files give the same output:

    every day        the five stocks (EQ series)
    every day        a NIFTY weekly option: nearest expiry, at the money, bought and sold that day
    every other day  a BANKNIFTY monthly option, the same way
    day to next      a NIFTY monthly option, held from one day in the file to the next
    every other day  a BANKNIFTY monthly option, held to the next day
    every fourth day a NIFTY future, held to the next day

A contract is held only if NSE shows the same expiry date and lot size on both days. In FY 2025-26
NSE changed some live contracts' expiry dates (the move from Thursday to Tuesday expiries, and the
2026 holiday list) and some lot sizes, without changing their symbols. See market/README.md.

This script does not import the engine.
"""
from __future__ import annotations

import argparse
import csv
import io
import re
import zipfile
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

import make_pack as pack

UDIFF_HEADER = [
    "TradDt", "BizDt", "Sgmt", "Src", "FinInstrmTp", "FinInstrmId", "ISIN", "TckrSymb", "SctySrs", "XpryDt",
    "FininstrmActlXpryDt", "StrkPric", "OptnTp", "FinInstrmNm", "OpnPric", "HghPric", "LwPric", "ClsPric",
    "LastPric", "PrvsClsgPric", "UndrlygPric", "SttlmPric", "OpnIntrst", "ChngInOpnIntrst", "TtlTradgVol",
    "TtlTrfVal", "TtlNbOfTxsExctd", "SsnId", "NewBrdLotQty", "Rmks", "Rsvd1", "Rsvd2", "Rsvd3", "Rsvd4",
]  # fmt: skip
FILE_NAME = re.compile(r"BhavCopy_NSE_(CM|FO)_0_0_0_(\d{8})_F_0000\.csv(\.zip)?")
HOW_FAR = 12  # strikes tried on each side of the money before giving up on an expiry


def read_file(path: Path) -> list[dict]:
    if path.name.endswith(".zip"):
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if len(names) != 1:
                raise SystemExit(f"{path.name}: expected one CSV inside, found {len(names)}")
            text = archive.read(names[0]).decode("utf-8")
    else:
        text = path.read_bytes().decode("utf-8")
    reader = csv.DictReader(io.StringIO(text, newline=""))
    if reader.fieldnames != UDIFF_HEADER:
        raise SystemExit(f"{path.name}: this is not the UDiFF bhavcopy header the picker knows")
    return list(reader)


def load(folder: Path) -> tuple[list[str], dict, dict]:
    """Stock rows and F&O rows by day, for the stocks and indices the test pack uses."""
    stocks: dict[str, list[dict]] = {}
    fo: dict[str, dict[str, dict]] = {}
    for path in sorted(folder.iterdir()):
        match = FILE_NAME.fullmatch(path.name)
        if not match:
            continue
        segment = match.group(1)
        rows = read_file(path)
        days = {row["TradDt"] for row in rows}
        if len(days) != 1:
            raise SystemExit(f"{path.name}: holds {len(days)} trade dates; expected one")
        (day,) = days
        if day.replace("-", "") != match.group(2):
            raise SystemExit(f"{path.name}: its rows are for {day}")
        if not pack.is_trading_day(date.fromisoformat(day)):
            raise SystemExit(f"{path.name}: NSE traded on {day}, but make_pack.HOLIDAYS says it was closed")
        target = stocks if segment == "CM" else fo
        if day in target:
            raise SystemExit(f"{path.name}: a second {segment} file for {day}")
        if segment == "CM":
            kept = [row for row in rows if row["TckrSymb"] in pack.STOCKS and row["SctySrs"] == "EQ"]
            if sorted(row["TckrSymb"] for row in kept) != sorted(pack.STOCKS):
                raise SystemExit(f"{path.name}: expected one EQ row for each of {pack.STOCKS}")
            stocks[day] = kept
        else:
            fo[day] = {row["FinInstrmNm"]: row for row in rows if row["TckrSymb"] in pack.INDICES}
    if not stocks or sorted(stocks) != sorted(fo):
        raise SystemExit("need one CM and one F&O file for every day")
    return sorted(stocks), stocks, fo


def traded(row: dict) -> bool:
    prices = (row[column] for column in pack.PRICE_COLUMNS.values())
    return int(row["TtlTradgVol"]) > 0 and all(Decimal(price) > 0 for price in prices)


def weekly(row: dict) -> bool:
    """NIFTY2541722500CE is a weekly contract (year, month code, day); NIFTY25APR22500CE is monthly."""
    code = row["FinInstrmNm"][len(row["TckrSymb"]) :][:5]
    return not code[2:].isalpha()


def expiry_is_trading_day(row: dict) -> bool:
    return pack.is_trading_day(date.fromisoformat(row["XpryDt"]))


def nearest_the_money(rows: list[dict]) -> list[dict]:
    def distance(row: dict):
        strike = Decimal(row["StrkPric"])
        return (abs(strike - Decimal(row["UndrlygPric"])), strike, row["OptnTp"])

    return sorted(rows, key=distance)


def options(book: dict, underlying: str, option_type: str, chosen: dict) -> list[dict]:
    return [
        row
        for row in book.values()
        if row["TckrSymb"] == underlying
        and row["FinInstrmTp"] == "IDO"
        and row["OptnTp"] == option_type
        and row["FinInstrmNm"] not in chosen
        and traded(row)
        and expiry_is_trading_day(row)
    ]


def pick_same_day(chosen: dict, book: dict, day: str, underlying: str, option_type: str, want_weekly: bool) -> None:
    pool = [
        row
        for row in options(book, underlying, option_type, chosen)
        if row["XpryDt"] > day and weekly(row) == want_weekly
    ]
    if not pool:
        raise SystemExit(f"no {underlying} {option_type} to trade on {day}")
    nearest = min(row["XpryDt"] for row in pool)
    row = nearest_the_money([row for row in pool if row["XpryDt"] == nearest])[0]
    chosen[row["FinInstrmNm"]] = [row]


def pick_held(chosen: dict, book: dict, later_book: dict, day: str, later_day: str, underlying: str, kind: str, option_type: str | None) -> None:
    if kind == "IDO":
        pool = options(book, underlying, option_type, chosen)
    else:
        pool = [
            row
            for row in book.values()
            if row["TckrSymb"] == underlying and row["FinInstrmTp"] == "IDF" and row["FinInstrmNm"] not in chosen
            and traded(row) and expiry_is_trading_day(row)
        ]  # fmt: skip
    pool = [row for row in pool if not weekly(row) and row["XpryDt"] >= later_day]
    for expiry in sorted({row["XpryDt"] for row in pool}):
        same_expiry = [row for row in pool if row["XpryDt"] == expiry]
        tries = nearest_the_money(same_expiry)[:HOW_FAR] if kind == "IDO" else same_expiry
        for row in tries:
            later = later_book.get(row["FinInstrmNm"])
            if (
                later is not None
                and later["XpryDt"] == row["XpryDt"]
                and later["NewBrdLotQty"] == row["NewBrdLotQty"]
                and traded(later)
            ):
                chosen[row["FinInstrmNm"]] = [row, later]
                return
    raise SystemExit(f"no {underlying} {kind} to hold from {day} to {later_day}")


def pick_contracts(days: list[str], fo: dict) -> dict[str, list[dict]]:
    clean = [day for day in days if day < pack.LAST_TRADING_DAY.isoformat()]
    chosen: dict[str, list[dict]] = {}
    for i, day in enumerate(clean):
        later_day = clean[i + 1] if i + 1 < len(clean) else None
        first, second = ("CE", "PE") if i % 2 == 0 else ("PE", "CE")
        bank = ("CE", "PE")[(i // 2) % 2]
        pick_same_day(chosen, fo[day], day, "NIFTY", first, want_weekly=True)
        if i % 2 == 0:
            pick_same_day(chosen, fo[day], day, "BANKNIFTY", bank, want_weekly=False)
        if later_day is None:
            continue
        pick_held(chosen, fo[day], fo[later_day], day, later_day, "NIFTY", "IDO", second)
        if i % 2 == 1:
            pick_held(chosen, fo[day], fo[later_day], day, later_day, "BANKNIFTY", "IDO", bank)
        if i % 4 == 0:
            pick_held(chosen, fo[day], fo[later_day], day, later_day, "NIFTY", "IDF", None)
    return chosen


def to_csv(rows: list[dict]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(pack.MARKET_COLUMNS)
    for row in sorted(rows, key=lambda row: (row["TradDt"], row["Sgmt"], row["TckrSymb"], row["FinInstrmNm"])):
        writer.writerow([row[column] for column in pack.MARKET_COLUMNS])
    return buffer.getvalue().encode("utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Pick the test pack's NSE rows from NSE bhavcopy files.")
    parser.add_argument("folder", type=Path, help="folder holding the BhavCopy_NSE_CM_... and BhavCopy_NSE_FO_... files")
    parser.add_argument("--out", type=Path, default=pack.MARKET_FILE)
    args = parser.parse_args()

    days, stocks, fo = load(args.folder.expanduser())
    chosen = pick_contracts(days, fo)
    rows = [row for day in days for row in stocks[day]] + [row for pair in chosen.values() for row in pair]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(to_csv(rows))

    held = sum(1 for pair in chosen.values() if len(pair) == 2)
    print(f"{len(days)} days, {len(pack.STOCKS)} stocks, {len(chosen) - held} same-day and {held} held contracts")
    print(f"Wrote {len(rows)} rows to {args.out}")


if __name__ == "__main__":
    main()
