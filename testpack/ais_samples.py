"""A made-up client's AIS sales of securities for FY 2025-26, in ArthTrace's AIS sales template, for checking the AIS
against the tradebooks of the test pack's seeded case (make_pack.py).

    SALES       the AIS's sales for the seeded case's client: four of the year's five delivery sales in the seeded
                equity tradebook, each dated the next trading day, as a depository records shares leaving the
                account, valued at its trade day's NSE closing price from market/nse-eod-2025-26.csv, as the
                department's handbook says the AIS estimates a sale's value, with its cost first in, first out from
                the tradebook; and the planted problems: a sale of TCS shares through a broker whose tradebook the case
                does not have (E33), a sale of a made-up mutual fund's units bought from the fund itself (E33, at
                medium severity), and the INFY delivery sale of 25 February 2026 left out (E34)
    WORKBOOK    SALES as an Excel workbook a CA might keep: dates as date cells, quantities and rupees as numbers
    AIS_EXPORT  SALES as an AIS-style download might print them: the statement's name and year above the header,
                dates DD/MM/YYYY and rupees grouped the Indian way. The department publishes no layout for its
                downloads, so this one is made up too: it shows how a map reads such a file, never what the AIS
                prints. AIS_MAP is the map a CA of the firm would make for it
    CASE        a case.json for the seeded tradebooks and SALES; MAPPED_CASE for the tradebooks and AIS_EXPORT, with
                AIS_MAP

Every sale, value and cost here is made up, and so are the fund, the depository and the registrar; no department,
depository or registrar issued these files. The trades are the seeded case's, which make_pack.py writes.

    python3 testpack/ais_samples.py   writes them to testpack/out/ais and ais-mapped, with the seeded tradebooks
                                      (python3 testpack/make_pack.py writes those first)
"""
from __future__ import annotations

import csv
import io
import json
import shutil
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import xlsx_writer

HERE = Path(__file__).resolve().parent
SEEDED = HERE / "out" / "seeded"
TRADEBOOKS = ("tradebook-EQ-2025-26.csv", "tradebook-FO-2025-26.csv")
HEADER = ["sold_on", "isin", "security", "security_class", "quantity", "sale_consideration", "cost_of_acquisition",
          "information_code", "reported_by"]  # fmt: skip
DEPOSITORY = "Example Depository (made up)"
REGISTRAR = "Example Registrar (made up)"
FUND_ISIN = "INF999X01AB4"  # a made-up fund's units: INF, as India numbers a mutual fund's units, and a valid check digit

# (sold_on, isin, security, class, quantity, sale value, cost, code, reported by). The values are the quantity at the
# trade day's NSE close; the costs are the tradebook's own, first in, first out, except the two made-up sales'.
SALES = (
    ("2025-08-21", "INE062A01020", "STATE BANK OF INDIA", "LES", "17", "14092.15", "13770.00", "SFT-017", DEPOSITORY),
    ("2025-08-21", "INE467B01029", "TATA CONSULTANCY SERV LT", "LES", "15", "46479.00", "42150.00", "SFT-017", DEPOSITORY),
    ("2025-11-12", FUND_ISIN, "Example Equity Fund (made up), growth", "EMF", "312.508", "25000.00", "21480.00",
     "SFT-018", REGISTRAR),
    ("2026-01-08", "INE002A01018", "RELIANCE INDUSTRIES LTD", "LES", "29", "43621.80", "44146.70", "SFT-017", DEPOSITORY),
    ("2026-01-08", "INE062A01020", "STATE BANK OF INDIA", "LES", "28", "28200.20", "27398.00", "SFT-017", DEPOSITORY),
    ("2026-03-19", "INE040A01034", "HDFC BANK LTD", "LES", "34", "28663.70", "32519.30", "SFT-017", DEPOSITORY),
)  # fmt: skip
# What the run must find, worked out here, never by the engine: the sales found in the tradebooks, the AIS's sales no
# tradebook shows, and the delivery sales the AIS leaves out, each by ISIN and day.
EXPECTED = {
    "found": [("INE062A01020", "2025-08-21"), ("INE002A01018", "2026-01-08"), ("INE062A01020", "2026-01-08"),
              ("INE040A01034", "2026-03-19")],
    "not_in_files": [("INE467B01029", "2025-08-21"), (FUND_ISIN, "2025-11-12")],
    "not_in_ais": [("INE009A01021", "2026-02-25")],
}  # fmt: skip


def sales_file(rows: tuple = SALES) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(HEADER)
    writer.writerows(rows)
    return out.getvalue().encode("utf-8")


def workbook(rows: tuple = SALES) -> bytes:
    """The sales as an Excel workbook: date cells, and quantities and rupees as numbers."""
    table: list[list[object]] = [list(HEADER)]
    for sold_on, isin, security, kind, quantity, value, cost, code, source in rows:
        table.append([date.fromisoformat(sold_on), isin, security, kind, float(quantity), float(value), float(cost), code,
                      source])  # fmt: skip
    return xlsx_writer.workbook(table, sheet="Sales")


WORKBOOK = workbook()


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
    return f"{number}/{month}/{year}"


EXPORT_HEADER = ["Sr. No.", "Date of Sale/Transfer", "Security Code (ISIN)", "Security Name", "Security Class", "Quantity",
                 "Sale Consideration", "Cost of Acquisition", "Information Code", "Information Source"]  # fmt: skip


def ais_export(rows: tuple = SALES) -> bytes:
    """The sales as an AIS-style download might print them (made up): the statement's name and year above the header."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["Annual Information Statement (made-up example)"])
    writer.writerow(["Financial Year 2025-26", "Sale of securities and units of mutual fund"])
    writer.writerow([])
    writer.writerow(EXPORT_HEADER)
    for number, (sold_on, isin, security, kind, quantity, value, cost, code, source) in enumerate(rows, start=1):
        writer.writerow([number, _dmy(sold_on), isin, security, kind, quantity, _grouped(Decimal(value)),
                         _grouped(Decimal(cost)), code, source])  # fmt: skip
    return out.getvalue().encode("utf-8")


AIS_MAP = {
    "format": "arthtrace.statement_map/v1",
    "id": "example-ais-sales",
    "version": 1,
    "kind": "ais.sale_of_securities",
    "title": "AIS-style download of sales of securities (made-up example)",
    "currency": "INR",
    "header": EXPORT_HEADER,
    "columns": {"sold_on": "Date of Sale/Transfer", "isin": "Security Code (ISIN)", "security": "Security Name",
                "security_class": "Security Class", "quantity": "Quantity", "sale_consideration": "Sale Consideration",
                "cost_of_acquisition": "Cost of Acquisition", "information_code": "Information Code",
                "reported_by": "Information Source"},
    "dates": "DD/MM/YYYY",
    "numbers": "1,23,456.78",
    "confirmed_by": "CA-01",
    "confirmed_on": "2026-12-25",
}  # fmt: skip

SALES_FILE, EXPORT_FILE, MAP_FILE = "ais-sales-2025-26.csv", "ais-download-2025-26.csv", "example-ais-sales.map.json"
CASE = {
    "firm_ref": "FIRM-DEMO",
    "case_ref": "SYN-AIS-001",
    "tax_year": "2025-26",
    "consent": {
        "notice_version": "synthetic-v1",
        "purposes": ["tax_working_paper"],
        "data_categories": ["broker_statements", "tax_statements"],
        "given_at": "2026-12-25T00:00:00+05:30",
        "channel": "synthetic test case",
    },
    "documents": [*TRADEBOOKS, SALES_FILE],
}
MAPPED_CASE = dict(CASE, case_ref="SYN-AIS-MAP", documents=[*TRADEBOOKS, EXPORT_FILE], maps=[MAP_FILE])


def _tradebooks(folder: Path, seeded: Path) -> None:
    for name in TRADEBOOKS:
        if not (seeded / name).is_file():
            raise SystemExit(f"{seeded / name} is missing: run python3 testpack/make_pack.py first")
        shutil.copyfile(seeded / name, folder / name)


def write(folder: Path, seeded: Path = SEEDED) -> Path:
    """The seeded tradebooks and the AIS's sales in the template, as a case."""
    folder.mkdir(parents=True, exist_ok=True)
    _tradebooks(folder, seeded)
    (folder / SALES_FILE).write_bytes(sales_file())
    (folder / "case.json").write_text(json.dumps(CASE, indent=2) + "\n", encoding="utf-8")
    return folder


def write_mapped(folder: Path, seeded: Path = SEEDED) -> Path:
    """The seeded tradebooks and the AIS-style download, with the CA's map of it, as a case."""
    folder.mkdir(parents=True, exist_ok=True)
    _tradebooks(folder, seeded)
    (folder / EXPORT_FILE).write_bytes(ais_export())
    (folder / MAP_FILE).write_text(json.dumps(AIS_MAP, indent=2) + "\n", encoding="utf-8")
    (folder / "case.json").write_text(json.dumps(MAPPED_CASE, indent=2) + "\n", encoding="utf-8")
    return folder


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "out"
    print(write(out / "ais", out / "seeded"))
    print(write_mapped(out / "ais-mapped", out / "seeded"))
