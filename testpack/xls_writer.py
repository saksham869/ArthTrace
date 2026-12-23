"""Excel 97-2003 workbooks (.xls) for the test pack, written part by part with no spreadsheet library, so
they are the same bytes on every machine.

An .xls file is an OLE compound file, a small file system inside one file, holding a stream named
Workbook: the BIFF8 records Excel 97 to 2003 wrote. This writes the few records a reader needs: the
workbook's fonts, its date format and cell styles, one record per sheet, then each sheet's cells. Text is
a LABEL record, a number a NUMBER record, a date a NUMBER under a date style, TRUE and FALSE a BOOLERR
record. The stream is kept at 4,096 bytes or more, so it sits in the file's regular sectors and the file
needs no mini stream. A workbook "locked with a password" carries the FILEPASS record that says so, with
nothing encrypted: enough for a reader to refuse it.

    workbook(rows, sheet="Statement")                    one sheet
    workbook(sheets=[("A", rows, False), ("B", rows, True)])   several, the third value hiding a sheet
"""
from __future__ import annotations

import struct
from datetime import date, datetime

_SECTOR = 512
_ENDOFCHAIN, _FREESECT, _FATSECT, _NOSTREAM = 0xFFFFFFFE, 0xFFFFFFFF, 0xFFFFFFFD, 0xFFFFFFFF
_DATE_FORMAT = 164  # the workbook's own format, yyyy-mm-dd unless a test asks for another
_PLAIN, _DATE, _BUILTIN_DATE = 15, 16, 17  # cell styles: General, yyyy-mm-dd, and Excel's built-in date format 14


def workbook(
    rows: list[list[object]] | None = None,
    sheet: str = "Sheet1",
    *,
    sheets: list[tuple[str, list[list[object]], bool]] | None = None,
    date1904: bool = False,
    password: bool = False,
    builtin_dates: bool = False,
    date_format: str = "yyyy-mm-dd",
) -> bytes:
    """The workbook's bytes. A value is text, a number, a date or datetime, or a bool; None or "" leaves the
    cell empty. builtin_dates puts dates under Excel's built-in format 14 instead of the workbook's own,
    whose code date_format gives."""
    listed = sheets if sheets is not None else [(sheet, rows or [], False)]
    bodies = [_sheet(cells, date1904, builtin_dates) for _, cells, _ in listed]
    offsets, at = [], len(_globals(listed, [0] * len(listed), date1904, password, date_format))
    for body in bodies:
        offsets.append(at)
        at += len(body)
    stream = _globals(listed, offsets, date1904, password, date_format) + b"".join(bodies)
    stream += bytes(max(0, 4096 - len(stream)))
    stream += bytes(-len(stream) % _SECTOR)
    return _compound(stream)


def _record(kind: int, payload: bytes) -> bytes:
    return struct.pack("<HH", kind, len(payload)) + payload


def _unicode(text: str, size: str = "H") -> bytes:
    """An XLUnicodeString (its length in two bytes) or a ShortXLUnicodeString (in one), as UTF-16."""
    return struct.pack(f"<{size}B", len(text), 1) + text.encode("utf-16-le")


def _bof(kind: int) -> bytes:
    return _record(0x0809, struct.pack("<HHHHII", 0x0600, kind, 0x0DBB, 0x07CC, 0, 6))


def _xf(format_key: int, style: bool) -> bytes:
    kinds = 0xFFF5 if style else 0x0001  # a style, or a cell style whose parent is style 0
    return _record(0x00E0, struct.pack("<HHHBBBBIIH", 0, format_key, kinds, 0x20, 0, 0, 0, 0, 0, 0x20C0))


def _globals(
    listed: list[tuple[str, list[list[object]], bool]], offsets: list[int], date1904: bool, password: bool, date_format: str
) -> bytes:
    records = [_bof(0x0005)]
    if password:
        records.append(_record(0x002F, struct.pack("<HHH", 1, 1, 1) + bytes(48)))  # FILEPASS: RC4, says nothing more
    records.append(_record(0x0042, struct.pack("<H", 1200)))  # CODEPAGE: UTF-16
    records.append(_record(0x0022, struct.pack("<H", int(date1904))))  # DATEMODE
    font = _record(0x0031, struct.pack("<HHHHHBBBB", 200, 0, 0x7FFF, 400, 0, 0, 0, 0, 0) + _unicode("Arial", "B"))
    records.extend([font] * 4)
    records.append(_record(0x041E, struct.pack("<H", _DATE_FORMAT) + _unicode(date_format)))
    records.extend(_xf(0, True) for _ in range(15))
    records.extend([_xf(0, False), _xf(_DATE_FORMAT, False), _xf(14, False)])
    records.append(_record(0x0293, struct.pack("<HBB", 0x8000, 0, 0xFF)))  # STYLE: Normal, on style 0
    for (name, _, hidden), offset in zip(listed, offsets):
        records.append(_record(0x0085, struct.pack("<IBB", offset, int(hidden), 0) + _unicode(name, "B")))
    records.append(_record(0x000A, b""))
    return b"".join(records)


def _serial(value: date, date1904: bool) -> float:
    """A date as Excel's day number: from 1 January 1904, or in the 1900 system, as Excel counts after February 1900."""
    start = date(1904, 1, 1) if date1904 else date(1899, 12, 30)
    if isinstance(value, datetime):
        return (value.date() - start).days + (value.hour * 3600 + value.minute * 60 + value.second) / 86_400
    return (value - start).days


def _sheet(rows: list[list[object]], date1904: bool, builtin_dates: bool) -> bytes:
    width = max((len(row) for row in rows), default=0)
    out = _bof(0x0010) + _record(0x0200, struct.pack("<IIHHH", 0, len(rows), 0, width, 0))  # DIMENSIONS
    for row, values in enumerate(rows):
        for column, value in enumerate(values):
            if value is None or value == "":
                continue
            if isinstance(value, bool):
                out += _record(0x0205, struct.pack("<HHHBB", row, column, _PLAIN, int(value), 0))
            elif isinstance(value, date):
                style = _BUILTIN_DATE if builtin_dates else _DATE
                out += _record(0x0203, struct.pack("<HHHd", row, column, style, _serial(value, date1904)))
            elif isinstance(value, (int, float)):
                out += _record(0x0203, struct.pack("<HHHd", row, column, _PLAIN, float(value)))
            else:
                out += _record(0x0204, struct.pack("<HHH", row, column, _PLAIN) + _unicode(str(value)))
    return out + _record(0x000A, b"")


def _entry(name: str, kind: int, child: int = _NOSTREAM, start: int = 0, size: int = 0) -> bytes:
    """One 128-byte directory entry: the root (kind 5), a stream (2) or an unused slot (0)."""
    encoded = name.encode("utf-16-le") + b"\0\0" if name else b""
    return (
        encoded.ljust(64, b"\0")
        + struct.pack("<HBB", len(encoded), kind, 1)
        + struct.pack("<III", _NOSTREAM, _NOSTREAM, child)
        + bytes(16)  # class id
        + struct.pack("<I", 0)  # state bits
        + bytes(16)  # created and modified: left empty, so the bytes never change
        + struct.pack("<IQ", start, size)
    )


def _compound(stream: bytes) -> bytes:
    """The OLE compound file: a header, the Workbook stream's sectors, the sector table and the directory."""
    sectors = len(stream) // _SECTOR
    tables = 1
    while sectors + tables + 1 > tables * (_SECTOR // 4):
        tables += 1
    if tables > 109:
        raise ValueError("the workbook is too large for this writer")
    directory = sectors + tables
    chain = [index + 1 for index in range(sectors - 1)] + [_ENDOFCHAIN] + [_FATSECT] * tables + [_ENDOFCHAIN]
    chain += [_FREESECT] * (tables * (_SECTOR // 4) - len(chain))
    listed = [sectors + index for index in range(tables)] + [_FREESECT] * (109 - tables)
    header = (
        bytes.fromhex("d0cf11e0a1b11ae1")
        + bytes(16)
        + struct.pack("<HHHHH", 0x003E, 0x0003, 0xFFFE, 9, 6)
        + bytes(6)
        + struct.pack("<IIIIIIIII", 0, tables, directory, 0, 4096, _ENDOFCHAIN, 0, _ENDOFCHAIN, 0)
        + struct.pack("<109I", *listed)
    )
    entries = _entry("Root Entry", 5, child=1, start=_ENDOFCHAIN) + _entry("Workbook", 2, start=0, size=len(stream))
    entries += _entry("", 0) * 2
    return header + stream + struct.pack(f"<{len(chain)}I", *chain) + entries
