"""Tax deducted at source against the bank: every line of Form 26AS, and each payment of interest or a dividend found
in the client's bank statement.

TDS-CREDIT raises each line Form 26AS does not mark final (E35): unmatched or overbooked at high severity, provisional
at medium. MATCH-TDS-BANK pairs each line of interest or a dividend with the one bank credit of its net, the amount
paid less the tax deducted, within three days: E36 for a line with no bank credit, E16 for a pairing that could go
more than one way. Lines of other sections are listed and not compared. TDS-BANK-TOTALS adds up the tax by status,
kind and deductor. The lines and the bank statement are testpack/tds_samples.py's, made up.
"""
from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import load_workbook

from arth_engine import cli
from arth_engine.errors import MissingInput, RowError
from arth_engine.export import formula_check
from arth_engine.kernel import maps
from arth_engine.local import load_case, local_ports
from arth_engine.outputs import write_all
from arth_engine.packs import PACKS, TDS_BANK
from arth_engine.packs.tds.adapters import lines_map
from arth_engine.packs.tds.adapters.lines import TdsLinesTemplate
from arth_engine.packs.tds.model import income_kind, tan_problem
from arth_engine.runner import run

import tds_samples as samples  # testpack is on the path (conftest.py)


def make_case(folder: Path, lines: bytes | None = None, *, name: str = samples.LINES_FILE, bank: bool = True,
              statement_map: dict | None = None) -> Path:  # fmt: skip
    folder.mkdir(parents=True, exist_ok=True)
    documents = []
    if lines is not None:
        (folder / name).write_bytes(lines)
        documents.append(name)
    if bank:
        (folder / samples.BANK_FILE).write_bytes(samples.bank_file())
        documents.append(samples.BANK_FILE)
    case = dict(samples.CASE, documents=documents)
    if statement_map is not None:
        (folder / samples.MAP_FILE).write_text(json.dumps(statement_map), encoding="utf-8")
        case["maps"] = [samples.MAP_FILE]
    (folder / "case.json").write_text(json.dumps(case), encoding="utf-8")
    return folder


def run_case(folder: Path):
    return run(load_case(folder), TDS_BANK, local_ports(folder))


def lines_with(*changes: tuple[int, int, str]) -> bytes:
    """LINES with cells changed: (row, column, value), by index into samples.LINES and samples.HEADER."""
    rows = [list(row) for row in samples.LINES]
    for row, column, value in changes:
        rows[row][column] = value
    return samples.lines_file(tuple(tuple(row) for row in rows))


def statuses(result) -> dict[str, list[tuple[str, str]]]:
    matched = result.matched
    found: dict[str, list[tuple[str, str]]] = {state: [] for state in ("found", "no bank credit", "ambiguous", "not compared")}
    for line in matched.lines:
        found[matched.status(line.id)].append((line.tan, line.paid_on))
    return {state: sorted(items) for state, items in found.items()}


def codes(result) -> list[tuple[str, str]]:
    return sorted((finding.code, finding.severity) for finding in result.findings)


def test_each_interest_and_dividend_line_is_found_in_the_bank_or_raised(tmp_path):
    result = run_case(make_case(tmp_path / "case", samples.lines_file()))
    got = statuses(result)
    for state in ("found", "no bank credit", "ambiguous", "not compared"):
        assert got[state] == sorted(samples.EXPECTED[state]), state
    assert codes(result) == samples.EXPECTED["findings"]
    missing = next(line for line in result.matched.lines if result.matched.status(line.id) == "no bank credit")
    assert missing.amount_paid.amount == Decimal("8400.00") and missing.net == Decimal("7560.00")
    found = next(line for line in result.matched.lines if line.tan == samples.POWER[1])
    credit = result.matched.partner_of(found.id)
    assert credit.posted == "2025-09-22" and credit.credit.amount == Decimal("10800.00")
    finding = next(f for f in result.findings if f.code == "E36")
    assert "no credit of the 7560.00 left within 3 days" in finding.detail["what"]
    assert finding.detail["lines"][0]["row"] == 10 and finding.detail["lines"][0]["role"] == "the line in Form 26AS"


def test_the_status_of_booking_raises_what_form_26as_does_not_mark_final(tmp_path):
    result = run_case(make_case(tmp_path / "case", samples.lines_file()))
    raised = {f.detail["status"]: f for f in result.findings if f.code == "E35"}
    assert {status: f.severity for status, f in raised.items()} == {"U": "high", "O": "high", "P": "medium"}
    assert "as unmatched (U), 1200.00 deducted, 0.00 shown as deposited" in raised["U"].detail["what"]
    assert "Pay and Accounts Officer" in raised["P"].detail["what"]
    final = run_case(make_case(tmp_path / "final", lines_with((10, 4, "F"), (11, 4, "F"), (12, 4, "F"))))
    assert [f.code for f in final.findings] == ["E16", "E36"]
    totals = result.computed.totals["tds"]
    assert totals["status"]["final"]["count"] == 12 and totals["status"]["not final"]["tax_deducted"] == Decimal("3800.00")
    assert totals["short"] == {"count": 1, "difference": Decimal("1200.00")}


def test_a_line_with_no_status_raises_nothing_and_counts_apart(tmp_path):
    result = run_case(make_case(tmp_path / "case", lines_with((10, 4, ""), (10, 5, ""), (10, 8, ""))))
    assert sorted(f.detail["status"] for f in result.findings if f.code == "E35") == ["O", "P"]
    totals = result.computed.totals["tds"]
    assert totals["status"]["not given"] == {"count": 1, "amount_paid": Decimal("12000.00"),
                                             "tax_deducted": Decimal("1200.00"), "tds_deposited": Decimal("0.00")}  # fmt: skip
    assert totals["lines"]["tds_deposited"] == Decimal("45065.00") and totals["short"]["count"] == 0


def test_a_line_pairs_with_its_net_within_three_days_and_not_after(tmp_path):
    # Example Industries' dividend is credited on 2025-08-14; its line moved three days before still pairs, four does not.
    near = run_case(make_case(tmp_path / "near", lines_with((9, 3, "2025-08-11"))))
    assert (samples.INDUSTRIES[1], "2025-08-11") in statuses(near)["found"]
    far = run_case(make_case(tmp_path / "far", lines_with((9, 3, "2025-08-10"))))
    assert (samples.INDUSTRIES[1], "2025-08-10") in statuses(far)["no bank credit"]


def test_the_net_must_equal_the_bank_credit_to_the_paisa(tmp_path):
    result = run_case(make_case(tmp_path / "case", lines_with((9, 7, "325.01"))))
    assert (samples.INDUSTRIES[1], "2025-08-14") in statuses(result)["no bank credit"]
    assert codes(result).count(("E36", "medium")) == 2


def test_lines_of_other_sections_and_lines_taxed_in_full_are_listed_not_compared(tmp_path):
    result = run_case(make_case(tmp_path / "case", lines_with((9, 2, "194J"), (10, 7, "12000.00"))))
    got = statuses(result)
    assert (samples.INDUSTRIES[1], "2025-08-14") in got["not compared"]
    assert (samples.POWER[1], "2025-09-19") in got["not compared"]
    credits = [line for line in result.matched.bank if result.matched.status(line.id) == "not matched" and line.credit.amount]
    assert sum((line.credit.amount for line in credits), Decimal("0")) == Decimal("12") * samples.SALARY + Decimal(
        "1200.00") + Decimal("2925.00") + Decimal("10800.00")  # fmt: skip
    assert result.computed.totals["tds"]["kinds"]["other"]["count"] == 5


def test_sections_are_read_under_both_acts():
    for section, kind in (
        ("194A", "interest"), ("193", "interest"), ("194", "dividend"), ("194 A", "interest"), ("TDS-194A", "interest"),
        ("Section 194", "dividend"), ("192", ""), ("194J", ""), ("1019", "interest"), ("1020", "interest"),
        ("1021", "interest"), ("1022", "interest"), ("1029", "dividend"), ("1013", ""),
        ("393(1) [Table: Sl. No. 5 (i)]", "interest"), ("393(1) [Table: Sl. No. 5 (ii).D(a)]", "interest"),
        ("393(1) [Table: Sl. No. 5 (iii)]", "interest"), ("393(1) [Table S. No. 7]", "dividend"),
        ("393(1) [Table: Sl. No. 6(i)]", ""),
    ):  # fmt: skip
        assert income_kind(section) == kind, section


def test_lines_under_the_new_act_pair_as_the_old_ones_do(tmp_path):
    old = run_case(make_case(tmp_path / "old", samples.lines_file()))
    new = run_case(make_case(tmp_path / "new", lines_with((4, 2, "1021"), (5, 2, "393(1) [Table: Sl. No. 5 (ii).D(b)]"),
                                                          (9, 2, "1029"), (11, 2, "1019"))))  # fmt: skip
    assert statuses(new) == statuses(old) and codes(new) == codes(old)


def test_a_pairing_that_could_go_more_than_one_way_is_listed_never_picked(tmp_path):
    result = run_case(make_case(tmp_path / "case", samples.lines_file()))
    (group,) = result.matched.result.ambiguous
    assert len(group.left) == 2 and len(group.right) == 2
    finding = next(f for f in result.findings if f.code == "E16")
    assert [item["row"] for item in finding.detail["lines"]] == [15, 16, 29, 30]
    assert "the CA decides which pair, from the bank's narration" in finding.detail["what"]


def test_the_workbook_and_the_map_read_the_same_lines(tmp_path):
    template = run_case(make_case(tmp_path / "csv", samples.lines_file()))
    book = run_case(make_case(tmp_path / "xlsx", samples.WORKBOOK, name="tds-lines.xlsx"))
    mapped = run_case(make_case(tmp_path / "map", samples.download(), name=samples.DOWNLOAD_FILE,
                                statement_map=samples.LINES_MAP))  # fmt: skip
    for other in (book, mapped):
        assert statuses(other) == statuses(template)
        assert other.computed.totals == template.computed.totals
        assert codes(other) == codes(template)
    assert [m.id for m in mapped.maps] == ["example-form-26as"]
    assert book.documents[0].layout == "arthtrace.tds_lines_xlsx/v1"
    assert mapped.matched.lines[0].remarks == "-" and template.matched.lines[0].remarks == ""


def test_the_template_refuses_what_is_not_a_line(tmp_path):
    for change, said in (
        ((4, 1, "ZZZE0002B"), "is not a TAN"),
        ((4, 1, "ZZZ100002B"), "is not a TAN"),
        ((4, 0, ""), "every line gives its deductor's name"),
        ((4, 2, ""), "every line gives the section"),
        ((4, 3, "30/06/2025"), "is not a YYYY-MM-DD date"),
        ((4, 3, "2025-06-31"), "is not a real date"),
        ((4, 5, "25-07-2025"), "is not a YYYY-MM-DD date"),
        ((4, 4, "X"), "is not a status of booking: Form 26AS prints F (final), U (unmatched), P (provisional), O"),
        ((4, 6, "-12500.00"), "is below zero"),
        ((4, 7, ""), "every line gives the amount paid and the tax deducted"),
        ((4, 6, "12,500.00"), "is not a plain decimal"),
    ):  # fmt: skip
        with pytest.raises(RowError, match=re.escape(said)):
            run_case(make_case(tmp_path / f"case-{change[0]}-{change[1]}-{len(said)}", lines_with(change)))
    lowered = run_case(make_case(tmp_path / "lower", lines_with((4, 1, "zzze00002b"), (4, 4, "f"), (4, 8, ""))))
    first = next(line for line in lowered.matched.lines if line.paid_on == "2025-06-30" and line.kind == "interest")
    assert (first.tan, first.status, first.tds_deposited) == ("ZZZE00002B", "F", None)


def test_tan_shape():
    assert tan_problem("ZZZE00002B") == "" and "is not a TAN" in tan_problem("ZZZE0002BB")
    assert "four letters, five digits, then a letter" in tan_problem("1ZZE00002B")


def test_a_case_needs_both_form_26as_and_the_bank(tmp_path):
    with pytest.raises(MissingInput, match="tax.tds_lines"):
        run_case(make_case(tmp_path / "no-lines"))
    with pytest.raises(MissingInput, match="bank.statement"):
        run_case(make_case(tmp_path / "no-bank", samples.lines_file(), bank=False))


def test_a_map_of_tax_deducted_says_what_it_needs():
    def refused(**changes) -> str:
        raw = dict(samples.LINES_MAP, **changes)
        return lines_map.check(maps.parse(raw, "map"))

    assert refused() == ""
    columns = dict(samples.LINES_MAP["columns"])
    del columns["tan"]
    assert refused(columns=columns) == "the map names no column for tan"
    assert "has no field amount" in refused(columns=dict(samples.LINES_MAP["columns"], amount="Sr. No."))
    assert "gives INR as its currency, or none" in refused(currency="USD")
    assert refused(currency="") == ""
    assert "order is for a statement" in refused(order="oldest first")
    assert "F, U, P or O as Form 26AS prints it" in refused(types={"F": "final"})
    optional = {field: title for field, title in samples.LINES_MAP["columns"].items() if field in lines_map.REQUIRED}
    assert refused(columns=optional) == ""


def test_a_tried_map_says_what_it_read():
    statement_map = maps.parse(samples.LINES_MAP, "map")
    adapter = lines_map.MappedTdsLines(statement_map)
    blob = samples.download()
    layout = adapter.detect(blob)
    assert layout == statement_map.layout
    found = adapter.map(adapter.parse(blob, layout, "0" * 64, "download.csv"), layout, "download.csv")
    summary = lines_map.summary(found)
    assert summary.said == ("15 lines of tax deducted by 8 deductors from 2025-06-30 to 2026-03-31: 1062650.00 paid or "
                            "credited and 46265.00 deducted, in rupees; 7 of interest, 4 of dividends and 4 of other "
                            "sections; 3 lines are not marked final")  # fmt: skip
    assert len(summary.lines) == 15
    assert summary.facts == {"deductors": 8, "interest": 7, "dividends": 4, "others": 4, "not_final": 3,
                             "first": "2025-06-30", "last": "2026-03-31", "amount_paid": "1062650.00",
                             "tax_deducted": "46265.00"}  # fmt: skip
    assert summary.lines[10]["booking_status"] == "U" and summary.lines[10]["tds_deposited"] == "0.00"
    assert TdsLinesTemplate().detect(blob) is None and "differs" not in TdsLinesTemplate().explain(samples.lines_file())


def test_the_same_files_give_the_same_run_and_a_decision_changes_no_figure(tmp_path):
    folder = make_case(tmp_path / "case", samples.lines_file())
    first, again = run_case(folder), run_case(folder)
    assert first.manifest_sha256 == again.manifest_sha256
    finding = next(f for f in first.findings if f.code == "E36")
    case = json.loads((folder / "case.json").read_text(encoding="utf-8"))
    case["decisions"] = [{"exception_id": finding.id, "decision": "noted", "note": "interest on a cumulative deposit",
                          "reviewer_ref": "CA-01", "decided_at": "2026-12-26T10:00:00+05:30"}]  # fmt: skip
    (folder / "case.json").write_text(json.dumps(case), encoding="utf-8")
    decided = run_case(folder)
    assert decided.manifest_sha256 != first.manifest_sha256
    assert decided.computed.totals == first.computed.totals


def test_the_files_and_the_working_paper(tmp_path):
    folder = make_case(tmp_path / "case", samples.lines_file())
    case = load_case(folder)
    result = run(case, TDS_BANK, local_ports(folder))
    out = tmp_path / "out"
    checked = write_all(result, case, out)
    stored = json.loads((out / "tds.json").read_text(encoding="utf-8"))
    assert [line["bank"] for line in stored["lines"]][:6] == ["not compared", "found", "found", "found", "not compared",
                                                              "found"]  # fmt: skip
    totals = stored["totals"]["tds"]
    assert totals["lines"] == {"count": 15, "amount_paid": "1062650.00", "tax_deducted": "46265.00",
                               "tds_deposited": "45065.00"}  # fmt: skip
    assert totals["bank"]["found"] == {"count": 8, "net": "82125.00", "amount_paid": "91250.00"}
    assert [d["tan"] for d in totals["deductors"]][:2] == [samples.EMPLOYER[1], samples.BANK[1]]
    assert totals["deductors"][1] == {"tan": samples.BANK[1], "deductor": samples.BANK[0], "count": 5,
                                      "amount_paid": "58400.00", "tax_deducted": "5840.00", "tds_deposited": "5840.00",
                                      "final_deposited": "5840.00"}  # fmt: skip
    assert len((out / "statement_lines.jsonl").read_text(encoding="utf-8").splitlines()) == 15 + 35
    book = load_workbook(out / "working_paper.xlsx")
    assert book.sheetnames == ["Cover", "Summary", "TDS", "Deductors", "Bank", "Exceptions", "Sources"]
    assert book["TDS"]["N2"].value == "=J2-K2" and book["TDS"]["M2"].value == "=IF(ISBLANK(L2),0,MAX(K2-L2,0))"
    assert book["TDS"]["Q2"].value == "=SUMIFS(Bank!$G$2:$G$36,Bank!$B$2:$B$36,P2)"
    assert book["Deductors"]["G2"].value == '=SUMIFS(TDS!$L$2:$L$16,TDS!$D$2:$D$16,A2,TDS!$H$2:$H$16,"F")'
    assert book["Bank"]["K2"].value == "=SUMIFS(TDS!$N$2:$N$16,TDS!$B$2:$B$16,J2)"
    assert sorted(row[0] for row in book["Exceptions"].iter_rows(min_row=2, values_only=True)) == ["E16", "E35", "E35",
                                                                                                    "E35", "E36"]  # fmt: skip
    if formula_check.find_libreoffice() is None:
        assert checked.status == "skipped"
        pytest.skip("LibreOffice is not installed, so the formulas were not recalculated")
    assert (checked.status, checked.problems) == ("passed", [])


def test_the_command_line_prints_tax_deducted_against_the_bank(tmp_path, capsys):
    folder = make_case(tmp_path / "case", samples.lines_file())
    out = tmp_path / "out"
    assert cli.main(["run", str(folder), "--pack", "tds_bank", "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "Tax deducted at source as Form 26AS gives it, and its interest and dividends against the bank" in printed
    assert "15 by 8 deductors: ₹10,62,650.00 paid or credited, ₹46,265.00 deducted, ₹45,065.00 deposited" in printed
    assert "8 found (₹82,125.00), 1 no bank credit (₹7,560.00), 2 ambiguous (₹2,700.00)" in printed
    assert "E35 high" in printed and "tds-lines-2025-26.csv row 12 (the line in Form 26AS)" in printed
    assert cli.main(["verify", str(folder), str(out)]) == 0


def test_the_workflow_is_listed_with_what_it_reads():
    pack = PACKS["tds_bank"]
    assert pack.purpose == "tax_working_paper" and pack.record_group == "statement_lines"
    assert pack.inputs == pack.required == ("tax.tds_lines", "bank.statement")
    assert "tds_deposited" in pack.reads and [rule.id for rule in pack.rule_catalog] == ["MATCH-TDS-BANK", "TDS-BANK-TOTALS"]
    assert [kind.kind for kind in pack.maps] == ["tax.tds_lines", "bank.statement"]
    assert list(PACKS).index("tds_bank") == list(PACKS).index("ais_trades") + 1
