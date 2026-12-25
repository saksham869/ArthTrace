"""A payment gateway's settlements against the bank statement: the first workflow of Banking and Settlement.

Each settlement pairs with the bank line that prints its UTR, or else with the one bank line of its exact net
within three days (MATCH-SETTLEMENT-BANK). E22 is a settlement the bank credited short or over, E15 one with no
bank line, E16 one that could pair more than one way; the checks add E20, a line whose credit or debit does not
follow from its amount, fee and tax, E21, a settlement whose lines disagree on its UTR or date, and E23, a
payment not settled long after it was taken. The files come from testpack/settlement_samples.py: a made-up
gateway's report in ArthTrace's settlement report template and a made-up bank statement in its bank template.
"""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import load_workbook

from arth_engine import cli
from arth_engine.errors import CaseFileError, ConsentMissing, MissingInput, RowError
from arth_engine.export import formula_check
from arth_engine.local import load_case, local_ports
from arth_engine.outputs import write_all
from arth_engine.packs import PACKS, SETTLEMENT_BANK
from arth_engine.packs.payments.adapters.settlement_report import LAYOUT, XLSX_LAYOUT, SettlementReportTemplate
from arth_engine.packs.payments.model import SettlementLine
from arth_engine.runner import run

import bank_samples  # testpack is on the path (conftest.py)
import settlement_samples as samples


def make_case(folder: Path, report: bytes | None = samples.REPORT, *banks: bytes, case: dict | None = None,
              extra_reports: tuple[bytes, ...] = ()) -> Path:  # fmt: skip
    folder.mkdir(parents=True, exist_ok=True)
    names = []
    for index, blob in enumerate(((report,) if report is not None else ()) + extra_reports):
        names.append(f"settlements-{index + 1}.{'xlsx' if blob[:2] == b'PK' else 'csv'}")
        (folder / names[-1]).write_bytes(blob)
    for index, blob in enumerate(banks or (samples.BANK,)):
        names.append(f"bank-{index + 1}.csv")
        (folder / names[-1]).write_bytes(blob)
    (folder / "case.json").write_text(json.dumps(dict(case or samples.CASE, documents=names)), encoding="utf-8")
    return folder


def run_case(folder: Path):
    return run(load_case(folder), SETTLEMENT_BANK, local_ports(folder))


def by_settlement(result) -> dict[str, tuple[str, str]]:
    matched = result.matched
    return {s.settlement_id: (matched.status(s.id), matched.paired_by(s.id)) for s in matched.settlements}


def test_every_settlement_pairs_with_its_bank_line_by_its_utr_or_by_its_amount(tmp_path):
    result = run_case(make_case(tmp_path / "case"))
    assert result.findings == ()
    assert by_settlement(result) == {
        "setl_EX0001": ("matched", "UTR"),  # the UTR is the bank line's reference
        "setl_EX0002": ("matched", "UTR"),  # the UTR is in the narration only, a day later
        "setl_EX0003": ("matched", "amount and date"),  # no UTR at all, a day later
        "setl_EX0004": ("matched", "UTR"),
    }
    totals = result.computed.totals["settlements"]
    assert totals["settlements"]["count"] == 4 and totals["settlements"]["net"] == Decimal("24320.96")
    assert totals["bank"]["matched"]["count"] == 4 and totals["bank"]["not matched"]["count"] == 4
    assert totals["not_settled"] == {"count": 1, "net": Decimal("3904.62")}


def test_the_money_flows_from_payments_to_the_net_settled(tmp_path):
    flow = run_case(make_case(tmp_path / "case")).computed.totals["settlements"]["flow"]
    assert flow["payments"] == Decimal("32644.00")
    assert (flow["fees"], flow["tax"]) == (Decimal("652.88"), Decimal("117.54"))
    assert (flow["refunds"], flow["chargebacks"]) == (Decimal("799.00"), Decimal("2999.00"))
    assert (flow["adjustments_in"], flow["adjustments_out"]) == (Decimal("150.00"), Decimal("0.00"))
    expected = Decimal("32644.00") - Decimal("652.88") - Decimal("117.54") - Decimal("799.00") - Decimal("2999.00") + 150
    assert flow["from_amounts"] == flow["reported"] == expected
    assert flow["difference"] == 0


def test_each_kind_of_problem_raises_its_own_exception_once(tmp_path):
    result = run_case(make_case(tmp_path / "case", samples.PROBLEMS, samples.PROBLEM_BANK, case=samples.PROBLEM_CASE))
    found = {finding.code: finding for finding in result.findings}
    assert sorted(finding.code for finding in result.findings) == ["E15", "E16", "E20", "E21", "E22", "E23"]
    assert found["E20"].detail["difference"] == "0.38" and found["E20"].severity == "high"
    assert found["E22"].detail["difference"] == "-15.00" and "credited short by 15.00" in found["E22"].detail["what"]
    assert found["E15"].detail["settlement_id"] == "setl_EX0005"
    assert found["E21"].detail["settlement_id"] == "setl_EX0006" and "2026-03-29, 2026-03-30" in found["E21"].detail["what"]
    assert found["E23"].detail["days"] == 18 and found["E23"].severity == "medium"
    assert found["E16"].detail["settlements"] == ["setl_EX0003"] and len(found["E16"].detail["lines"]) == 3
    assert by_settlement(result) == {
        "setl_EX0001": ("matched", "UTR"),
        "setl_EX0002": ("matched", "UTR"),
        "setl_EX0003": ("ambiguous", ""),
        "setl_EX0004": ("credited short", "UTR"),
        "setl_EX0006": ("lines disagree", ""),
        "setl_EX0005": ("missing from the bank", ""),
    }
    flow = result.computed.totals["settlements"]["flow"]
    assert flow["difference"] == Decimal("0.38")
    records = {record.id for record in result.records}
    assert all(record in records for finding in result.findings for record in finding.record_ids)


def test_a_utr_wins_over_an_amount_and_a_second_line_with_it_is_ambiguous(tmp_path):
    net = samples.nets()
    lines = list(samples.bank_lines(net))
    # The first settlement's UTR printed on a second, unrelated line too: the engine picks neither.
    lines.insert(2, ("2026-03-05", "IMPS CR EXGWN26030400001 RETURNED", "", "0", "100.00"))
    result = run_case(make_case(tmp_path / "case", samples.REPORT, bank_samples.statement(tuple(lines), samples.OPENING)))
    assert by_settlement(result)["setl_EX0001"] == ("ambiguous", "")
    assert [finding.code for finding in result.findings] == ["E16"]
    assert "print the same reference" in result.findings[0].detail["what"]


def test_a_bank_line_more_than_three_days_after_the_settlement_does_not_pair_by_amount(tmp_path):
    net = samples.nets()
    lines = [line if "NEFT CR EXAMPLE GATEWAY" != line[1] else ("2026-03-22", *line[1:]) for line in samples.bank_lines(net)]
    result = run_case(make_case(tmp_path / "case", samples.REPORT, bank_samples.statement(tuple(lines), samples.OPENING)))
    assert by_settlement(result)["setl_EX0003"] == ("missing from the bank", "")
    assert [finding.code for finding in result.findings] == ["E15"]


def test_the_report_template_is_recognised_by_its_columns_only():
    adapter = SettlementReportTemplate()
    assert adapter.detect(samples.REPORT) == LAYOUT
    assert adapter.detect(samples.WORKBOOK) == XLSX_LAYOUT
    assert adapter.detect(samples.BANK) is None
    without = samples.REPORT.replace(b",settlement_utr", b"").replace(b",EXGWN", b",X")
    assert adapter.detect(without) is None
    assert "missing columns: settlement_utr" in adapter.explain(samples.REPORT.replace(b",settlement_utr,", b",utr,"))


def _changed(row: int, column: str, value: str) -> bytes:
    """The sample report with one cell changed: row as a spreadsheet numbers it, the header being row 1."""
    lines = samples.REPORT.decode().splitlines()
    cells = lines[row - 1].split(",")
    cells[samples.HEADER.index(column)] = value
    lines[row - 1] = ",".join(cells)
    return ("\n".join(lines) + "\n").encode()


@pytest.mark.parametrize(
    "row, column, value, said",
    [
        (2, "type", "sale", "is not one of payment, refund, chargeback, adjustment"),
        (2, "amount", "-1499.00", "below zero"),
        (2, "amount", "Rs1499", None),
        (2, "debit", "10.00", "a payment gives its settlement money, so its debit is zero"),
        (9, "credit", "5.00", "a refund takes money from its settlement, so its credit is zero"),
        (14, "debit", "5.00", "not both"),
        (2, "settled_on", "", "a settled line gives the date it was settled"),
        (18, "settlement_utr", "EXGWN99", "a line not settled leaves all three empty"),
        (2, "settled_on", "2026-03-01", "is before the line was created on 2026-03-02"),
        (3, "entity_id", "pay_EX0001", "repeats row 2: the same payment twice in one report"),
        (2, "created_on", "2026-02-30", "is not a real date"),
    ],
)
def test_a_line_that_does_not_read_is_refused_at_its_row_and_column(tmp_path, row, column, value, said):
    folder = make_case(tmp_path / "case", _changed(row, column, value))
    with pytest.raises(RowError) as refused:
        run_case(folder)
    message = str(refused.value)
    assert f"row {row}" in message and column in message
    if said:
        assert said in message


def test_the_report_kept_in_excel_gives_the_same_lines_matches_and_totals_as_its_csv(tmp_path):
    from_csv = run_case(make_case(tmp_path / "csv"))
    from_workbook = run_case(make_case(tmp_path / "xlsx", samples.WORKBOOK))

    def lines(result) -> list[tuple]:
        return [(line.type, line.entity_id, line.created_on, line.amount, line.fee, line.tax, line.debit, line.credit,
                 line.settlement_id, line.settlement_utr, line.settled_on)
                for line in sorted((r for r in result.records if isinstance(r, SettlementLine)), key=lambda l: l.sequence)]  # fmt: skip

    assert lines(from_workbook) == lines(from_csv)
    assert by_settlement(from_workbook) == by_settlement(from_csv)
    assert from_workbook.computed.totals == from_csv.computed.totals


def test_one_report_per_case_both_files_and_the_consent_purpose_are_needed(tmp_path):
    with pytest.raises(CaseFileError, match="one settlement report per case, and this case has 2"):
        run_case(make_case(tmp_path / "two", samples.REPORT, extra_reports=(samples.PROBLEMS,)))
    with pytest.raises(MissingInput):
        run_case(make_case(tmp_path / "no-report", None))
    taxed = dict(samples.CASE, consent=dict(samples.CASE["consent"], purposes=["tax_working_paper"]))
    with pytest.raises(ConsentMissing, match="payment_reconciliation"):
        run_case(make_case(tmp_path / "purpose", case=taxed))


def test_the_same_files_give_the_same_run_and_a_decision_changes_no_figure(tmp_path):
    folder = make_case(tmp_path / "case", samples.PROBLEMS, samples.PROBLEM_BANK, case=samples.PROBLEM_CASE)
    first, again = run_case(folder), run_case(folder)
    assert first.manifest_sha256 == again.manifest_sha256
    finding = next(f for f in first.findings if f.code == "E22")
    case = json.loads((folder / "case.json").read_text(encoding="utf-8"))
    case["decisions"] = [{"exception_id": finding.id, "decision": "accepted", "note": "the gateway confirmed a hold",
                          "reviewer_ref": "CA-01", "decided_at": "2026-12-25T10:00:00+05:30"}]  # fmt: skip
    (folder / "case.json").write_text(json.dumps(case), encoding="utf-8")
    decided = run_case(folder)
    assert decided.manifest_sha256 != first.manifest_sha256
    assert decided.computed.totals == first.computed.totals


def test_the_files_and_the_working_paper(tmp_path):
    folder = make_case(tmp_path / "case", samples.PROBLEMS, samples.PROBLEM_BANK, case=samples.PROBLEM_CASE)
    case = load_case(folder)
    result = run(case, SETTLEMENT_BANK, local_ports(folder))
    out = tmp_path / "out"
    checked = write_all(result, case, out)
    stored = json.loads((out / "settlements.json").read_text(encoding="utf-8"))
    assert [s["status"] for s in stored["settlements"]] == [
        "matched", "matched", "ambiguous", "credited short", "missing from the bank", "lines disagree",
    ]  # fmt: skip
    assert len((out / "statement_lines.jsonl").read_text(encoding="utf-8").splitlines()) == 21 + 10
    book = load_workbook(out / "working_paper.xlsx")
    assert book.sheetnames == ["Cover", "Summary", "Settlements", "Lines", "Bank", "Exceptions", "Sources"]
    assert book["Settlements"]["G2"].value == "=SUMIFS(Lines!$K$2:$K$22,Lines!$O$2:$O$22,C2)-SUMIFS(Lines!$J$2:$J$22,Lines!$O$2:$O$22,C2)"
    assert book["Lines"]["L2"].value == "=K2-J2" and book["Lines"]["N2"].value == "=L2-M2"
    assert sorted(row[0] for row in book["Exceptions"].iter_rows(min_row=2, values_only=True)) == [
        "E15", "E16", "E20", "E21", "E22", "E23",
    ]  # fmt: skip
    if formula_check.find_libreoffice() is None:
        assert checked.status == "skipped"
        pytest.skip("LibreOffice is not installed, so the formulas were not recalculated")
    assert (checked.status, checked.problems) == ("passed", [])


def test_the_command_line_prints_the_settlements(tmp_path, capsys):
    folder = make_case(tmp_path / "case", samples.PROBLEMS, samples.PROBLEM_BANK, case=samples.PROBLEM_CASE)
    out = tmp_path / "out"
    assert cli.main(["run", str(folder), "--pack", "settlement_bank", "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "Gateway settlements against the bank, within 3 days (rules awaiting CA confirmation)" in printed
    assert "3 paired with their bank line (3 by UTR, 0 by amount and date), of which 1 credited short (₹4,929.84)" in printed
    assert "E22 high" in printed and "bank-1.csv row 9 (the bank line)" in printed
    assert cli.main(["verify", str(folder), str(out)]) == 0


def test_the_workflow_is_listed_with_what_it_reads():
    pack = PACKS["settlement_bank"]
    assert pack.purpose == "payment_reconciliation"
    assert pack.inputs == ("gateway.settlement_report", "bank.statement")
    assert "settlement_utr" in pack.reads and [rule.id for rule in pack.rule_catalog] == [
        "MATCH-SETTLEMENT-BANK", "SETTLEMENT-BANK-TOTALS",
    ]  # fmt: skip
