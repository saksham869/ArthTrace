"""Zerodha Console tradebook, CSV, for equity and F&O.

Columns are mapped by header name, never by position. The F&O layout below is the header row the
open-source project fo-wrapped confirmed against a real Console F&O CSV export in September 2026
(docs/API_CONTRACT.md, section 2): the same 14 columns in the same order, quantities and prices
written with 6 decimal places, execution times as YYYY-MM-DDTHH:MM:SS in India time with no offset,
segment FO, exchange NSE or BSE, and expiry_date present even for weekly contracts. The equity
layout is the same without expiry_date, which that project states for every other segment.

Console's XLSX export is different (a preamble above the header, Title Case headers starting in
column B), so download the CSV. Any other set of columns is refused; if Zerodha changes its columns,
add the new layout as a new version rather than loosening the check.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime

from arth_engine.errors import RowError
from arth_engine.kernel import money
from arth_engine.kernel.ids import record_id
from arth_engine.model import RawRow, SourceLocation

from ..keys import InstrumentKeyError, derivative_key, equity_key, parse_derivative_symbol
from ..model import Trade

KIND = "zerodha.tradebook"
VERSION = "0.1.0"

_COMMON = (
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
)
EQ_LAYOUT = "zerodha.tradebook.eq/v1"
FO_LAYOUT = "zerodha.tradebook.fo/v1"
LAYOUTS = {
    frozenset(_COMMON): EQ_LAYOUT,
    frozenset(_COMMON + ("expiry_date",)): FO_LAYOUT,
}
_SEGMENT = {EQ_LAYOUT: "EQ", FO_LAYOUT: "FO"}

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_TIME = re.compile(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})")
IST = "+05:30"
_SIDES = {"buy": "BUY", "sell": "SELL"}


def _decode(blob: bytes) -> str | None:
    try:
        return blob.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def _header(blob: bytes) -> list[str] | None:
    text = _decode(blob)
    if text is None:
        return None
    try:
        first = next(csv.reader(io.StringIO(text, newline="")))
    except (StopIteration, csv.Error):
        return None
    return [name.strip().lower() for name in first]


def _date(text: str) -> date:
    """One date format only: YYYY-MM-DD. Anything else, such as 07/04/2025, is refused."""
    if not _DATE.fullmatch(text):
        raise ValueError(f"{text!r} is not a YYYY-MM-DD date")
    return date.fromisoformat(text)


def _time(text: str) -> str:
    """Execution time as written by Zerodha (India time, no offset), stated with +05:30."""
    match = _TIME.fullmatch(text)
    if not match:
        raise ValueError(f"{text!r} is not a YYYY-MM-DDTHH:MM:SS time")
    stamp = f"{match.group(1)}T{match.group(2)}"
    datetime.fromisoformat(stamp)  # refuses impossible times such as 25:61:00
    return stamp + IST


class ZerodhaTradebook:
    kind = KIND
    version = VERSION

    def detect(self, blob: bytes) -> str | None:
        """The layout version, or None if this is not a tradebook layout we know."""
        header = _header(blob)
        if not header or len(set(header)) != len(header):
            return None
        return LAYOUTS.get(frozenset(header))

    def explain(self, blob: bytes) -> str:
        """Why detect() said no, in terms a person can act on."""
        header = _header(blob)
        if header is None:
            return "not a UTF-8 CSV file"
        if not header or header == [""]:
            return "the file is empty"
        if len(set(header)) != len(header):
            return "a column name appears twice"
        columns = set(header)
        closest = min(LAYOUTS, key=lambda known: (len(known ^ columns), LAYOUTS[known]))
        missing = ", ".join(sorted(closest - columns)) or "none"
        unexpected = ", ".join(sorted(columns - closest)) or "none"
        return f"closest known layout {LAYOUTS[closest]}; missing columns: {missing}; unexpected columns: {unexpected}"

    def parse(self, blob: bytes, layout: str, document_sha256: str, name: str) -> list[RawRow]:
        """Every row exactly as written, with its line number. Blank lines are skipped."""
        text = _decode(blob)
        assert text is not None
        reader = csv.reader(io.StringIO(text, newline=""))
        header = [column.strip().lower() for column in next(reader)]
        rows: list[RawRow] = []
        for fields in reader:
            line = reader.line_num
            if not fields or all(not value.strip() for value in fields):
                continue
            if len(fields) != len(header):
                raise RowError(name, line, None, f"has {len(fields)} cells but the header has {len(header)}")
            rows.append(
                RawRow(
                    id=record_id("raw", document_sha256, None, line),
                    kind=KIND,
                    source=SourceLocation(document_sha256, None, line),
                    cells=tuple(zip(header, fields)),
                )
            )
        return rows

    def map(self, rows: list[RawRow], layout: str, name: str) -> list[Trade]:
        segment = _SEGMENT[layout]
        return [self._trade(row, segment, name) for row in rows]

    def _trade(self, row: RawRow, segment: str, name: str) -> Trade:
        cells = dict(row.cells)
        line = row.source.row

        def value(column: str) -> str:
            text = cells[column].strip()
            if not text:
                raise RowError(name, line, column, "is empty")
            return text

        def read(column: str, convert):
            try:
                return convert(value(column))
            except RowError:
                raise
            except (ValueError, InstrumentKeyError) as exc:
                raise RowError(name, line, column, str(exc)) from exc

        row_segment = value("segment").upper()
        if row_segment != segment:
            raise RowError(name, line, "segment", f"{row_segment!r} in a {segment} tradebook")
        exchange = value("exchange").upper()
        side = _SIDES.get(value("trade_type").lower())
        if side is None:
            raise RowError(name, line, "trade_type", f"{cells['trade_type']!r} is neither buy nor sell")

        quantity = read("quantity", money.parse_quantity)
        if quantity <= 0:
            raise RowError(name, line, "quantity", "must be more than zero")
        price = read("price", lambda text: money.fix_scale(money.parse_decimal(text), money.PRICE))
        if price < 0:
            raise RowError(name, line, "price", "must not be negative")

        trade_date = read("trade_date", _date)
        trade_time = read("order_execution_time", _time)
        symbol = value("symbol").upper()

        if segment == "FO":
            expiry = read("expiry_date", _date)
            parts = read("symbol", lambda text: parse_derivative_symbol(text, expiry))
            instrument_key = read("exchange", lambda text: derivative_key(text, parts))
            expiry_date: str | None = expiry.isoformat()
        else:
            instrument_key = read("symbol", lambda text: equity_key(exchange, text))
            expiry_date = None

        return Trade(
            id=record_id("trade", row.source.document_sha256, row.source.page, line),
            raw_row_id=row.id,
            trade_id=value("trade_id"),
            order_id=value("order_id"),
            instrument_key=instrument_key,
            symbol=symbol,
            isin=cells.get("isin", "").strip() or None,
            exchange=exchange,
            segment=segment,
            side=side,
            quantity=quantity,
            price=price,
            trade_date=trade_date.isoformat(),
            trade_time=trade_time,
            expiry_date=expiry_date,
            settlement_date=None,
            source=row.source,
        )
