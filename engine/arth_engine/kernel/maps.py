"""Statement maps: a CA of the firm writes down, once, how to read a statement layout ArthTrace has no
adapter for (a kernel tool).

A map names the header row the file prints, the column that holds each field the workflow needs, and
how the file writes its dates and numbers. The pack says what the fields mean (workflow.MapKind): a
bank statement's date, narration, debit, credit and balance, say. One map is one layout, such as one
bank's download of a savings account:

    {
      "format": "arthtrace.statement_map/v1",
      "id": "example-bank-savings", "version": 1, "kind": "bank.statement",
      "title": "Example Bank (made up): savings account download", "currency": "INR",
      "header": ["Txn Date", "Value Date", "Description", "Ref No./Cheque No.", "Debit", "Credit", "Balance"],
      "columns": {"date": "Txn Date", "value_date": "Value Date", "narration": "Description",
                  "reference": "Ref No./Cheque No.", "debit": "Debit", "credit": "Credit", "balance": "Balance"},
      "dates": "DD/MM/YYYY", "numbers": "1,23,456.78", "order": "oldest first",
      "end": ["Statement Summary"], "balance_marks": {"Cr": "plus", "Dr": "minus"},
      "confirmed_by": "CA-01", "confirmed_on": "2026-12-23"
    }

The file, a CSV file or an Excel workbook, .xlsx or .xls (kernel/templates.py), must print that header exactly, in
that order, spaces and capitals aside, within its first MAX_PREAMBLE rows; the rows above it, such
as the bank's name, the account and the period, are not read. Every row under the header is a line,
until a row whose first cell starts with an end marker; a row repeating the header, as on a new
page, is passed over. A row that does not fit is refused at its row, naming the file's own column,
never skipped.

Dates are written in the one format the map declares. A date cell in a workbook reads as YYYY-MM-DD
and is accepted too, since it cannot mean two days; a two-digit year is read as 20YY. Numbers are
grouped in the one style the map declares: under 1,23,456.78 a comma must sit where Indian grouping
puts it, so 1,234,567.00 is refused, while a number with no commas, as a workbook's number cell
reads, cannot be misread and is accepted in every style.

A map never changes: a changed map is a new version. Its hash covers the definition, not who
confirmed it or when, and a run records each map that read one of its files, so a new version gives
a new run and the runs before it stay as they were.

The kind of document says which parts a map of it gives (workflow.MapKind): a bank statement's map
gives the account's currency and the order its lines follow; a dividend list's gives no order, and
its currency only when the file prints none. The format leaves those parts optional, and each
kind's check refuses a map that leaves out what it needs or gives what it does not read.
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from ..errors import CaseFileError, RowError
from ..model import StatementMap
from . import templates, xlsx
from .canonical import digest

FORMAT = "arthtrace.statement_map/v1"
MAX_PREAMBLE = 30  # rows a file may print above its header: the bank's name, the account, the period
ORDERS = ("oldest first", "newest first")
_DEFINITION = ("format", "id", "version", "kind", "title", "currency", "header", "columns", "dates", "numbers", "order",
               "end", "balance_marks", "sides")  # fmt: skip
_OPTIONAL = {"end": [], "balance_marks": {}, "sides": {}, "order": "", "currency": ""}  # absent reads, and hashes, as empty
_ENVELOPE = ("confirmed_by", "confirmed_on", "note")
_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,62}")
_KIND = re.compile(r"[a-z][a-z0-9_.]{0,62}")
_FIELD = re.compile(r"[a-z][a-z_]{0,31}")
_CURRENCY = re.compile(r"[A-Z]{3}")
_MARK = re.compile(r"[A-Za-z]{1,10}")
_REFERENCE = re.compile(r"[A-Za-z0-9._-]{1,32}")  # a CA's reference, such as CA-01: no spaces, so never a name
_MONTHS = {name: number for number, name in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep",
                                                       "oct", "nov", "dec"), start=1)}  # fmt: skip
DATE_FORMATS = {
    "DD/MM/YYYY": (re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})"), "dmy"),
    "DD-MM-YYYY": (re.compile(r"(\d{1,2})-(\d{1,2})-(\d{4})"), "dmy"),
    "DD.MM.YYYY": (re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})"), "dmy"),
    "DD/MM/YY": (re.compile(r"(\d{1,2})/(\d{1,2})/(\d{2})"), "dmy"),
    "DD-MM-YY": (re.compile(r"(\d{1,2})-(\d{1,2})-(\d{2})"), "dmy"),
    "DD-MMM-YYYY": (re.compile(r"(\d{1,2})-([A-Za-z]{3})-(\d{4})"), "dmy"),
    "DD-MMM-YY": (re.compile(r"(\d{1,2})-([A-Za-z]{3})-(\d{2})"), "dmy"),
    "DD MMM YYYY": (re.compile(r"(\d{1,2}) ([A-Za-z]{3}) (\d{4})"), "dmy"),
    "YYYY-MM-DD": (re.compile(r"(\d{4})-(\d{2})-(\d{2})"), "ymd"),
    "MM/DD/YYYY": (re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})"), "mdy"),
}
NUMBER_STYLES = {  # the grouping a number with commas must follow; None: no commas at all
    "1,23,456.78": re.compile(r"\d{1,2}(?:,\d{2})*,\d{3}(?:\.\d+)?"),
    "123,456.78": re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?"),
    "123456.78": None,
}
_PLAIN = re.compile(r"\d+(?:\.\d+)?")
_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})(?:T\d{2}:\d{2}:\d{2})?")  # a workbook's date cell, with its time if any


class NotThisLayout(ValueError):
    """A file the map does not fit, and why."""


def parse(raw: Any, where: str) -> StatementMap:
    """A map from its JSON, every part checked; raises CaseFileError naming what is wrong."""

    def refuse(message: str) -> CaseFileError:
        return CaseFileError(f"{where}: {message}")

    if not isinstance(raw, dict):
        raise refuse("a map is a JSON object")
    unknown = sorted(set(raw) - set(_DEFINITION) - set(_ENVELOPE))
    if unknown:
        raise refuse(f"{', '.join(unknown)} is not part of a map; its parts are {', '.join(_DEFINITION + _ENVELOPE)}")
    missing = [key for key in _DEFINITION + _ENVELOPE[:2] if key not in raw and key not in _OPTIONAL]
    if missing:
        raise refuse(f"the map has no {', '.join(missing)}")
    if raw["format"] != FORMAT:
        raise refuse(f"format is {raw['format']!r}; this engine reads maps in the format {FORMAT}")
    said = "id is lower-case letters, digits, dots, dashes and underscores, such as example-bank-savings"
    _text(raw["id"], _ID, refuse, said)
    if not isinstance(raw["version"], int) or isinstance(raw["version"], bool) or raw["version"] < 1:
        raise refuse("version is a whole number from 1")
    _text(raw["kind"], _KIND, refuse, "kind names the document kind the map reads, such as bank.statement")
    if not isinstance(raw["title"], str) or not raw["title"].strip() or len(raw["title"]) > 200:
        raise refuse("title says, in at most 200 characters, what the map reads")
    currency = raw.get("currency", "")
    if currency != "":
        _text(currency, _CURRENCY, refuse, "currency is a three-letter code, such as INR")
    header = raw["header"]
    if not isinstance(header, list) or not 1 <= len(header) <= 100 or not all(
        isinstance(title, str) and title.strip() and len(title) <= 200 for title in header
    ):
        raise refuse("header lists the column titles the file prints, each as text, at most 100 of them")
    header = [title.strip() for title in header]
    keys = [title_key(title) for title in header]
    twice = sorted({title for title, key in zip(header, keys) if keys.count(key) > 1})
    if twice:
        raise refuse(f"the header has two columns titled {', '.join(twice)}, which a map cannot tell apart")
    columns = raw["columns"]
    if not isinstance(columns, dict) or not columns:
        raise refuse("columns names, for each field, the header title of the column that holds it")
    for field, title in columns.items():
        if not _FIELD.fullmatch(field):
            raise refuse(f"{field!r} is not a field name: lower-case letters and underscores")
        if not isinstance(title, str) or title.strip() not in header:
            raise refuse(f"the column for {field} is {title!r}, which is not in the header")
    titles = [title.strip() for title in columns.values()]
    shared = sorted({title for title in titles if titles.count(title) > 1})
    if shared:
        raise refuse(f"{', '.join(shared)} holds two fields; each field has its own column")
    if not isinstance(raw["dates"], str) or raw["dates"] not in DATE_FORMATS:
        raise refuse(f"dates is {raw['dates']!r}; a map's dates are one of {', '.join(DATE_FORMATS)}")
    if not isinstance(raw["numbers"], str) or raw["numbers"] not in NUMBER_STYLES:
        raise refuse(f"numbers is {raw['numbers']!r}; a map's numbers are one of {', '.join(NUMBER_STYLES)}")
    order = raw.get("order", "")
    if not isinstance(order, str) or (order and order not in ORDERS):
        raise refuse(f"order is {order!r}: the statement lists its lines {' or '.join(ORDERS)}")
    end = raw.get("end", [])
    texts = isinstance(end, list) and all(isinstance(item, str) and item.strip() and len(item) <= 200 for item in end)
    if not texts or len(end) > 20:
        raise refuse("end lists the texts that start the rows after the table, such as Statement Summary, at most 20")
    marks = raw.get("balance_marks", {})
    if not isinstance(marks, dict) or len(marks) > 4 or not all(
        isinstance(mark, str) and _MARK.fullmatch(mark) and sign in ("plus", "minus") for mark, sign in marks.items()
    ):
        raise refuse('balance_marks gives each letter mark after a balance its sign, such as {"Cr": "plus", "Dr": "minus"}')
    sides = raw.get("sides", {})
    if not isinstance(sides, dict) or len(sides) > 6 or not all(
        isinstance(marker, str) and marker.strip() and len(marker) <= 20 and isinstance(side, str) and side.strip()
        for marker, side in sides.items()
    ):
        raise refuse('sides gives each marker in a side column its meaning, such as {"DR": "debit", "CR": "credit"}')
    by, on, note = raw["confirmed_by"], raw["confirmed_on"], raw.get("note", "")
    _text(by, _REFERENCE, refuse, "confirmed_by is the CA's reference, such as a membership number: letters, digits, "
          "dot, dash or underscore, never a name")  # fmt: skip
    try:
        date.fromisoformat(on if isinstance(on, str) and len(on) == 10 else "")
    except ValueError:
        raise refuse("confirmed_on is the day the CA confirmed the map, as YYYY-MM-DD") from None
    if not isinstance(note, str) or len(note) > 500:
        raise refuse("note is text of at most 500 characters")
    definition = {key: json.loads(json.dumps(raw.get(key, _OPTIONAL.get(key)))) for key in _DEFINITION}
    definition.update(
        title=raw["title"].strip(),
        header=header,
        columns={field: title.strip() for field, title in columns.items()},
        end=[item.strip() for item in end],
        sides={marker.strip(): side.strip() for marker, side in sides.items()},
    )
    return StatementMap(raw["id"], raw["version"], raw["kind"], definition, digest(definition), by, on, note.strip())


def _text(value: Any, pattern: re.Pattern[str], refuse, said: str) -> None:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise refuse(said)


def title_key(text: str) -> str:
    """A column title as maps compare it: spaces and capitals aside."""
    return "".join(text.split()).casefold()


@dataclass(frozen=True)
class Table:
    """Where a map finds its table in a file: the header row, then the lines under it."""

    form: str  # templates.CSV, XLSX or XLS
    header_row: int
    titles: tuple[str, ...]  # the header as the file prints it
    rows: tuple[tuple[int, tuple[str, ...]], ...]  # every line between the header and the end, with its number
    end_row: int | None  # the row that starts what follows the table, if an end marker found one

    def records(self, name: str) -> Iterator[tuple[int, tuple[str, ...]]]:
        """Each line's number and its cells, one under each title. A value past the header's last column is
        refused at its row; empty cells past it, as a CSV's trailing commas make, are not values."""
        width = len(self.titles)
        for number, cells in self.rows:
            beyond = next((index for index in range(width, len(cells)) if cells[index].strip()), None)
            if beyond is not None:
                place = xlsx.column_name(beyond + 1) if self.form in templates.WORKBOOKS else str(beyond + 1)
                raise RowError(name, number, None, f"has a value in column {place}, past the header's last column")
            yield number, cells[:width] + ("",) * (width - len(cells))


def locate(blob: bytes, statement_map: StatementMap) -> Table:
    """The map's table in a file; raises NotThisLayout with the reason the map does not fit it."""
    try:
        found = templates.grid(blob)
    except templates.Unreadable as exc:
        raise NotThisLayout(str(exc)) from exc
    header = statement_map.definition["header"]
    wanted = tuple(title_key(title) for title in header)
    at = next((index for index, (_, cells) in enumerate(found.rows[:MAX_PREAMBLE]) if _keys(cells) == wanted), None)
    if at is None:
        raise NotThisLayout(f"its header row ({', '.join(header)}) is not in the file's first {MAX_PREAMBLE} rows")
    header_row, cells = found.rows[at]
    ends = [title_key(marker) for marker in statement_map.definition["end"]]
    lines: list[tuple[int, tuple[str, ...]]] = []
    end_row = None
    for number, row in found.rows[at + 1 :]:
        if _keys(row) == wanted:
            continue  # the header printed again, as at the top of a new page
        first = next((title_key(cell) for cell in row if cell.strip()), "")
        if any(first.startswith(marker) for marker in ends):
            end_row = number
            break
        lines.append((number, row))
    return Table(found.form, header_row, tuple(cell.strip() for cell in cells[: len(header)]), tuple(lines), end_row)


def _keys(cells: tuple[str, ...]) -> tuple[str, ...]:
    keys = [title_key(cell) for cell in cells]
    while keys and not keys[-1]:
        keys.pop()
    return tuple(keys)


def read_date(text: str, written: str) -> str:
    """A date as YYYY-MM-DD, from the format a map declares or from a workbook's date cell. Raises ValueError."""
    stripped = text.strip()
    iso = _ISO.fullmatch(stripped)
    if iso:
        year_text, month_text, day_text = iso.groups()
    else:
        pattern, order = DATE_FORMATS[written]
        found = pattern.fullmatch(stripped)
        if found is None:
            raise ValueError(f"{text!r} is not a date written {written}")
        if order == "ymd":
            year_text, month_text, day_text = found.groups()
        elif order == "mdy":
            month_text, day_text, year_text = found.groups()
        else:
            day_text, month_text, year_text = found.groups()
    month = _MONTHS.get(month_text.casefold(), 0) if month_text.isalpha() else int(month_text)
    if not month:
        raise ValueError(f"{text!r} is not a date written {written}: {month_text!r} is not a month")
    year, day = int(year_text) + (2000 if len(year_text) == 2 else 0), int(day_text)
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        raise ValueError(f"{text!r} is not a real date") from None


def read_number(text: str, style: str) -> Decimal:
    """A number grouped as the map declares, or with no commas at all. Raises ValueError."""
    stripped = text.strip()
    negative = stripped.startswith("-")
    body = stripped[1:] if negative else stripped
    grouped = NUMBER_STYLES[style]
    if _PLAIN.fullmatch(body):
        value = Decimal(body)
    elif grouped is not None and grouped.fullmatch(body):
        value = Decimal(body.replace(",", ""))
    else:
        raise ValueError(f"{text!r} is not a number written {style}")
    return -value if negative else value


def read_marked(text: str, style: str, marks: Mapping[str, str]) -> Decimal:
    """A balance, with the letter mark the map declares after it, such as 1,20,000.00 Cr, or without one."""
    stripped = text.strip()
    for mark in sorted(marks, key=len, reverse=True):
        if stripped.casefold().endswith(mark.casefold()):
            body = stripped[: -len(mark)].rstrip()
            if body.startswith("-"):
                raise ValueError(f"{text!r} has both a minus sign and the mark {mark}")
            value = read_number(body, style)
            return value if marks[mark] == "plus" else -value
    return read_number(stripped, style)
