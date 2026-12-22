"""The second workflow, Schedule FSI for dividends from abroad (steps 4 and 5 of the shared-engine plan).

A non-trade record goes from intake to evidence and a working paper with no kernel code of its own,
and reference data enters the run: changing one rate changes the run hash. The files come from
testpack/fsi_samples.py and are made up: the companies, ISINs and SBI rates are not real.
"""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from arth_engine import cli
from arth_engine.errors import CaseFileError, InputNotUsed, MissingInput, RowError, UnknownLayout
from arth_engine.export import formula_check
from arth_engine.kernel.ids import document_id
from arth_engine.local import load_case, local_ports
from arth_engine.outputs import write_all
from arth_engine.packs import FSI_DIVIDENDS, ITR3_FNO
from arth_engine.runner import run

from fsi_samples import CASE, DIVIDENDS, RATES, WORKBOOK  # testpack is on the path (conftest.py)


def make_case(folder: Path, *, dividends: bytes = DIVIDENDS, rates: bytes = RATES, **changes) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "dividends.csv").write_bytes(dividends)
    (folder / "sbi-tt-rates.csv").write_bytes(rates)
    (folder / "case.json").write_text(json.dumps({**CASE, **changes}), encoding="utf-8")
    return folder


def run_fsi(folder: Path):
    return run(load_case(folder), FSI_DIVIDENDS, local_ports(folder))


def test_each_dividend_is_a_record_tied_to_its_row(tmp_path):
    result = run_fsi(make_case(tmp_path / "case"))
    assert [dividend.source.row for dividend in sorted(result.records, key=lambda d: d.source.row)] == [2, 3, 4]
    assert all(dividend.raw_row_id in {row.id for row in result.raw_rows} for dividend in result.records)
    assert result.stages[2] == ("standardise", "3 dividends, each tied to its source row")


def test_dividends_are_converted_at_sbi_rates_and_totalled_by_country(tmp_path):
    result = run_fsi(make_case(tmp_path / "case"))
    lines = {dividend.pay_date: conversion for dividend, conversion in result.computed.lines}
    weekend = lines["2025-09-15"]  # 31 August 2025 was a Sunday
    assert (weekend.specified_date, weekend.rate_date) == ("2025-08-31", "2025-08-29")
    assert weekend.converted.amount == Decimal("3200")
    exact = lines["2025-11-20"]  # 123.45 x 81.5 = 10061.175: kept exact, shown at 10061.18
    assert (exact.specified_date, exact.rate_date) == ("2025-10-31", "2025-10-31")
    assert exact.converted.amount == Decimal("10061.175")
    assert lines["2026-03-10"].rate_date == "2026-02-27"  # 28 February 2026 was a Saturday
    totals = result.manifest["computed"]["dividends"]
    assert totals["by_country"] == {
        "GB": {"count": 1, "gross_inr": Decimal("8420.00")},
        "US": {"count": 2, "gross_inr": Decimal("13261.18")},
    }
    assert (totals["count"], totals["gross_inr"], totals["rates_from_an_earlier_date"]) == (3, Decimal("21681.18"), 2)
    assert [rule["id"] for rule in result.manifest["rules"]] == ["FSI-DIVIDENDS", "FTC", "FX-SBI-TT"]
    assert all(rule["ca_confirmed"] is False for rule in result.manifest["rules"])


def test_a_schedule_kept_in_excel_gives_the_same_figures_as_its_csv(tmp_path):
    from_csv = run_fsi(make_case(tmp_path / "csv"))
    folder = make_case(tmp_path / "xlsx", documents=["dividends.xlsx"])
    (folder / "dividends.xlsx").write_bytes(WORKBOOK)
    from_book = run_fsi(folder)
    assert from_book.documents[0].layout == "arthtrace.foreign_dividends_xlsx/v1"
    assert from_book.manifest["computed"] == from_csv.manifest["computed"]

    def values(result):
        return [(d.source.row, d.pay_date, d.payer, d.isin, d.country, d.gross, d.tax_withheld)
                for d in sorted(result.records, key=lambda d: d.source.row)]  # fmt: skip

    assert values(from_book) == values(from_csv)
    raw = {row.source.row: dict(row.cells) for row in from_book.raw_rows}
    # The cells as they hold them: the CSV writes 2025-09-15, 40.00 and 0.00.
    assert (raw[2]["pay_date"], raw[2]["gross"], raw[4]["tax_withheld"]) == ("2025-09-15", "40", "0")


def test_the_manifest_names_the_rate_file_by_its_hash(tmp_path):
    result = run_fsi(make_case(tmp_path / "case"))
    assert result.manifest["format"] == "arthtrace.manifest/0.7"
    assert result.manifest["references"] == [{"kind": "sbi.tt_buying_rates", "sha256": document_id(RATES)}]
    assert result.manifest["records"]["conversions"]["count"] == 3


def test_changing_one_rate_changes_the_run_hash_and_the_figures(tmp_path):
    before = run_fsi(make_case(tmp_path / "before"))
    after = run_fsi(make_case(tmp_path / "after", rates=RATES.replace(b"81.5000", b"81.6000")))
    assert after.manifest_sha256 != before.manifest_sha256
    assert after.manifest["computed"]["dividends"]["gross_inr"] == Decimal("21693.52")  # 123.45 x 81.6 = 10073.52


def test_a_rate_no_dividend_uses_still_changes_the_run_hash(tmp_path):
    before = run_fsi(make_case(tmp_path / "before"))
    after = run_fsi(make_case(tmp_path / "after", rates=RATES + b"2025-12-31,USD,83.0000\n"))
    assert after.manifest_sha256 != before.manifest_sha256  # a different rate file is a different run
    assert after.manifest["computed"] == before.manifest["computed"]


def test_the_same_case_gives_the_same_hash(tmp_path):
    assert run_fsi(make_case(tmp_path / "a")).manifest_sha256 == run_fsi(make_case(tmp_path / "b")).manifest_sha256


def test_reference_data_is_required_and_must_be_the_kind_the_workflow_reads(tmp_path):
    with pytest.raises(MissingInput):
        run_fsi(make_case(tmp_path / "none", references={}))
    with pytest.raises(InputNotUsed):
        run_fsi(make_case(tmp_path / "other", references={"rbi.reference_rates": "sbi-tt-rates.csv"}))
    with pytest.raises(CaseFileError):
        run_fsi(make_case(tmp_path / "missing", references={"sbi.tt_buying_rates": "no-such-file.csv"}))
    with pytest.raises(CaseFileError):
        load_case(make_case(tmp_path / "both", documents=["dividends.csv", "sbi-tt-rates.csv"]))


def test_the_f_and_o_workflow_refuses_a_rate_file_it_does_not_use(tmp_path):
    with pytest.raises(InputNotUsed):
        run(load_case(make_case(tmp_path / "case", ca_inputs=None)), ITR3_FNO, local_ports(tmp_path / "case"))


def test_the_f_and_o_workflow_refuses_ca_inputs_it_does_not_take(tmp_path):
    with pytest.raises(CaseFileError, match="'indian_tax_rate' is not a CA input the itr3_fno workflow takes"):
        run(load_case(make_case(tmp_path / "case")), ITR3_FNO, local_ports(tmp_path / "case"))


def test_without_listed_documents_the_rate_file_is_not_read_as_one(tmp_path):
    case = {key: value for key, value in CASE.items() if key != "documents"}
    folder = tmp_path / "case"
    folder.mkdir()
    (folder / "dividends.csv").write_bytes(DIVIDENDS)
    (folder / "sbi-tt-rates.csv").write_bytes(RATES)
    (folder / "case.json").write_text(json.dumps(case), encoding="utf-8")
    assert load_case(folder).documents == ("dividends.csv",)


def test_without_listed_documents_the_lock_file_excel_keeps_is_not_read(tmp_path):
    case = {key: value for key, value in CASE.items() if key != "documents"}
    folder = tmp_path / "case"
    folder.mkdir()
    (folder / "dividends.xlsx").write_bytes(WORKBOOK)
    (folder / "~$dividends.xlsx").write_bytes(b"\x0bAsha Verma (made up)" + bytes(40))  # while Excel has it open
    (folder / "sbi-tt-rates.csv").write_bytes(RATES)
    (folder / "case.json").write_text(json.dumps(case), encoding="utf-8")
    assert load_case(folder).documents == ("dividends.xlsx",)
    assert run_fsi(folder).manifest["computed"]["dividends"]["count"] == 3


@pytest.mark.parametrize(
    ("row", "column"),
    [
        (b"2025-09-15,X Inc,US0000000001,US,INR,40.00,0\n", "currency"),
        (b"15-09-2025,X Inc,US0000000001,US,USD,40.00,0\n", "pay_date"),
        (b"2025-09-15,X Inc,NOT-AN-ISIN,US,USD,40.00,0\n", "isin"),
        (b"2025-09-15,X Inc,US0000000001,USA,USD,40.00,0\n", "country"),
        (b"2025-09-15,X Inc,US0000000001,US,USD,40.00,50.00\n", "tax_withheld"),
        (b"2025-09-15,X Inc,US0000000001,US,USD,4e1,0\n", "gross"),
    ],
)
def test_the_dividend_schedule_is_read_strictly(tmp_path, row, column):
    header = DIVIDENDS.split(b"\n", 1)[0] + b"\n"
    with pytest.raises(RowError) as refused:
        run_fsi(make_case(tmp_path / "case", dividends=header + row))
    assert refused.value.column == column


def test_a_dividend_paid_outside_the_tax_year_is_refused(tmp_path):
    header = DIVIDENDS.split(b"\n", 1)[0] + b"\n"
    with pytest.raises(RowError) as refused:
        run_fsi(make_case(tmp_path / "case", dividends=header + b"2026-04-02,X Inc,US0000000001,US,USD,40.00,0\n"))
    assert refused.value.column == "pay_date"


def test_any_other_layout_is_refused(tmp_path):
    with pytest.raises(UnknownLayout):
        run_fsi(make_case(tmp_path / "case", dividends=b"date,company,amount\n2025-09-15,X Inc,40\n"))


def test_the_working_paper_recalculates_to_the_engines_figures(tmp_path):
    folder = make_case(tmp_path / "case")
    case = load_case(folder)
    result = run(case, FSI_DIVIDENDS, local_ports(folder))
    checked = write_all(result, case, tmp_path / "out")
    expected = "passed" if formula_check.find_libreoffice() else "skipped"
    assert checked.status == expected, checked.problems
    if expected == "passed":
        # FSI: three dividends, two countries and the total (6). The credit: the two dividends with tax
        # withheld (its rupees, income, treaty limit and creditable rupees: 8), the US (5) and the total (6).
        assert checked.checked == 25
    written = sorted(path.name for path in (tmp_path / "out").iterdir())
    assert written == [
        "dividends.json", "dividends.jsonl", "documents.json", "findings.json", "manifest.json",
        "raw_rows.jsonl", "references.json", "working_paper.xlsx",
    ]  # fmt: skip
    again = tmp_path / "again"
    write_all(result, case, again)
    assert (again / "working_paper.xlsx").read_bytes() == (tmp_path / "out" / "working_paper.xlsx").read_bytes()


def test_the_command_line_runs_verifies_and_shows_the_second_workflow(tmp_path, capsys):
    folder, out = make_case(tmp_path / "case"), tmp_path / "out"
    assert cli.main(["run", str(folder), "--out", str(out), "--pack", "fsi_dividends"]) == 0
    printed = capsys.readouterr().out
    assert "Dividends: 3, each tied to its source row" in printed and "US: 2 dividends, ₹13,261.18" in printed
    assert cli.main(["verify", str(folder), str(out)]) == 0
    dividend_id = json.loads((out / "dividends.jsonl").read_text().splitlines()[0])["id"]
    assert cli.main(["show", str(out), dividend_id[:12]]) == 0
    assert "Source: dividends.csv" in capsys.readouterr().out
