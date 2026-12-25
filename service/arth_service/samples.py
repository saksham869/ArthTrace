"""Sample cases: a made-up client's year in a workflow, shipped inside ArthTrace, so a firm can see a finished
run, its exceptions and the lines behind each figure before it gives ArthTrace a real file.

The ITR-3 F&O sample's two tradebooks are the test pack's seeded case (testpack/make_pack.py): trades made up
on real NSE closing prices, with problems planted for the run to raise. The settlements sample is the test
pack's problem month (testpack/settlement_samples.py): a made-up gateway's report and a made-up bank statement,
with one problem of each kind planted. The payments sample is the test pack's problem month for payments
(testpack/payment_samples.py): a made-up company's approved payments and its made-up bank's payment report, with
one problem of each kind planted. The AIS sample is the ITR-3 sample's two tradebooks with the test pack's AIS
sales (testpack/ais_samples.py): made-up sales of the seeded client, with a sale through another broker, a fund's
units and a delivery sale left out planted. The tax deducted sample is the test pack's Form 26AS lines and bank
statement (testpack/tds_samples.py): a made-up client's year, with lines not marked final, interest with no bank
credit and two dividends that could pair either way planted. A test checks each sample is still the same bytes. A sample is filed under its own firm reference, SAMPLE, never the firm's own, so a sign-off or a map
tried on it never reaches the firm's cases; its files are synthetic, and every screen and export says so.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

FIRM = "SAMPLE"  # no firm may save it as its own reference
FILES = Path(__file__).resolve().parent / "sample_files"


@dataclass(frozen=True)
class Sample:
    workflow: str
    case_ref: str
    tax_year: str
    data_categories: tuple[str, ...]

    def files(self) -> list[tuple[str, bytes]]:
        """The sample's files, by name, as the test pack wrote them."""
        folder = FILES / self.workflow
        return [(path.name, path.read_bytes()) for path in sorted(folder.iterdir())
                if path.is_file() and not path.name.startswith(".")]  # fmt: skip


SAMPLES = {
    "itr3_fno": Sample("itr3_fno", "SAMPLE-FNO", "2025-26", ("broker_statements",)),
    "settlement_bank": Sample("settlement_bank", "SAMPLE-SETTLE", "2025-26", ("gateway_settlements", "bank_statements")),
    "payment_execution": Sample("payment_execution", "SAMPLE-PAY", "2025-26", ("approved_payments", "bank_payment_reports")),
    "ais_trades": Sample("ais_trades", "SAMPLE-AIS", "2025-26", ("broker_statements", "tax_statements")),
    "tds_bank": Sample("tds_bank", "SAMPLE-TDS", "2025-26", ("tax_statements", "bank_statements")),
}


def consent(sample: Sample, purpose: str, at: str) -> dict:
    """The sample's consent record, made with the sample: its files are made up, so no person gave it, and it
    says so as a synthetic case's consent does."""
    return {
        "notice_version": "synthetic-v1",
        "purposes": [purpose],
        "data_categories": list(sample.data_categories),
        "given_at": at,
        "channel": "sample case made by ArthTrace",
    }
