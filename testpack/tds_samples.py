"""A made-up client's Form 26AS lines of tax deducted for FY 2025-26, in ArthTrace's template, with the client's bank
statement for the year in ArthTrace's bank statement template, for checking tax deducted against the bank.

    LINES       the lines of tax deducted: a made-up employer's salary each quarter (section 192, not compared with the
                bank), a made-up bank's interest on a deposit each quarter (194A), each credited to the account net of
                the tax, and the planted problems: interest accrued on a cumulative deposit, with no bank credit (E36),
                a dividend whose tax Form 26AS marks unmatched (U, E35 high) and shows none of as deposited, interest on
                bonds it marks overbooked (O, E35 high), a government body's interest it marks provisional (P, E35
                medium), and two dividends of the same net paid a day apart, which could pair either way (E16)
    BANK        the client's bank statement for the year: salary, rent, the interest and dividends net of the tax, and
                a refund, its balance following line by line
    WORKBOOK    LINES as an Excel workbook a CA might keep: dates as date cells, rupees as numbers
    DOWNLOAD    LINES as a download of Form 26AS might give them, one row per line naming its deductor, under the
                statement's own column titles, dates DD-MMM-YYYY and rupees grouped the Indian way. The department
                publishes no layout for its downloads, so this one is made up: it shows how a map reads such a file,
                never what TRACES gives. LINES_MAP is the map a CA of the firm would make for it
    TEXT        LINES as Form 26AS's Text download lays them out, by public descriptions of the statement: ^ between
                columns, each part's heading and its own column titles, and in Part I each deductor's row with its
                totals above its lines; PAGE is the same statement as the HTML view saved from the browser. No real
                file was seen to make them, so they show what the reader of the download expects, never what TRACES
                gives; a person's own download, checked with arth layout, says whether they match
    CASE        a case.json for LINES and BANK; MAPPED_CASE for DOWNLOAD and BANK, with LINES_MAP; TEXT_CASE for TEXT
                and BANK

Every deductor, TAN, payment and bank line here is made up: the TANs start ZZZ, which no jurisdiction uses here, and
no employer, bank, company or department issued these files.

    python3 testpack/tds_samples.py   writes them to testpack/out/tds, tds-mapped and tds-download
"""
from __future__ import annotations

import csv
import io
import json
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import xlsx_writer

HERE = Path(__file__).resolve().parent
HEADER = ["deductor", "tan", "section", "transaction_date", "booking_status", "booking_date", "amount_paid",
          "tax_deducted", "tds_deposited", "remarks"]  # fmt: skip
EMPLOYER = ("Example Employer Pvt Ltd (made up)", "ZZZE00001A")
BANK = ("Example Bank Ltd (made up)", "ZZZE00002B")
INDUSTRIES = ("Example Industries Ltd (made up)", "ZZZE00003C")
POWER = ("Example Power Ltd (made up)", "ZZZE00004D")
FINANCE = ("Example Finance Ltd (made up)", "ZZZE00005E")
STATE = ("Example State Development Corporation (made up)", "ZZZE00006F")
TEXTILES = ("Example Textiles Ltd (made up)", "ZZZE00007G")
CEMENT = ("Example Cement Ltd (made up)", "ZZZE00008H")


def _line(who: tuple[str, str], section: str, paid_on: str, status: str, booked_on: str, paid: str, tax: str,
          deposited: str) -> tuple[str, ...]:  # fmt: skip
    return (who[0], who[1], section, paid_on, status, booked_on, paid, tax, deposited, "")


# (deductor, tan, section, date of payment or credit, status of booking, date of booking, amount paid or credited,
# tax deducted, TDS deposited, remarks)
LINES = (
    _line(EMPLOYER, "192", "2025-06-30", "F", "2025-07-31", "240000.00", "9000.00", "9000.00"),
    _line(EMPLOYER, "192", "2025-09-30", "F", "2025-10-31", "240000.00", "9000.00", "9000.00"),
    _line(EMPLOYER, "192", "2025-12-31", "F", "2026-01-31", "240000.00", "9000.00", "9000.00"),
    _line(EMPLOYER, "192", "2026-03-31", "F", "2026-05-31", "240000.00", "9000.00", "9000.00"),
    _line(BANK, "194A", "2025-06-30", "F", "2025-07-25", "12500.00", "1250.00", "1250.00"),
    _line(BANK, "194A", "2025-09-30", "F", "2025-10-25", "12500.00", "1250.00", "1250.00"),
    _line(BANK, "194A", "2025-12-31", "F", "2026-01-25", "12500.00", "1250.00", "1250.00"),
    _line(BANK, "194A", "2026-03-31", "F", "2026-04-25", "12500.00", "1250.00", "1250.00"),
    _line(BANK, "194A", "2026-03-31", "F", "2026-04-25", "8400.00", "840.00", "840.00"),  # a cumulative deposit: E36
    _line(INDUSTRIES, "194", "2025-08-14", "F", "2025-09-20", "3250.00", "325.00", "325.00"),
    _line(POWER, "194", "2025-09-19", "U", "2025-11-10", "12000.00", "1200.00", "0.00"),  # unmatched: E35 high
    _line(FINANCE, "193", "2025-11-15", "O", "2026-01-12", "20000.00", "2000.00", "2000.00"),  # overbooked: E35 high
    _line(STATE, "194A", "2025-10-10", "P", "2025-12-05", "6000.00", "600.00", "600.00"),  # provisional: E35 medium
    _line(TEXTILES, "194", "2026-01-20", "F", "2026-02-28", "1500.00", "150.00", "150.00"),  # these two: E16
    _line(CEMENT, "194", "2026-01-21", "F", "2026-02-28", "1500.00", "150.00", "150.00"),
)
# What the run must find, worked out here, never by the engine: each line's status against the bank, by its deductor's
# TAN and date, and the findings by code and severity.
EXPECTED = {
    "found": [(BANK[1], "2025-06-30"), (BANK[1], "2025-09-30"), (BANK[1], "2025-12-31"), (BANK[1], "2026-03-31"),
              (INDUSTRIES[1], "2025-08-14"), (POWER[1], "2025-09-19"), (FINANCE[1], "2025-11-15"),
              (STATE[1], "2025-10-10")],
    "no bank credit": [(BANK[1], "2026-03-31")],
    "ambiguous": [(TEXTILES[1], "2026-01-20"), (CEMENT[1], "2026-01-21")],
    "not compared": [(EMPLOYER[1], day) for day in ("2025-06-30", "2025-09-30", "2025-12-31", "2026-03-31")],
    "findings": [("E16", "medium"), ("E35", "high"), ("E35", "high"), ("E35", "medium"), ("E36", "medium")],
    "amount_paid": Decimal("1062650.00"),
    "tax_deducted": Decimal("46265.00"),
    "tds_deposited": Decimal("45065.00"),
}  # fmt: skip

SALARY = Decimal("72450.00")
RENT = Decimal("18000.00")
# (date, narration, reference, debit, credit), oldest first; the balance is worked out as the file is written.
_EVENTS = [
    ("2025-06-30", "INT.PD FD 50001234 EXAMPLE BANK", "FD50001234", "", "11250.00"),
    ("2025-08-14", "ACH CR EXAMPLE INDUSTRIES LTD DIV", "DIV250814", "", "2925.00"),
    ("2025-09-22", "ACH CR EXAMPLE POWER LTD DIVIDEND", "DIV250922", "", "10800.00"),
    ("2025-10-01", "INT.PD FD 50001234 EXAMPLE BANK", "FD50001234", "", "11250.00"),
    ("2025-10-10", "NEFT CR EXAMPLE STATE DEV CORP INT", "N283456", "", "5400.00"),
    ("2025-11-17", "NEFT CR EXAMPLE FINANCE BOND INT", "N317890", "", "18000.00"),
    ("2025-12-31", "INT.PD FD 50001234 EXAMPLE BANK", "FD50001234", "", "11250.00"),
    ("2026-01-21", "ACH CR DIVIDEND 2025-26 INTERIM", "ACH0121", "", "1350.00"),
    ("2026-01-22", "ACH CR DIVIDEND FINAL 2025", "ACH0122", "", "1350.00"),
    ("2026-02-11", "UPI CR REFUND EXAMPLE STORE", "UPI0211", "", "1200.00"),
    ("2026-03-31", "INT.PD FD 50001234 EXAMPLE BANK", "FD50001234", "", "11250.00"),
]
for _month in range(4, 16):
    _year, _number = (2025, _month) if _month <= 12 else (2026, _month - 12)
    _EVENTS.append((f"{_year}-{_number:02d}-01", "SALARY CR EXAMPLE EMPLOYER", f"SAL{_year}{_number:02d}", "", str(SALARY)))
    _EVENTS.append((f"{_year}-{_number:02d}-05", "RENT TRANSFER TO LANDLORD", f"RENT{_year}{_number:02d}", str(RENT), ""))
_EVENTS.sort(key=lambda event: (event[0], event[1]))
OPENING = Decimal("25000.00")
BANK_HEADER = ["date", "value_date", "narration", "reference", "currency", "debit", "credit", "balance"]


def bank_file() -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(BANK_HEADER)
    balance = OPENING
    for day, narration, reference, debit, credit in _EVENTS:
        balance += Decimal(credit or "0") - Decimal(debit or "0")
        writer.writerow([day, day, narration, reference, "INR", debit, credit, f"{balance:.2f}"])
    return out.getvalue().encode("utf-8")


def lines_file(rows: tuple = LINES) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(HEADER)
    writer.writerows(rows)
    return out.getvalue().encode("utf-8")


def workbook(rows: tuple = LINES) -> bytes:
    """The lines as an Excel workbook: date cells, and rupees as numbers."""
    table: list[list[object]] = [list(HEADER)]
    for deductor, tan, section, paid_on, status, booked_on, paid, tax, deposited, remarks in rows:
        table.append([deductor, tan, section, date.fromisoformat(paid_on), status, date.fromisoformat(booked_on),
                      float(paid), float(tax), float(deposited), remarks])  # fmt: skip
    return xlsx_writer.workbook(table, sheet="TDS")


WORKBOOK = workbook()
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _grouped(value: Decimal) -> str:
    """A number grouped the Indian way: 1,23,456.78."""
    head, cents = f"{value:.2f}".split(".")
    groups, rest = [head[-3:]], head[:-3]
    while rest:
        groups.insert(0, rest[-2:])
        rest = rest[:-2]
    return ",".join(groups) + "." + cents


def _dmy(day: str) -> str:
    year, month, number = day.split("-")
    return f"{number}-{MONTHS[int(month) - 1]}-{year}"


DOWNLOAD_HEADER = ["Sr. No.", "Name of Deductor", "TAN of Deductor", "Section", "Transaction Date", "Status of Booking",
                   "Date of Booking", "Remarks", "Amount Paid / Credited", "Tax Deducted", "TDS Deposited"]  # fmt: skip


def download(rows: tuple = LINES) -> bytes:
    """The lines as a download of Form 26AS might give them (made up): the statement's name above the header, and one row
    per line naming its deductor."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["Annual Tax Statement (made-up example)"])
    writer.writerow(["Assessment Year 2026-27", "Part I - Details of Tax Deducted at Source"])
    writer.writerow([])
    writer.writerow(DOWNLOAD_HEADER)
    for number, (deductor, tan, section, paid_on, status, booked_on, paid, tax, deposited, _) in enumerate(rows, start=1):
        writer.writerow([number, deductor, tan, section, _dmy(paid_on), status, _dmy(booked_on), "-",
                         _grouped(Decimal(paid)), _grouped(Decimal(tax)), _grouped(Decimal(deposited))])  # fmt: skip
    return out.getvalue().encode("utf-8")


LINES_MAP = {
    "format": "arthtrace.statement_map/v1",
    "id": "example-form-26as",
    "version": 1,
    "kind": "tax.tds_lines",
    "title": "Form 26AS-style download of tax deducted (made-up example)",
    "currency": "INR",
    "header": DOWNLOAD_HEADER,
    "columns": {"deductor": "Name of Deductor", "tan": "TAN of Deductor", "section": "Section",
                "transaction_date": "Transaction Date", "booking_status": "Status of Booking",
                "booking_date": "Date of Booking", "remarks": "Remarks", "amount_paid": "Amount Paid / Credited",
                "tax_deducted": "Tax Deducted", "tds_deposited": "TDS Deposited"},
    "dates": "DD-MMM-YYYY",
    "numbers": "1,23,456.78",
    "confirmed_by": "CA-01",
    "confirmed_on": "2026-12-26",
}  # fmt: skip

LINES_FILE, BANK_FILE = "tds-lines-2025-26.csv", "bank-2025-26.csv"
DOWNLOAD_FILE, MAP_FILE = "form-26as-download-2025-26.csv", "example-form-26as.map.json"
TEXT_FILE, PAGE_FILE = "form-26as-2025-26.txt", "form-26as-2025-26.html"
CLIENT_PAN = "ZZZPZ9999Z"  # made up: no PAN starts ZZZ
DEDUCTOR_TITLES = ["Sr. No.", "Name of Deductor", "TAN of Deductor", "", "", "", "", "Total Amount Paid / Credited",
                   "Total Tax Deducted #", "Total TDS Deposited"]  # fmt: skip
LINE_TITLES = ["", "Sr. No.", "Section", "Transaction Date", "Status of Booking*", "Date of Booking", "Remarks**",
               "Amount Paid / Credited", "Tax Deducted ##", "TDS Deposited"]  # fmt: skip


def statement(rows: tuple = LINES) -> list[list[str]]:
    """Form 26AS's rows, cell by cell, as public descriptions of the statement lay it out (made up): the statement's
    name, the client's details, PART-I with each deductor's row and its totals over its lines, PART-II and PART-VI with
    no transactions, and the legend."""
    table = [["Form 26AS", "Annual Tax Statement (made-up example, laid out from public descriptions)"],
             ["Data updated till", "14-Nov-2026"],
             ["Permanent Account Number (PAN)", CLIENT_PAN, "Current Status of PAN", "Active", "Financial Year",
              "2025-26", "Assessment Year", "2026-27"],
             ["Name of Assessee", "Example Client (made up)"],
             ["Address of Assessee", "Example House, Example Road, Example City (made up)"],
             ["PART-I - Details of Tax Deducted at Source"],
             DEDUCTOR_TITLES]  # fmt: skip
    deductors: dict[tuple[str, str], list[tuple[str, ...]]] = {}
    for row in rows:
        deductors.setdefault((row[0], row[1]), []).append(row)
    for number, ((deductor, tan), lines) in enumerate(deductors.items(), start=1):
        paid, tax, deposited = (sum(Decimal(line[index]) for line in lines) for index in (6, 7, 8))
        table.append([str(number), deductor, tan, "", "", "", "", f"{paid:.2f}", f"{tax:.2f}", f"{deposited:.2f}"])
        table.append(LINE_TITLES)
        for at, (_, _, section, paid_on, status, booked_on, amount, deducted, deposit, _) in enumerate(lines, start=1):
            table.append(["", str(at), section, _dmy(paid_on), status, _dmy(booked_on), "-", amount, deducted, deposit])
    table += [["PART-II - Details of Tax Deducted at Source for 15G / 15H"],
              ["Sr. No.", "Name of Deductor", "TAN of Deductor", "", "", "", "", "Total Amount Paid / Credited"],
              ["", "Sr. No.", "Section", "Transaction Date", "Remarks**", "Amount Paid / Credited"],
              ["No Transactions Present"],
              ["PART-VI - Details of Tax Collected at Source"],
              ["Sr. No.", "Name of Collector", "TAN of Collector", "", "", "", "", "Total Amount Paid / Debited",
               "Total Tax Collected +", "Total TCS Deposited"],
              ["No Transactions Present"],
              ["Legends used in Form 26AS"],
              ["*Status of Booking", "Legend", "Description"],
              ["", "U", "Unmatched"], ["", "P", "Provisional"], ["", "F", "Final"], ["", "O", "Overbooked"]]  # fmt: skip
    return table


def text_download(rows: tuple = LINES) -> bytes:
    """The statement as its Text download (made up): one line per row, ^ between the cells."""
    return "".join("^".join(cells) + "\r\n" for cells in statement(rows)).encode("utf-8")


def page(rows: tuple = LINES) -> bytes:
    """The statement as its HTML view, saved from the browser (made up): a heading per part, a table per block."""
    body = []
    for cells in statement(rows):
        if len(cells) == 1:
            body.append(f"<p>{cells[0]}</p>")
        else:
            body.append("<table><tr>" + "".join(f"<td>{cell}</td>" for cell in cells) + "</tr></table>")
    return ("<!DOCTYPE html><html><head><meta charset=\"utf-8\"><title>Form 26AS (made up)</title></head><body>"
            + "".join(body) + "</body></html>").encode("utf-8")  # fmt: skip


CASE = {
    "firm_ref": "FIRM-DEMO",
    "case_ref": "SYN-TDS-001",
    "tax_year": "2025-26",
    "consent": {
        "notice_version": "synthetic-v1",
        "purposes": ["tax_working_paper"],
        "data_categories": ["tax_statements", "bank_statements"],
        "given_at": "2026-12-26T00:00:00+05:30",
        "channel": "synthetic test case",
    },
    "documents": [LINES_FILE, BANK_FILE],
}
MAPPED_CASE = dict(CASE, case_ref="SYN-TDS-MAP", documents=[DOWNLOAD_FILE, BANK_FILE], maps=[MAP_FILE])
TEXT_CASE = dict(CASE, case_ref="SYN-TDS-TXT", documents=[TEXT_FILE, BANK_FILE])


def write(folder: Path) -> Path:
    """The lines in the template and the bank statement, as a case."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / LINES_FILE).write_bytes(lines_file())
    (folder / BANK_FILE).write_bytes(bank_file())
    (folder / "case.json").write_text(json.dumps(CASE, indent=2) + "\n", encoding="utf-8")
    return folder


def write_mapped(folder: Path) -> Path:
    """The Form 26AS-style download and the bank statement, with the CA's map of the download, as a case."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / DOWNLOAD_FILE).write_bytes(download())
    (folder / BANK_FILE).write_bytes(bank_file())
    (folder / MAP_FILE).write_text(json.dumps(LINES_MAP, indent=2) + "\n", encoding="utf-8")
    (folder / "case.json").write_text(json.dumps(MAPPED_CASE, indent=2) + "\n", encoding="utf-8")
    return folder


def write_download(folder: Path) -> Path:
    """Form 26AS's Text download (made up), the same statement's saved HTML view, and the bank statement, as a case
    of the text download and the bank statement."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / TEXT_FILE).write_bytes(text_download())
    (folder / PAGE_FILE).write_bytes(page())
    (folder / BANK_FILE).write_bytes(bank_file())
    (folder / "case.json").write_text(json.dumps(TEXT_CASE, indent=2) + "\n", encoding="utf-8")
    return folder


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "out"
    print(write(out / "tds"))
    print(write_mapped(out / "tds-mapped"))
    print(write_download(out / "tds-download"))
