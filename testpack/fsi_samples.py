"""Made-up files for the Schedule FSI workflow (dividends from abroad), shared by the engine's and
the service's tests. The companies, ISINs and SBI rates are not real.

    DIVIDENDS  ArthTrace's dividend schedule: two US dividends and one UK dividend in 2025-26
    WORKBOOK   the same schedule as an Excel workbook: pay dates as date cells, amounts as numbers
    RATES      SBI TT buying rates for the dates those dividends need, made up
    CA_INPUTS  what a CA gives for the foreign tax credit, made up: the rate of Indian tax and the US treaty rate
    CASE       a case.json for them, with synthetic consent and the CA's inputs

    python3 testpack/fsi_samples.py   writes them to testpack/out/fsi; then, from engine/,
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

import json
import sys
from datetime import date
from pathlib import Path

import xlsx_writer

DIVIDENDS = (
    b"pay_date,payer,isin,country,currency,gross,tax_withheld\n"
    b"2025-09-15,Example Software Inc,US0000000001,US,USD,40.00,10.00\n"
    b"2025-11-20,Example Software Inc,US0000000001,US,USD,123.45,30.86\n"
    b"2026-03-10,Sample Pharma plc,GB0000000002,GB,GBP,80.00,0.00\n"
)
WORKBOOK = xlsx_writer.workbook(
    [
        ["pay_date", "payer", "isin", "country", "currency", "gross", "tax_withheld"],
        [date(2025, 9, 15), "Example Software Inc", "US0000000001", "US", "USD", 40.0, 10.0],
        [date(2025, 11, 20), "Example Software Inc", "US0000000001", "US", "USD", 123.45, 30.86],
        [date(2026, 3, 10), "Sample Pharma plc", "GB0000000002", "GB", "GBP", 80.0, 0.0],
    ],
    sheet="Dividends",
)
RATES = (
    b"date,currency,rate\n"
    b"2025-08-29,USD,80.0000\n"
    b"2025-10-31,USD,81.5000\n"
    b"2026-02-27,GBP,105.2500\n"
    b"2026-02-27,USD,82.2500\n"
)
DIVIDENDS_FILE = "dividends.csv"
WORKBOOK_FILE = "dividends.xlsx"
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


def write(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / DIVIDENDS_FILE).write_bytes(DIVIDENDS)
    (folder / WORKBOOK_FILE).write_bytes(WORKBOOK)
    (folder / RATES_FILE).write_bytes(RATES)
    (folder / "case.json").write_text(json.dumps(CASE, indent=2) + "\n", encoding="utf-8")
    return folder


if __name__ == "__main__":
    where = write(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "out" / "fsi")
    print(f"Wrote {where}")
