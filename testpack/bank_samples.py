"""A made-up bank statement in ArthTrace's bank statement template, for reconciling the sample funds
ledger (ledger_samples.py) against the bank account its money moves through.

    BANK        2025-26 for the account the sample client pays the broker from: salary, rent and bills,
                the two deposits to the broker on the days the ledger shows them, and the three payouts
                from it a day after the ledger's withdrawals. Every ledger deposit and withdrawal has
                exactly one bank line.
    PROBLEMS    the same account with the 20,000.00 payout of 24 Sep 2025 missing, and a 15,000.00 rent
                payment on 2 Aug 2025, the day after the 15,000.00 deposit, so two bank lines fit it
    NAMED       BANK with the template's two holder columns filled on every line: the sample client's
                name and the account number as a bank prints it, most digits hidden
    OTHER       BANK as another made-up client's statement: the holder check tells it apart (E17)
    WORKBOOK    BANK as an Excel workbook a CA might keep: date cells shown as 01-04-2025, amounts as
                numbers with an empty cell for no debit or credit, and each balance a formula on the
                one above (=H2+G3-F3) with the result Excel saves, binary rounding and all
    WORKBOOK_XLS  BANK as an Excel 97-2003 workbook (.xls), as many banks still send one: the same values
    EXAMPLE     the same lines as the download of Example Bank, a bank made up for the test pack, in a
                layout of its own: the bank's name, the account and the period above the header, dates
                as 01/04/2025, amounts grouped 1,23,456.78, balances marked Cr, and a summary under the
                lines. No adapter reads it; EXAMPLE_MAP does, a CA's map of the layout (kernel/maps.py)
    EXAMPLE_WORKBOOK  the same download as an Excel workbook: date cells and number cells, read by the same map
    EXAMPLE_XLS  the same download as an Excel 97-2003 workbook (.xls), read by the same map
    EXAMPLE_WEB  the same download as a web page under an .xls name, as some banks send their "Excel"
                download: the bank's name in a heading, the account in a table of its own, then the lines'
                table, each empty cell written &nbsp;, with the summary under the lines. The same map reads it
    EXAMPLE_PDF_LOCKED  the same PDF locked with the made-up password PDF_PASSWORD
    EXAMPLE_PDF  Example Bank's statement of the same lines as a PDF of two pages: the bank's name, the
                account and the period above a header printed over two lines and again on page 2, an
                opening balance, a balance carried forward and brought forward, page footers, long
                descriptions wrapped onto the line below, and a summary after the lines. EXAMPLE_PDF_MAP
                reads it ("form": "pdf"), passing over the opening balance, the balances carried and
                brought forward and the footers, and joining each wrapped description
    EXAMPLE_SCAN  the same statement scanned: each page a black-and-white picture at 300 dots per inch, with
                no text (fixtures/example-bank-scan.pdf, made by make_scan.py). EXAMPLE_SCAN_OCR is its reading
                as Tesseract read it (kernel/scans.py): a 1 read as part of a word apart, three balances read as
                two words each ("2,31" and ",649.60") and "No./" read as "No/" in both headers. EXAMPLE_SCAN_READING
                adds a CA's five corrections, SCAN_CORRECTIONS; EXAMPLE_PDF_MAP then reads the scan as it
                reads the PDF with text
    CASE        a case.json for the ledger and BANK; MAPPED_CASE, for the ledger and EXAMPLE with its map;
                SCAN_CASE, for the ledger and EXAMPLE_SCAN with its reading and EXAMPLE_PDF_MAP

The client, the broker, the employer, Example Bank and every amount are made up; no bank issued these
files, and Example Bank's layout copies no real bank's.

    python3 testpack/bank_samples.py    writes them, with the sample ledger, to testpack/out/bank, the mapped
                                        case to testpack/out/bank-mapped and the scanned one to bank-scan
"""
from __future__ import annotations

import csv
import html
import io
import json
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import ledger_samples
import pdf_writer
import xls_writer
import xlsx_writer

OPENING = Decimal("120000.00")
HEADER = "date,value_date,narration,reference,currency,debit,credit,balance"
BROKER_IN = "UPI to Sample Broker (made up), funds added"
BROKER_OUT = "Payout from Sample Broker (made up)"
SALARY = "Salary, Example Employer (made up)"
HOLDER = ("Sample Client (made up)", "XXXXXXXX4321")  # as ledger_samples names the client; most digits hidden
OTHER_HOLDER = ("Other Client (made up)", "XXXXXXXX8765")

# (date, narration, reference, debit, credit), oldest first.
LINES = (
    ("2025-04-01", SALARY, "", "0", "85000.00"),
    ("2025-04-03", "Card purchase, Sample Grocers (made up)", "", "2350.40", "0"),
    ("2025-04-07", BROKER_IN, "UPI0000000001", "25000.00", "0"),
    ("2025-04-10", "Rent, April", "", "18000.00", "0"),
    ("2025-05-01", SALARY, "", "0", "85000.00"),
    ("2025-05-03", BROKER_OUT, "NEFT0000000001", "0", "5000.00"),
    ("2025-05-10", "Rent, May", "", "18000.00", "0"),
    ("2025-06-01", SALARY, "", "0", "85000.00"),
    ("2025-06-10", "Rent, June", "", "18000.00", "0"),
    ("2025-07-01", SALARY, "", "0", "85000.00"),
    ("2025-07-15", "Electricity bill", "", "1840.75", "0"),
    ("2025-08-01", SALARY, "", "0", "85000.00"),
    ("2025-08-01", BROKER_IN, "UPI0000000002", "15000.00", "0"),
    ("2025-08-10", "Rent, August", "", "18000.00", "0"),
    ("2025-09-01", SALARY, "", "0", "85000.00"),
    ("2025-09-24", BROKER_OUT, "NEFT0000000002", "0", "20000.00"),
    ("2025-10-01", SALARY, "", "0", "85000.00"),
    ("2025-11-01", SALARY, "", "0", "85000.00"),
    ("2025-12-01", SALARY, "", "0", "85000.00"),
    ("2025-12-12", BROKER_OUT, "NEFT0000000003", "0", "12000.00"),
    ("2026-01-01", SALARY, "", "0", "85000.00"),
    ("2026-02-01", SALARY, "", "0", "85000.00"),
    ("2026-03-01", SALARY, "", "0", "85000.00"),
    ("2026-03-20", "Insurance premium", "", "24500.00", "0"),
)


def statement(
    lines: tuple[tuple[str, str, str, str, str], ...], opening: Decimal = OPENING, holder: tuple[str, str] | None = None
) -> bytes:
    """The CSV, each line with the balance after it; with holder, its name and account number on every line."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(HEADER.split(",") + (["account_holder", "account_number"] if holder else []))
    balance = opening
    for day, narration, reference, debit, credit in lines:
        balance += Decimal(credit) - Decimal(debit)
        writer.writerow([day, day, narration, reference, "INR", debit, credit, f"{balance:.2f}"] + list(holder or ()))
    return out.getvalue().encode("utf-8")


def workbook(
    lines: tuple[tuple[str, str, str, str, str], ...], opening: Decimal = OPENING, holder: tuple[str, str] | None = None
) -> bytes:
    """The statement as an Excel workbook: each balance a formula on the balance above, and the result Excel
    would save for it, worked out in binary from left to right as Excel works it out; with holder, its name
    and account number on every line."""
    rows: list[list[object]] = [HEADER.split(",") + (["account_holder", "account_number"] if holder else [])]
    balance = float(opening)
    for at, (day, narration, reference, debit, credit) in enumerate(lines, start=2):
        balance = balance + float(credit) - float(debit)
        above = f"H{at - 1}" if at > 2 else f"{opening:.0f}"
        when = date.fromisoformat(day)
        amounts = [float(debit) or None, float(credit) or None]
        result = xlsx_writer.Formula(f"{above}+G{at}-F{at}", balance)
        rows.append([when, when, narration, reference or None, "INR", *amounts, result, *(holder or ())])
    return xlsx_writer.workbook(rows)


def statement_xls(lines: tuple[tuple[str, str, str, str, str], ...] = LINES, opening: Decimal = OPENING) -> bytes:
    """The statement as an Excel 97-2003 workbook (.xls): dates as date cells and amounts as numbers, each
    balance the CSV's value, as a workbook saved from the CSV holds it."""
    rows: list[list[object]] = []
    for number, cells in enumerate(csv.reader(io.StringIO(statement(lines, opening).decode("utf-8")))):
        if number == 0:
            rows.append(cells)
            continue
        day = date.fromisoformat(cells[0])
        amounts = [float(cell) or None for cell in cells[5:7]]
        rows.append([day, day, cells[2], cells[3] or None, cells[4], *amounts, float(cells[7])])
    return xls_writer.workbook(rows, sheet="Statement")


EXAMPLE_HEADER = ["Txn Date", "Value Date", "Description", "Ref No./Cheque No.", "Debit", "Credit", "Balance"]
EXAMPLE_MAP = {
    "format": "arthtrace.statement_map/v1",
    "id": "example-bank-savings",
    "version": 1,
    "kind": "bank.statement",
    "title": "Example Bank (made up): savings account download",
    "currency": "INR",
    "header": EXAMPLE_HEADER,
    "columns": {
        "date": "Txn Date",
        "value_date": "Value Date",
        "narration": "Description",
        "reference": "Ref No./Cheque No.",
        "debit": "Debit",
        "credit": "Credit",
        "balance": "Balance",
    },
    "dates": "DD/MM/YYYY",
    "numbers": "1,23,456.78",
    "order": "oldest first",
    "end": ["Statement Summary"],
    "balance_marks": {"Cr": "plus", "Dr": "minus"},
    "confirmed_by": "CA-01",
    "confirmed_on": "2026-12-23",
}


def indian(amount: Decimal) -> str:
    """An amount as Indian banks print it: 1,23,456.78."""
    whole, paise = f"{abs(amount):.2f}".split(".")
    head, groups = whole[:-3], [whole[-3:]]
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ("-" if amount < 0 else "") + ",".join(([head] if head else []) + groups) + "." + paise


def _example_rows(lines: tuple[tuple[str, str, str, str, str], ...], opening: Decimal) -> list[list[str]]:
    """Example Bank's download as rows of text: a preamble, the header, the lines, then a summary."""
    rows = [
        ["Example Bank (made up)"],
        ["Statement of account"],
        ["Account holder", HOLDER[0]],
        ["Account number", HOLDER[1]],
        ["Period", "01/04/2025 to 31/03/2026"],
        [],
        EXAMPLE_HEADER,
    ]
    balance = opening
    for day, narration, reference, debit, credit in lines:
        balance += Decimal(credit) - Decimal(debit)
        printed = "/".join(reversed(day.split("-")))
        amounts = [indian(Decimal(debit)) if Decimal(debit) else "", indian(Decimal(credit)) if Decimal(credit) else ""]
        rows.append([printed, printed, narration, reference, *amounts, f"{indian(balance)} Cr"])
    rows += [[], ["Statement Summary"], ["Opening balance", f"{indian(opening)} Cr"]]
    rows.append(["Closing balance", f"{indian(balance)} Cr"])
    return rows


def example(lines: tuple[tuple[str, str, str, str, str], ...] = LINES, opening: Decimal = OPENING) -> bytes:
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(_example_rows(lines, opening))
    return out.getvalue().encode("utf-8")


def _example_cells(lines: tuple[tuple[str, str, str, str, str], ...], opening: Decimal) -> list[list[object]]:
    """The download's rows as a workbook holds them: the dates as date cells and the amounts as numbers, the
    balances unmarked."""
    rows: list[list[object]] = []
    for row in _example_rows(lines, opening):
        if len(row) == len(EXAMPLE_HEADER) and row != EXAMPLE_HEADER:
            when = date.fromisoformat("-".join(reversed(row[0].split("/"))))
            numbers = [float(cell.replace(",", "").removesuffix(" Cr")) if cell else None for cell in row[4:]]
            row = [when, when, row[2], row[3] or None, *numbers]
        rows.append(row)
    return rows


def example_workbook(lines: tuple[tuple[str, str, str, str, str], ...] = LINES, opening: Decimal = OPENING) -> bytes:
    """The download as Excel keeps it, as an .xlsx workbook."""
    return xlsx_writer.workbook(_example_cells(lines, opening), sheet="Statement")


EXAMPLE_PDF_MAP = dict(
    EXAMPLE_MAP,
    id="example-bank-savings-pdf",
    title="Example Bank (made up): savings account statement, PDF",
    form="pdf",
    skip=["Opening Balance", "Balance carried forward", "Balance brought forward", "Made-up statement"],
    wraps=["Description"],
)
PDF_FOOTER = "Made-up statement for ArthTrace tests. Not issued by any real company."
# Where each column's title and values sit: ("left", x) or ("right", right edge), in points.
PDF_COLUMNS = (("left", 40), ("left", 92), ("left", 150), ("left", 300), ("right", 420), ("right", 485), ("right", 560))
PDF_WRAP = 136  # the Description column's width: a longer description wraps onto the lines below


def _pdf_cells(y: float, cells: tuple[str, ...], font: str = "F1") -> bytes:
    out = b""
    for cell, (align, x) in zip(cells, PDF_COLUMNS, strict=True):
        if cell:
            out += pdf_writer.text(font, 8, x, y, cell, align)
    return out


def _pdf_header(y: float) -> bytes:
    """The header, Ref No./Cheque No. printed over two lines, and a rule under it."""
    titles = ("Txn Date", "Value Date", "Description", "Ref No./", "Debit", "Credit", "Balance")
    return _pdf_cells(y, titles, "F2") + pdf_writer.text("F2", 8, 300, y - 9, "Cheque No.") + pdf_writer.rule(y - 15)


def _pdf_line(y: float, row: list[str]) -> tuple[bytes, float]:
    """One line of the statement, its description wrapped, and the height it takes."""
    pieces = pdf_writer.wrap(row[2], PDF_WRAP)
    out = _pdf_cells(y, (row[0], row[1], pieces[0], *row[3:]))
    for below, piece in enumerate(pieces[1:], start=1):
        out += pdf_writer.text("F1", 8, 150, y - 10 * below, piece)
    return out, 12 + 10 * (len(pieces) - 1)


def _pdf_footer(page: int) -> bytes:
    return pdf_writer.text("F1", 7, 40, 40, PDF_FOOTER) + pdf_writer.text("F1", 7, 500, 40, f"Page {page} of 2")


def example_pdf(
    lines: tuple[tuple[str, str, str, str, str], ...] = LINES,
    opening: Decimal = OPENING,
    *,
    repeat_header: bool = True,
    first_page: int = 14,
    password: str | None = None,
) -> bytes:
    """Example Bank's statement as a PDF: the first first_page lines on page 1, the rest on page 2, which
    prints the header again unless repeat_header is False; locked with a password when one is given, as
    banks send statements by email."""
    rows = [row for row in _example_rows(lines, opening) if len(row) == len(EXAMPLE_HEADER) and row != EXAMPLE_HEADER]
    text = pdf_writer.text
    first = (
        text("F2", 14, 40, 800, "Example Bank (made up)")
        + text("F1", 10, 40, 784, "Statement of account")
        + text("F1", 8, 40, 768, f"Account holder: {HOLDER[0]}")
        + text("F1", 8, 40, 757, f"Account number: {HOLDER[1]}")
        + text("F1", 8, 40, 746, "Period: 01/04/2025 to 31/03/2026")
        + _pdf_header(720)
        + _pdf_cells(694, ("", "", "Opening Balance", "", "", "", f"{indian(opening)} Cr"))
    )
    y = 682.0
    for row in rows[:first_page]:
        drawn, height = _pdf_line(y, row)
        first += drawn
        y -= height
    first += _pdf_cells(y, ("", "", "Balance carried forward", "", "", "", rows[first_page - 1][6])) + _pdf_footer(1)
    second = (
        text("F2", 11, 40, 800, "Example Bank (made up)")
        + text("F1", 8, 40, 786, "Statement of account, continued")
        + text("F1", 8, 40, 775, f"Account number: {HOLDER[1]}")
    )
    y = 750.0
    if repeat_header:
        second += _pdf_header(y)
        y -= 26
    second += _pdf_cells(y, ("", "", "Balance brought forward", "", "", "", rows[first_page - 1][6]))
    y -= 12
    for row in rows[first_page:]:
        drawn, height = _pdf_line(y, row)
        second += drawn
        y -= height
    second += pdf_writer.rule(y + 4) + text("F2", 9, 40, y - 14, "Statement Summary")
    second += _pdf_cells(y - 28, ("Opening balance", "", "", "", "", "", f"{indian(opening)} Cr"))
    second += _pdf_cells(y - 40, ("Closing balance", "", "", "", "", "", rows[-1][6])) + _pdf_footer(2)
    return pdf_writer.build([first, second], password=password)


def example_xls(lines: tuple[tuple[str, str, str, str, str], ...] = LINES, opening: Decimal = OPENING) -> bytes:
    """The same download as an Excel 97-2003 workbook (.xls), as many banks still send it."""
    return xls_writer.workbook(_example_cells(lines, opening), sheet="Statement")


def example_web(lines: tuple[tuple[str, str, str, str, str], ...] = LINES, opening: Decimal = OPENING) -> bytes:
    """The same download as a web page saved under an .xls name, as some banks send their "Excel" download."""
    rows = _example_rows(lines, opening)
    at, summary = rows.index(EXAMPLE_HEADER), rows.index(["Statement Summary"])
    bank, account = rows[0][0], [row for row in rows[1:at] if row]

    def row(cells: list[str], tag: str = "td") -> str:
        return "<tr>" + "".join(f"<{tag}>{html.escape(text) if text else '&nbsp;'}</{tag}>" for text in cells) + "</tr>"

    page = [
        "<html>",
        "<head>",
        '<meta http-equiv="Content-Type" content="text/html; charset=utf-8">',
        f"<title>{html.escape(bank)}: statement of account</title>",
        "<style>td, th { font-family: Arial; font-size: 10pt; }</style>",
        "</head>",
        "<body>",
        f"<h3>{html.escape(bank)}</h3>",
        '<table border="0">',
        f'<tr><td colspan="2"><b>{html.escape(account[0][0])}</b></td></tr>',
        *(row(cells) for cells in account[1:]),
        "</table>",
        "<br>",
        '<table border="1">',
        row(EXAMPLE_HEADER, "th"),
        *(row(cells) for cells in rows[at + 1 : summary] if cells),
        '<tr><td colspan="7">&nbsp;</td></tr>',
        '<tr><td colspan="6"><b>Statement Summary</b></td><td>&nbsp;</td></tr>',
        *(f'<tr><td colspan="6">{html.escape(name)}</td><td>{html.escape(value)}</td></tr>'
          for name, value in rows[summary + 1 :]),
        "</table>",
        f"<p>{html.escape(PDF_FOOTER)}</p>",
        "</body>",
        "</html>",
    ]
    return ("\r\n".join(page) + "\r\n").encode("utf-8")


def problems() -> tuple[tuple[str, str, str, str, str], ...]:
    lines = [line for line in LINES if not (line[0] == "2025-09-24" and line[1] == BROKER_OUT)]
    at = next(index for index, line in enumerate(lines) if line[0] == "2025-08-10")
    lines.insert(at, ("2025-08-02", "UPI to Sample Landlord (made up), rent", "UPI0000000099", "15000.00", "0"))
    return tuple(lines)


FIXTURES = Path(__file__).resolve().parent / "fixtures"
EXAMPLE_SCAN = (FIXTURES / "example-bank-scan.pdf").read_bytes()
SCAN_READING_TEXT = (FIXTURES / "example-bank-scan.reading.json").read_text(encoding="utf-8")
EXAMPLE_SCAN_OCR = json.loads(SCAN_READING_TEXT)  # as Tesseract read it, misreadings and all
SCAN_CORRECTIONS = [  # a CA's, after checking the reading against the scan
    {"page": 1, "words": [26], "text": "No./", "by": "CA-01"},
    {"page": 1, "words": [105, 106], "text": "2,31,649.60", "by": "CA-01"},
    {"page": 1, "words": [140, 141], "text": "3,81,808.85", "by": "CA-01"},
    {"page": 1, "words": [163, 164], "text": "4,51,808.85", "by": "CA-01"},
    {"page": 2, "words": [17], "text": "No./", "by": "CA-01"},
]
EXAMPLE_SCAN_READING = dict(EXAMPLE_SCAN_OCR, corrections=SCAN_CORRECTIONS)


def reading_file(corrections: list[dict] = SCAN_CORRECTIONS) -> bytes:
    """The scan's reading as a case keeps it, one word to a line, with the CA's corrections at its end."""
    listed = ",\n".join("  " + json.dumps(item, separators=(", ", ": ")) for item in corrections)
    tail = f' "corrections": [\n{listed}\n ]\n}}\n' if corrections else ' "corrections": []\n}\n'
    assert SCAN_READING_TEXT.endswith(' "corrections": []\n}\n')
    return (SCAN_READING_TEXT.removesuffix(' "corrections": []\n}\n') + tail).encode("utf-8")


BANK = statement(LINES)
PROBLEMS = statement(problems())
NAMED = statement(LINES, holder=HOLDER)
OTHER = statement(LINES, holder=OTHER_HOLDER)
WORKBOOK = workbook(LINES)
WORKBOOK_XLS = statement_xls(LINES)
EXAMPLE = example()
EXAMPLE_WORKBOOK = example_workbook()
EXAMPLE_XLS = example_xls()
EXAMPLE_WEB = example_web()
EXAMPLE_PDF = example_pdf()
PDF_PASSWORD = "made-up-1234"  # a test's password, never a real one
EXAMPLE_PDF_LOCKED = example_pdf(password=PDF_PASSWORD)
CONSENT = dict(ledger_samples.CASE["consent"], data_categories=["broker_statements", "bank_statements"])
CASE = {
    "firm_ref": "FIRM-DEMO",
    "case_ref": "SYN-RECON-001",
    "tax_year": "2025-26",
    "consent": CONSENT,
    "documents": ["ledger.pdf", "bank.csv"],
}
FILES = {
    "ledger.pdf": ledger_samples.LEDGER,
    "bank.csv": BANK,
    "bank-problems.csv": PROBLEMS,
    "bank-named.csv": NAMED,
    "bank-other-holder.csv": OTHER,
    "bank.xlsx": WORKBOOK,
    "bank.xls": WORKBOOK_XLS,
}
MAPPED_CASE = dict(
    CASE, case_ref="SYN-RECON-MAP", documents=["ledger.pdf", "example-bank.csv"], maps=["example-bank.map.json"]
)
MAPPED_FILES = {
    "ledger.pdf": ledger_samples.LEDGER,
    "example-bank.csv": EXAMPLE,
    "example-bank.xlsx": EXAMPLE_WORKBOOK,
    "example-bank.xls": EXAMPLE_XLS,
    "example-bank-web.xls": EXAMPLE_WEB,
    "example-bank.map.json": (json.dumps(EXAMPLE_MAP, indent=2) + "\n").encode("utf-8"),
    "example-bank.pdf": EXAMPLE_PDF,
    "example-bank-locked.pdf": EXAMPLE_PDF_LOCKED,
    "example-bank-pdf.map.json": (json.dumps(EXAMPLE_PDF_MAP, indent=2) + "\n").encode("utf-8"),
}


SCAN_CASE = dict(
    CASE,
    case_ref="SYN-RECON-SCAN",
    documents=["ledger.pdf", "example-bank-scan.pdf"],
    maps=["example-bank-pdf.map.json"],
    readings=["example-bank-scan.reading.json"],
)
SCAN_FILES = {
    "ledger.pdf": ledger_samples.LEDGER,
    "example-bank-scan.pdf": EXAMPLE_SCAN,
    "example-bank-scan.reading.json": reading_file(),
    "example-bank-pdf.map.json": MAPPED_FILES["example-bank-pdf.map.json"],
}


def write(folder: Path) -> Path:
    """The template case in folder, the mapped case beside it in folder-mapped, and the scanned one in folder-scan."""
    mapped, scanned = folder.with_name(folder.name + "-mapped"), folder.with_name(folder.name + "-scan")
    cases = ((folder, FILES, CASE), (mapped, MAPPED_FILES, MAPPED_CASE), (scanned, SCAN_FILES, SCAN_CASE))
    for where, files, case in cases:
        where.mkdir(parents=True, exist_ok=True)
        for name, blob in files.items():
            (where / name).write_bytes(blob)
        (where / "case.json").write_text(json.dumps(case, indent=2) + "\n", encoding="utf-8")
    return folder


if __name__ == "__main__":
    where = write(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "out" / "bank")
    print(f"Wrote {where}")
