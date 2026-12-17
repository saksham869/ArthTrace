"""Made-up PDFs for the engine's PDF reader, written byte by byte here (no PDF library), so every
machine gets the same files.

    STATEMENT   Example Global Brokerage's dividend statement for 2025-26, on two pages: the three
                dividends of fsi_samples.py, the table header on both pages, page footers, totals by
                currency, and a diagonal MADE-UP watermark that the reader must leave out. At the
                sample SBI rates it gives what the CSV schedule gives: US 13,261.18, GB 8,420.00.
    LOCKED      the same statement, which opens only with the password 1234 (RC4, 40-bit)
    SCANNED     one page holding only a picture and no text, as a scan would
    OTHER       a PDF from the same made-up platform in a layout no adapter knows
    TAMPERED    the statement with one gross amount changed, so its own totals no longer agree

Example Global Brokerage is made up: no real company issued these statements.

    python3 testpack/pdf_samples.py    writes them to testpack/out/pdf
"""
from __future__ import annotations

import csv
import hashlib
import io
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import fsi_samples

A4 = (595, 842)
PAD = bytes.fromhex("28BF4E5E4E758A4164004E56FFFA01082E2E00B6D0683E802F0CA9FE6453697A")  # PDF spec, Algorithm 3.2
PASSWORD = "1234"

# Helvetica's widths per 1000 em (Adobe's metrics; Arial's are the same), for text placed by its right
# edge or its middle. Digits, commas and full stops are the same width in Helvetica-Bold.
_WIDTHS = {
    **dict(zip(" !\"#$%&'()*+,-./", (278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278))),
    **{str(digit): 556 for digit in range(10)},
    **dict(zip(":;<=>?@", (278, 278, 584, 584, 584, 556, 1015))),
    **dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", (667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833,
                                              722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611))),
    **dict(zip("[\\]^_`", (278, 278, 278, 469, 556, 333))),
    **dict(zip("abcdefghijklmnopqrstuvwxyz", (556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833,
                                              556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500))),
    **dict(zip("{|}~", (334, 260, 334, 584))),
}  # fmt: skip

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")  # not the locale's
TITLE = "Example Global Brokerage"
SUBTITLE = "Dividend and withholding statement"
FOOTER = "Made-up statement for ArthTrace tests. Not issued by any real company."
# Column title, x of the title, and where values sit: ("left", x) or ("right", right edge).
COLUMNS = (
    ("Pay date", 50, ("left", 50)),
    ("Security", 118, ("left", 118)),
    ("ISIN", 238, ("left", 238)),
    ("Country", 318, ("left", 318)),
    ("Currency", 372, ("left", 372)),
    ("Gross", 436, ("right", 470)),
    ("Tax withheld", 492, ("right", 545)),
)


def _num(value: float) -> bytes:
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return (text if text not in ("", "-0") else "0").encode("ascii")


def _escape(text: str) -> bytes:
    data = text.encode("latin-1")
    return data.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _width(text: str, size: float) -> float:
    return sum(_WIDTHS[char] for char in text) * size / 1000


def _text(font: str, size: float, x: float, y: float, text: str, align: str = "left") -> bytes:
    if align == "right":
        x -= _width(text, size)
    return b"BT /%s %s Tf 1 0 0 1 %s %s Tm (%s) Tj ET\n" % (font.encode(), _num(size), _num(x), _num(y), _escape(text))


def _rule(y: float) -> bytes:
    return b"0.5 w 50 %s m 545 %s l S\n" % (_num(y), _num(y))


def _watermark() -> bytes:
    return b"q 0.85 g BT /F2 72 Tf 0.7071 0.7071 -0.7071 0.7071 150 260 Tm (MADE-UP) Tj ET Q\n"


def _footer(page: int, pages: int) -> bytes:
    return _text("F1", 8, 50, 40, FOOTER) + _text("F1", 8, 500, 40, f"Page {page} of {pages}")


def _header(y: float) -> bytes:
    return b"".join(_text("F2", 9, x, y, title) for title, x, _ in COLUMNS) + _rule(y - 6)


def _row(y: float, cells: tuple[str, ...], font: str = "F1") -> bytes:
    out = b""
    for cell, (_, _, (align, x)) in zip(cells, COLUMNS):
        if cell:
            out += _text(font, 9, x, y, cell, align)
    return out


def dividend_rows() -> list[tuple[str, ...]]:
    """The dividends of fsi_samples.py as the statement prints them: '15 Sep 2025', '1,234.56'."""
    rows = []
    for item in csv.DictReader(io.StringIO(fsi_samples.DIVIDENDS.decode("utf-8"))):
        paid = date.fromisoformat(item["pay_date"])
        rows.append(
            (
                f"{paid.day} {MONTHS[paid.month - 1]} {paid.year}",
                item["payer"],
                item["isin"],
                item["country"],
                item["currency"],
                f"{Decimal(item['gross']):,.2f}",
                f"{Decimal(item['tax_withheld']):,.2f}",
            )
        )
    return rows


def totals(rows: list[tuple[str, ...]]) -> list[tuple[str, str, str]]:
    """(currency, gross, tax withheld) per currency, in the order the currencies first appear."""
    sums: dict[str, list[Decimal]] = {}
    for row in rows:
        gross, tax = (Decimal(value.replace(",", "")) for value in row[5:7])
        sums.setdefault(row[4], [Decimal(0), Decimal(0)])
        sums[row[4]][0] += gross
        sums[row[4]][1] += tax
    return [(currency, f"{gross:,.2f}", f"{tax:,.2f}") for currency, (gross, tax) in sums.items()]


def statement_pages(rows: list[tuple[str, ...]], stated: list[tuple[str, str, str]]) -> list[bytes]:
    """Page 1: the title, the account, the header and the first two dividends. Page 2: the header
    again, the rest, and the totals by currency."""
    first = (
        _watermark()
        + _text("F2", 14, 50, 790, TITLE)
        + _text("F1", 11, 50, 772, SUBTITLE)
        + _text("F1", 9, 50, 750, "Account EX-0001 (made up)")
        + _text("F1", 9, 50, 737, "Period 1 April 2025 to 31 March 2026")
        + _text("F1", 9, 50, 724, "Amounts are in the currency each dividend was paid in.")
        + _header(696)
        + b"".join(_row(676 - 15 * i, row) for i, row in enumerate(rows[:2]))
        + _footer(1, 2)
    )
    y = 728
    second = (
        _watermark()
        + _text("F2", 11, 50, 790, TITLE)
        + _text("F1", 9, 50, 776, f"{SUBTITLE}, continued")
        + _header(748)
    )
    for row in rows[2:]:
        second += _row(y, row)
        y -= 15
    second += _rule(y + 4)
    for currency, gross, tax in stated:
        y -= 14
        second += _row(y, ("Total", "", "", "", currency, gross, tax), font="F2")
    second += _text("F1", 9, 50, y - 28, "Totals are by currency. Nothing on this statement is converted to rupees.")
    second += _footer(2, 2)
    return [first, second]


def _rc4(key: bytes, data: bytes) -> bytes:
    state = list(range(256))
    j = 0
    for i in range(256):
        j = (j + state[i] + key[i % len(key)]) % 256
        state[i], state[j] = state[j], state[i]
    out = bytearray()
    i = j = 0
    for byte in data:
        i = (i + 1) % 256
        j = (j + state[i]) % 256
        state[i], state[j] = state[j], state[i]
        out.append(byte ^ state[(state[i] + state[j]) % 256])
    return bytes(out)


def _md5(data: bytes) -> bytes:
    return hashlib.md5(data, usedforsecurity=False).digest()


def _security(user: str, owner: str, file_id: bytes, permissions: int = -4) -> tuple[bytes, bytes, bytes]:
    """The standard security handler, revision 2 (PDF 1.4 spec, Algorithms 3.2 to 3.4): O, U and the key."""

    def padded(password: str) -> bytes:
        return (password.encode("latin-1") + PAD)[:32]

    owner_entry = _rc4(_md5(padded(owner))[:5], padded(user))
    key = _md5(padded(user) + owner_entry + (permissions & 0xFFFFFFFF).to_bytes(4, "little") + file_id)[:5]
    return owner_entry, _rc4(key, PAD), key


def build(
    pages: list[bytes], *, image: bytes | None = None, password: str | None = None, size: tuple[int, int] = A4
) -> bytes:
    """A PDF 1.4 file: Helvetica and Helvetica-Bold, one content stream per page, an optional 8x8 grey
    picture called /Im1, and optional RC4 encryption with a user password. Pages are A4 unless a size
    (width and height in points) is given."""
    objects: dict[int, tuple[bytes, bytes | None]] = {
        1: (b"<< /Type /Catalog /Pages 2 0 R >>", None),
        3: (b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>", None),
        4: (b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>", None),
    }
    number = 5
    resources = b"<< /Font << /F1 3 0 R /F2 4 0 R >>"
    if image is not None:
        objects[number] = (
            b"<< /Type /XObject /Subtype /Image /Width 8 /Height 8 /ColorSpace /DeviceGray /BitsPerComponent 8 >>",
            image,
        )
        resources += b" /XObject << /Im1 %d 0 R >>" % number
        number += 1
    resources += b" >>"
    kids = []
    for content in pages:
        objects[number] = (b"<< >>", content)
        objects[number + 1] = (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Resources %s /Contents %d 0 R >>"
            % (size[0], size[1], resources, number),
            None,
        )
        kids.append(number + 1)
        number += 2
    objects[2] = (
        b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(b"%d 0 R" % kid for kid in kids), len(kids)),
        None,
    )
    file_id = _md5(b"arthtrace sample|" + b"|".join(pages) + (image or b""))
    key = encrypt = None
    if password is not None:
        owner_entry, user_entry, key = _security(password, "arthtrace-owner", file_id)
        encrypt = number
        objects[encrypt] = (
            b"<< /Filter /Standard /V 1 /R 2 /O <%s> /U <%s> /P -4 >>"
            % (owner_entry.hex().encode(), user_entry.hex().encode()),
            None,
        )
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = {}
    for index in sorted(objects):
        dictionary, data = objects[index]
        offsets[index] = len(out)
        out += b"%d 0 obj\n" % index
        if data is None:
            out += dictionary
        else:
            if key is not None:
                data = _rc4(_md5(key + index.to_bytes(3, "little") + b"\x00\x00")[:10], data)
            out += dictionary[:-2] + b"/Length %d >>\nstream\n" % len(data) + data + b"\nendstream"
        out += b"\nendobj\n"
    start = len(out)
    size = max(objects) + 1
    out += b"xref\n0 %d\n0000000000 65535 f \n" % size
    out += b"".join(b"%010d 00000 n \n" % offsets[index] for index in range(1, size))
    trailer = b"<< /Size %d /Root 1 0 R /ID [<%s> <%s>]" % (size, file_id.hex().encode(), file_id.hex().encode())
    if encrypt is not None:
        trailer += b" /Encrypt %d 0 R" % encrypt
    out += b"trailer\n" + trailer + b" >>\nstartxref\n%d\n%%%%EOF\n" % start
    return bytes(out)


ROWS = dividend_rows()
STATEMENT = build(statement_pages(ROWS, totals(ROWS)))
LOCKED = build(statement_pages(ROWS, totals(ROWS)), password=PASSWORD)
TAMPERED = build(statement_pages([ROWS[0], ROWS[1][:5] + ("123.54",) + ROWS[1][6:], *ROWS[2:]], totals(ROWS)))
SCANNED = build([b"q 400 0 0 500 100 200 cm /Im1 Do Q\n"], image=bytes(range(0, 256, 4)))
OTHER = build(
    [
        _text("F2", 14, 50, 790, TITLE)
        + _text("F1", 11, 50, 772, "Account summary")
        + _text("F1", 9, 50, 740, "Opening cash balance")
        + _text("F1", 9, 470, 740, "1,000.00", "right")
        + _text("F1", 8, 50, 40, FOOTER)
    ]
)
FILES = {
    "statement.pdf": STATEMENT,
    "statement-locked.pdf": LOCKED,
    "statement-tampered.pdf": TAMPERED,
    "scanned.pdf": SCANNED,
    "other.pdf": OTHER,
}


def write(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name, blob in FILES.items():
        (folder / name).write_bytes(blob)
    return folder


if __name__ == "__main__":
    where = write(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "out" / "pdf")
    print(f"Wrote {where}")
