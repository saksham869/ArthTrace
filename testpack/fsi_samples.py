"""Made-up files for the Schedule FSI workflow (dividends from abroad), shared by the engine's and
the service's tests. The companies, ISINs and SBI rates are not real.

    DIVIDENDS  ArthTrace's dividend schedule: two US dividends and one UK dividend in 2025-26
    WORKBOOK   the same schedule as an Excel workbook: pay dates as date cells, amounts as numbers
    WORKBOOK_XLS  the same as an Excel 97-2003 workbook (.xls)
    RATES      SBI TT buying rates for the dates those dividends need, made up
    CA_INPUTS  what a CA gives for the foreign tax credit, made up: the rate of Indian tax and the US treaty rate
    CASE       a case.json for them, with synthetic consent and the CA's inputs
    BROKER     the same three dividends in the report of Example Broker, a broker made up for the test pack:
               its own titles, a preamble above them, dates as 15-Sep-2025, and an end line. No adapter
               reads it; BROKER_MAP does, a CA's map of the layout (kernel/maps.py)
    BROKER_WORKBOOK  the same report as an Excel workbook: date cells and number cells, read by the same map
    BROKER_XLS  the same report as an Excel 97-2003 workbook (.xls), read by the same map
    BROKER_PDF  the same report as a PDF, each security's name wrapped onto the line below, read by
               BROKER_PDF_MAP ("form": "pdf")
    ACTIVITY    Example Broker's activity report: every transaction a row of its own, the tax withheld on
               a dividend included, with an interest row to pass over; ACTIVITY_MAP pairs each tax row with
               its dividend, into the same three dividends
    MAPPED_CASE  a case.json for BROKER with its map, the rates and the same CA inputs

    python3 testpack/fsi_samples.py   writes them to testpack/out/fsi, and the mapped case to
                                      testpack/out/fsi-mapped; then, from engine/,
    uv run arth run ../testpack/out/fsi --pack fsi_dividends --out ../runs/fsi

What a run gives, for checking by hand: 40.00 USD at 80.0000 (31 August 2025 was a Sunday, so the
rate for 29 August) = 3,200.00; 123.45 USD at 81.5000 = 10,061.175, shown as 10,061.18; 80.00 GBP
at 105.2500 (28 February 2026 was a Saturday, so the rate for 27 February) = 8,420.00. US 13,261.18,
GB 8,420.00, total 21,681.18.

The credit for the US tax (the UK withheld none): 10.00 USD at 80.0000 = 800.00 and 30.86 USD at
81.5000 = 2,515.09, both within the treaty's 25% (10.00 and 30.87, rounded up to the cent), so 3,315.09
is creditable. The Indian tax on their income is 31.2% of 13,261.18 = 4,137.49. The credit is the
lower: 3,315.09, claimed in Form 67 by 31 March 2027.
"""
from __future__ import annotations

import csv
import io
import json
import sys
from datetime import date
from pathlib import Path

import pdf_writer
import xls_writer
import xlsx_writer

DIVIDENDS = (
    b"pay_date,payer,isin,country,currency,gross,tax_withheld\n"
    b"2025-09-15,Example Software Inc,US0000000001,US,USD,40.00,10.00\n"
    b"2025-11-20,Example Software Inc,US0000000001,US,USD,123.45,30.86\n"
    b"2026-03-10,Sample Pharma plc,GB0000000002,GB,GBP,80.00,0.00\n"
)
SCHEDULE_CELLS: list[list[object]] = [
    ["pay_date", "payer", "isin", "country", "currency", "gross", "tax_withheld"],
    [date(2025, 9, 15), "Example Software Inc", "US0000000001", "US", "USD", 40.0, 10.0],
    [date(2025, 11, 20), "Example Software Inc", "US0000000001", "US", "USD", 123.45, 30.86],
    [date(2026, 3, 10), "Sample Pharma plc", "GB0000000002", "GB", "GBP", 80.0, 0.0],
]
WORKBOOK = xlsx_writer.workbook(SCHEDULE_CELLS, sheet="Dividends")
WORKBOOK_XLS = xls_writer.workbook(SCHEDULE_CELLS, sheet="Dividends")  # the same schedule as an Excel 97-2003 workbook
RATES = (
    b"date,currency,rate\n"
    b"2025-08-29,USD,80.0000\n"
    b"2025-10-31,USD,81.5000\n"
    b"2026-02-27,GBP,105.2500\n"
    b"2026-02-27,USD,82.2500\n"
)
DIVIDENDS_FILE = "dividends.csv"
WORKBOOK_FILE = "dividends.xlsx"
WORKBOOK_XLS_FILE = "dividends.xls"
RATES_FILE = "sbi-tt-rates.csv"
RATES_KIND = "sbi.tt_buying_rates"
CONSENT = {
    "notice_version": "synthetic-v1",
    "purposes": ["tax_working_paper"],
    "data_categories": ["foreign_income_statements"],
    "given_at": "2026-12-17T00:00:00+05:30",
    "channel": "synthetic test case",
}
# As a CA would give them: the 30% slab with 4% cess, and the India-US treaty's rate for dividends to an individual.
CA_INPUTS = {"indian_tax_rate": "31.2", "treaty_rate.US": "25"}
CASE = {
    "firm_ref": "FIRM-DEMO",
    "case_ref": "SYN-FSI-001",
    "tax_year": "2025-26",
    "consent": CONSENT,
    "documents": [DIVIDENDS_FILE],
    "references": {RATES_KIND: RATES_FILE},
    "ca_inputs": CA_INPUTS,
}


BROKER_HEADER = ["Payment Date", "Security", "ISIN", "Country", "Currency", "Gross Amount", "Tax Withheld", "Net Amount"]
BROKER_LINES = (  # the schedule's three dividends, as the broker prints them: day-month-year, net beside gross
    ("15-Sep-2025", "Example Software Inc", "US0000000001", "US", "USD", "40.00", "10.00", "30.00"),
    ("20-Nov-2025", "Example Software Inc", "US0000000001", "US", "USD", "123.45", "30.86", "92.59"),
    ("10-Mar-2026", "Sample Pharma plc", "GB0000000002", "GB", "GBP", "80.00", "0.00", "80.00"),
)
BROKER_MAP = {
    "format": "arthtrace.statement_map/v1",
    "id": "example-broker-dividends",
    "version": 1,
    "kind": "foreign.dividends",
    "title": "Example Broker (made up): dividend report",
    "header": BROKER_HEADER,
    "columns": {"pay_date": "Payment Date", "payer": "Security", "isin": "ISIN", "country": "Country",
                "currency": "Currency", "gross": "Gross Amount", "tax_withheld": "Tax Withheld"},
    "dates": "DD-MMM-YYYY",
    "numbers": "123,456.78",
    "end": ["End of report"],
    "confirmed_by": "CA-01",
    "confirmed_on": "2026-12-23",
}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
BROKER_FILE = "example-broker.csv"

# Example Broker's activity report (made up): each transaction on a row of its own, as some brokers list them,
# the tax withheld on a dividend printed as a negative amount on its own row. The schedule's three dividends.
ACTIVITY_HEADER = ["Date", "Type", "Security", "ISIN", "Country", "Currency", "Amount"]
ACTIVITY_LINES = (
    ("2025-09-15", "Dividend", "Example Software Inc", "US0000000001", "US", "USD", "40.00"),
    ("2025-09-15", "Withholding Tax", "Example Software Inc", "US0000000001", "US", "USD", "-10.00"),
    ("2025-10-01", "Interest", "Cash balance", "", "", "USD", "1.25"),
    ("2025-11-20", "Dividend", "Example Software Inc", "US0000000001", "US", "USD", "123.45"),
    ("2025-11-20", "Withholding Tax", "Example Software Inc", "US0000000001", "US", "USD", "-30.86"),
    ("2026-03-10", "Dividend", "Sample Pharma plc", "GB0000000002", "GB", "GBP", "80.00"),
)
ACTIVITY_FILE = "example-broker-activity.csv"
ACTIVITY_MAP_FILE = "example-broker-activity.map.json"


def activity(lines: tuple[tuple[str, ...], ...] = ACTIVITY_LINES) -> bytes:
    """The activity report as a CSV file: the broker's name and the period above the header, the end below."""
    above = [["Example Broker (made up)"], ["Activity report"], ["Account holder", "Sample Client (made up)"],
             ["Period", "01/04/2025 to 31/03/2026"], []]  # fmt: skip
    rows = [*above, ACTIVITY_HEADER, *map(list, lines), [], ["End of report"]]
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\n").writerows(rows)
    return buffer.getvalue().encode("utf-8")


ACTIVITY = activity()
BROKER_WORKBOOK_FILE = "example-broker.xlsx"
BROKER_XLS_FILE = "example-broker.xls"
BROKER_PDF_FILE = "example-broker.pdf"
BROKER_PDF_MAP_FILE = "example-broker-pdf.map.json"
BROKER_PDF_MAP = dict(
    BROKER_MAP, id="example-broker-dividends-pdf", title="Example Broker (made up): dividend report, PDF", form="pdf",
    wraps=["Security"],
)  # fmt: skip
# Where each column's title and values sit: ("left", x) or ("right", right edge), in points.
BROKER_PDF_COLUMNS = (("left", 40), ("left", 104), ("left", 176), ("left", 244), ("left", 286), ("right", 400),
                      ("right", 470), ("right", 545))  # fmt: skip
BROKER_MAP_FILE = "example-broker.map.json"
ACTIVITY_MAP = {
    key: value for key, value in BROKER_MAP.items() if key not in ("header", "columns", "dates", "numbers", "end")
} | {
    "id": "example-broker-activity",
    "title": "Example Broker (made up): activity report, the tax on rows of its own",
    "header": ACTIVITY_HEADER,
    "columns": {"pay_date": "Date", "type": "Type", "payer": "Security", "isin": "ISIN", "country": "Country",
                "currency": "Currency", "amount": "Amount"},
    "dates": "YYYY-MM-DD",
    "numbers": "123,456.78",
    "end": ["End of report"],
    "types": {"Dividend": "dividend", "Withholding Tax": "tax", "Interest": "other"},
    "tax_sign": "minus",
}  # fmt: skip


def _broker_rows(lines: tuple[tuple[str, ...], ...] = BROKER_LINES) -> list[list[str]]:
    return [
        ["Example Broker (made up)"],
        ["Dividend report"],
        ["Account holder", "Sample Client (made up)"],
        ["Period", "01/04/2025 to 31/03/2026"],
        [],
        list(BROKER_HEADER),
        *[list(line) for line in lines],
        [],
        ["End of report"],
    ]


def broker(lines: tuple[tuple[str, ...], ...] = BROKER_LINES) -> bytes:
    """The broker's report as a CSV file: header at row 6, dividends from row 7, End of report two rows after."""
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(_broker_rows(lines))
    return out.getvalue().encode("utf-8")


def _broker_cells(lines: tuple[tuple[str, ...], ...]) -> list[list[object]]:
    """The report's rows as a workbook holds them: pay dates as date cells and amounts as numbers."""
    rows: list[list[object]] = []
    for row in _broker_rows(lines):
        if len(row) == len(BROKER_HEADER) and row != BROKER_HEADER:
            day, month, year = row[0].split("-")
            when = date(int(year), MONTHS.index(month) + 1, int(day))
            row = [when, *row[1:5], *(float(value) for value in row[5:])]
        rows.append(row)
    return rows


def broker_pdf(lines: tuple[tuple[str, ...], ...] = BROKER_LINES) -> bytes:
    """The broker's report as a PDF of one page, each security's name wrapped onto the line below."""

    def cells(y: float, values: tuple[str, ...], font: str = "F1") -> bytes:
        return b"".join(
            pdf_writer.text(font, 8, x, y, value, align)
            for value, (align, x) in zip(values, BROKER_PDF_COLUMNS, strict=True)
            if value
        )

    page = (
        pdf_writer.text("F2", 14, 40, 800, "Example Broker (made up)")
        + pdf_writer.text("F1", 10, 40, 784, "Dividend report")
        + pdf_writer.text("F1", 8, 40, 768, "Account holder: Sample Client (made up)")
        + pdf_writer.text("F1", 8, 40, 757, "Period: 01/04/2025 to 31/03/2026")
        + cells(730, tuple(BROKER_HEADER), "F2")
        + pdf_writer.rule(724)
    )
    y = 712.0
    for line in lines:
        pieces = pdf_writer.wrap(line[1], 60)
        page += cells(y, (line[0], pieces[0], *line[2:]))
        for below, piece in enumerate(pieces[1:], start=1):
            page += pdf_writer.text("F1", 8, 104, y - 10 * below, piece)
        y -= 12 + 10 * (len(pieces) - 1)
    page += pdf_writer.text("F2", 9, 40, y - 10, "End of report")
    page += pdf_writer.text("F1", 7, 40, 40, "Made-up report for ArthTrace tests. Not issued by any real company.")
    return pdf_writer.build([page])


def broker_workbook(lines: tuple[tuple[str, ...], ...] = BROKER_LINES) -> bytes:
    """The report as an .xlsx workbook."""
    return xlsx_writer.workbook(_broker_cells(lines), sheet="Dividends")


def broker_xls(lines: tuple[tuple[str, ...], ...] = BROKER_LINES) -> bytes:
    """The report as an Excel 97-2003 workbook (.xls)."""
    return xls_writer.workbook(_broker_cells(lines), sheet="Dividends")


BROKER = broker()
BROKER_WORKBOOK = broker_workbook()
BROKER_XLS = broker_xls()
BROKER_PDF = broker_pdf()
MAPPED_CASE = dict(CASE, case_ref="SYN-FSI-MAP", documents=[BROKER_FILE], maps=[BROKER_MAP_FILE])
MAPPED_FILES = {
    BROKER_FILE: BROKER,
    BROKER_WORKBOOK_FILE: BROKER_WORKBOOK,
    BROKER_XLS_FILE: BROKER_XLS,
    BROKER_PDF_FILE: BROKER_PDF,
    ACTIVITY_FILE: ACTIVITY,
    ACTIVITY_MAP_FILE: (json.dumps(ACTIVITY_MAP, indent=2) + "\n").encode("utf-8"),
    BROKER_PDF_MAP_FILE: (json.dumps(BROKER_PDF_MAP, indent=2) + "\n").encode("utf-8"),
    BROKER_MAP_FILE: (json.dumps(BROKER_MAP, indent=2) + "\n").encode("utf-8"),
    RATES_FILE: RATES,
}


def write(folder: Path) -> Path:
    """The schedule's case in folder, and the broker's mapped case beside it, in folder-mapped."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / DIVIDENDS_FILE).write_bytes(DIVIDENDS)
    (folder / WORKBOOK_FILE).write_bytes(WORKBOOK)
    (folder / WORKBOOK_XLS_FILE).write_bytes(WORKBOOK_XLS)
    (folder / RATES_FILE).write_bytes(RATES)
    (folder / "case.json").write_text(json.dumps(CASE, indent=2) + "\n", encoding="utf-8")
    mapped = folder.with_name(folder.name + "-mapped")
    mapped.mkdir(parents=True, exist_ok=True)
    for name, blob in MAPPED_FILES.items():
        (mapped / name).write_bytes(blob)
    (mapped / "case.json").write_text(json.dumps(MAPPED_CASE, indent=2) + "\n", encoding="utf-8")
    return folder


if __name__ == "__main__":
    where = write(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "out" / "fsi")
    print(f"Wrote {where}")
