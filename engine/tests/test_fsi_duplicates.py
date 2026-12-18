"""FSI-DUP: a dividend given in two files is counted once, and the CA sees every copy (exception E4).

The files are made up: the CSV schedule and rates of fsi_samples.py and the PDF statements of
pdf_samples.py hold the same three dividends.
"""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook

from arth_engine import cli
from arth_engine.kernel import pdf
from arth_engine.local import load_case, local_ports
from arth_engine.outputs import write_all
from arth_engine.packs import FSI_DIVIDENDS
from arth_engine.runner import run

import fsi_samples  # testpack is on the path (conftest.py)
import pdf_samples

HEADER, *LINES = fsi_samples.DIVIDENDS.decode("utf-8").splitlines(keepends=True)
SEPTEMBER = LINES[0]  # 2025-09-15, Example Software Inc, USD 40.00, tax 10.00


def make_case(folder: Path, files: dict[str, bytes], **changes) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name, blob in files.items():
        (folder / name).write_bytes(blob)
    (folder / fsi_samples.RATES_FILE).write_bytes(fsi_samples.RATES)
    case = dict(fsi_samples.CASE, documents=list(files), **changes)
    (folder / "case.json").write_text(json.dumps(case), encoding="utf-8")
    return folder


def run_case(folder: Path):
    return run(load_case(folder), FSI_DIVIDENDS, local_ports(folder))


def totals(result) -> dict:
    by_country = result.manifest["computed"]["dividends"]["by_country"]
    return {country: str(entry["gross_inr"]) for country, entry in by_country.items()}


def test_the_schedule_and_the_statement_together_count_each_dividend_once(tmp_path):
    files = {"dividends.csv": fsi_samples.DIVIDENDS, "statement.pdf": pdf_samples.STATEMENT}
    result = run_case(make_case(tmp_path / "case", files))
    assert len(result.records) == 6 and len(result.findings) == 3
    kinds = {(finding.code, finding.severity, finding.check_id) for finding in result.findings}
    assert kinds == {("E4", "medium", "FSI-DUP")}
    assert totals(result) == {"GB": "8420.00", "US": "13261.18"}
    from_pdf = {dividend.id for dividend in result.records if dividend.source.page is not None}
    assert {record for finding in result.findings for record in finding.detail["excluded"]} == from_pdf
    assert all(finding.detail["what"] == "the same dividend in 2 files; counted once" for finding in result.findings)


def test_on_a_tie_the_file_the_case_gives_first_is_counted(tmp_path):
    files = {"statement.pdf": pdf_samples.STATEMENT, "dividends.csv": fsi_samples.DIVIDENDS}
    result = run_case(make_case(tmp_path / "case", files))
    from_csv = {dividend.id for dividend in result.records if dividend.source.page is None}
    assert {record for finding in result.findings for record in finding.detail["excluded"]} == from_csv
    assert totals(result) == {"GB": "8420.00", "US": "13261.18"}


def test_a_statement_and_an_unlocked_copy_of_it_count_once(tmp_path):
    copy = pdf.unlock(pdf_samples.LOCKED, pdf_samples.PASSWORD)
    assert copy != pdf_samples.STATEMENT  # different files, the same dividends
    result = run_case(make_case(tmp_path / "case", {"statement.pdf": pdf_samples.STATEMENT, "copy.pdf": copy}))
    assert len(result.findings) == 3 and totals(result) == {"GB": "8420.00", "US": "13261.18"}


def test_two_identical_lines_in_one_file_both_count_until_a_ca_confirms(tmp_path):
    twice = (HEADER + SEPTEMBER + "".join(LINES)).encode("utf-8")
    result = run_case(make_case(tmp_path / "case", {"dividends.csv": twice}))
    (finding,) = result.findings
    assert finding.detail["excluded"] == [] and len(finding.detail["counted"]) == 2
    assert finding.detail["what"].startswith("the same dividend 2 times in one file; all counted")
    assert totals(result)["US"] == "16461.18"  # 13,261.18 and the second 40.00 at 80.0000


def test_the_file_listing_a_dividend_most_often_is_counted(tmp_path):
    twice = (HEADER + SEPTEMBER + "".join(LINES)).encode("utf-8")
    result = run_case(make_case(tmp_path / "case", {"statement.pdf": pdf_samples.STATEMENT, "dividends.csv": twice}))
    september = next(item for item in result.findings if item.code == "E4" and item.detail["pay_date"] == "2025-09-15")
    assert len(september.detail["counted"]) == 2 and len(september.detail["excluded"]) == 1
    assert "counted 2 times, as the file listing it most often has it" in september.detail["what"]
    assert totals(result)["US"] == "16461.18"


def test_copies_that_disagree_on_tax_withheld_are_high_severity(tmp_path):
    changed = fsi_samples.DIVIDENDS.replace(b"USD,40.00,10.00", b"USD,40.00,12.00")
    files = {"dividends.csv": changed, "statement.pdf": pdf_samples.STATEMENT}
    result = run_case(make_case(tmp_path / "case", files))
    september = next(item for item in result.findings if item.code == "E4" and item.detail["pay_date"] == "2025-09-15")
    assert september.severity == "high" and "disagree on the source country or the tax withheld" in september.detail["what"]
    counted = next(dividend for dividend in result.records if dividend.id in september.detail["counted"])
    assert counted.tax_withheld.amount == Decimal("12.00")  # the schedule, given first, is the copy counted


def test_the_working_paper_and_the_command_line_show_every_copy(tmp_path, capsys):
    files = {"dividends.csv": fsi_samples.DIVIDENDS, "statement.pdf": pdf_samples.STATEMENT}
    folder = make_case(tmp_path / "case", files)
    first = run_case(folder)
    september = next(item for item in first.findings if item.code == "E4" and item.detail["pay_date"] == "2025-09-15")
    decision = {"exception_id": september.id, "decision": "accepted", "note": "same payment", "reviewer_ref": "CA-1"}
    folder = make_case(tmp_path / "case", files, decisions=[decision])
    result = run_case(folder)
    write_all(result, load_case(folder), tmp_path / "out")
    paper = load_workbook(tmp_path / "out" / "working_paper.xlsx")
    rows = list(paper["Exceptions"].iter_rows(min_row=2, values_only=True))
    assert len(rows) == 3 and {row[0] for row in rows} == {"E4"}
    accepted = next(row for row in rows if "statement.pdf page 1, line 7 (set aside)" in row[3])
    assert accepted[3].startswith("dividends.csv row 2 (counted)") and accepted[5] == "accepted"
    assert paper["Dividends"].max_row == 4  # the header and the three dividends counted
    status = next(row[1] for row in paper["Cover"].iter_rows(values_only=True) if row[0] == "Status")
    assert "3 exception(s) to review on the Exceptions tab" in status
    assert cli.main(["run", str(folder), "--pack", "fsi_dividends", "--out", str(tmp_path / "cli")]) == 0
    assert "US0000000001 on 2025-09-15, USD 40.00, 2 copies, 1 set aside" in capsys.readouterr().out
