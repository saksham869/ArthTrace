"""Writing working papers: shared by every pack that writes one.

A tab is written row by row in Arial, with a bold grey header row for tables and each tab fitted to
the page width. Saving fixes the document times and every zip entry's time, so the same run always
gives the same bytes. Moved here from the ITR-3 workbook when the second working paper needed it.
"""
from __future__ import annotations

import io
import re
import zipfile
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from ..kernel import holders
from ..kernel.ids import short
from ..model import StatementMap

FONT = "Arial"
MONEY = "#,##0.00;-#,##0.00;0.00"
PRICE = "#,##0.00####"
WHOLE = "#,##0"
DAY = "dd-mmm-yyyy"
FIXED_TIME = datetime(2000, 1, 1)
HEADER_FILL = PatternFill("solid", fgColor="E7E6E6")

Checkpoint = tuple[str, str, Decimal]  # sheet, cell, the engine's value


class Sheet:
    """A tab written row by row, in Arial, with a bold grey header row for tables."""

    def __init__(self, workbook: Workbook, title: str, widths: dict[str, int] | None = None):
        self.ws = workbook.create_sheet(title)
        self.title = title
        for column, width in (widths or {}).items():
            self.ws.column_dimensions[column].width = width
        # Printed or saved as PDF, each tab fits the page width.
        self.ws.sheet_properties.pageSetUpPr.fitToPage = True
        self.ws.page_setup.fitToWidth = 1
        self.ws.page_setup.fitToHeight = 0
        self.ws.page_setup.orientation = "landscape"

    def row(self, values: list, *, bold: bool = False, header: bool = False, formats: dict[int, str] | None = None) -> int:
        self.ws.append(values)
        number = self.ws.max_row
        for index, cell in enumerate(self.ws[number], start=1):
            cell.font = Font(name=FONT, size=10, bold=bold or header)
            if header:
                cell.fill = HEADER_FILL
                cell.alignment = Alignment(wrap_text=True, vertical="top")
            if formats and index in formats:
                cell.number_format = formats[index]
        return number

    def blank(self) -> None:
        self.row([])


def where_text(page: int | None, row: int) -> str:
    """A place in a file, for people: a PDF's page and line, or a CSV's or a workbook's row."""
    return f"row {row}" if page is None else f"page {page}, line {row}"


def place_text(place: dict[str, Any], names: dict[str, str]) -> str:
    """A line a finding points at, for people: its file, its page and line (a CSV's row), and its role."""
    sha = place["document_sha256"]
    role = f" ({place['role']})" if place.get("role") else ""
    return f"{names.get(sha, short(sha))} {where_text(place.get('page'), place['row'])}{role}"


def holder_rows(sheet: Sheet, summary: dict[str, Any] | None, names: dict[str, str]) -> None:
    """The holder check on a Sources tab: where each file names its holder, and which holder that is. The
    values stay in the files; the CA reads them at the page and line given."""
    sheet.row(["Holder detail", "File", "Where", "Holder"], header=True)
    marks = [(item, mark) for item in (summary or {}).get("documents", []) for mark in item["marks"]]
    for item, mark in sorted(marks, key=lambda pair: (names.get(pair[0]["document_sha256"], ""), pair[1]["row"])):
        sha = item["document_sha256"]
        holder = short(item["holder"] or "")
        sheet.row([mark["label"], names.get(sha, short(sha)), where_text(mark["page"], mark["row"]), holder])
    sheet.row([holders.summary_text(summary), "", "", ""])  # with no marks, this says so


def map_rows(sheet: Sheet, used: tuple[StatementMap, ...]) -> None:
    """The maps that read the run's files, on a Sources tab: each one's id and version, its hash, what it reads
    and the CA who confirmed it. Nothing is written when every file was read by an adapter of its own."""
    if not used:
        return
    sheet.row(["Map", "SHA-256", "Reads", "Confirmed by"], header=True)
    for item in used:
        confirmed = f"{item.confirmed_by} on {item.confirmed_on}"
        sheet.row([f"{item.id} v{item.version}", item.sha256, item.definition["title"], confirmed])
    sheet.blank()


def ref(sheet: str, column: str, row: int) -> str:
    return f"'{sheet}'!{column}{row}" if " " in sheet else f"{sheet}!{column}{row}"


def new_workbook() -> Workbook:
    workbook = Workbook()
    workbook.remove(workbook.active)
    return workbook


def save(workbook: Workbook, path: Path) -> None:
    """Saves with fixed document and zip times, so equal runs give equal bytes."""
    workbook.properties.creator = "ArthTrace"
    workbook.properties.created = FIXED_TIME
    workbook.properties.modified = FIXED_TIME
    buffer = io.BytesIO()
    workbook.save(buffer)
    path.write_bytes(steady(buffer.getvalue()))


_TIMES = re.compile(rb"(<dcterms:(?:created|modified)[^>]*>)[^<]*(</dcterms:(?:created|modified)>)")


def steady(blob: bytes) -> bytes:
    """Rewrite the zip with fixed entry times and fixed document times, so equal runs give equal bytes."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(blob)) as source, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "docProps/core.xml":
                data = _TIMES.sub(rb"\g<1>2000-01-01T00:00:00Z\g<2>", data)
            info = zipfile.ZipInfo(item.filename, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            target.writestr(info, data)
    return out.getvalue()
