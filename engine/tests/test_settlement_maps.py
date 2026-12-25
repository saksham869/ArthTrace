"""A payment gateway's own settlement report, read by a CA's map (kernel/maps.py) into the same lines as
ArthTrace's settlement report template, with the same checks: Example Gateway's export, with its own words for
each line's type, one net column below zero for what a line took, dates DD-MM-YYYY and amounts grouped the
Indian way. Example Gateway and Sample Store are made up for the test pack, layouts and all
(testpack/settlement_samples.py), as is every file here."""
from __future__ import annotations

import copy
import csv
import io
import json
from decimal import Decimal
from pathlib import Path

import pytest

from arth_engine import cli
from arth_engine.errors import CaseFileError, RowError
from arth_engine.kernel import maps
from arth_engine.kernel.ids import document_id
from arth_engine.local import load_case, local_ports
from arth_engine.packs import SETTLEMENT_BANK
from arth_engine.packs.payments.adapters import settlement_map
from arth_engine.packs.payments.model import SettlementLine
from arth_engine.runner import run

import settlement_samples as samples  # testpack is on the path (conftest.py)


def a_map(**changes) -> dict:
    found = copy.deepcopy(samples.GATEWAY_MAP)
    found.update(changes)
    return {key: value for key, value in found.items() if value is not None}


def read(raw: dict, blob: bytes, name: str = "gateway.csv") -> list[SettlementLine]:
    """The lines a map reads from a file, as a run reads them."""
    adapter = settlement_map.MappedSettlementReport(maps.parse(raw, "test"))
    assert adapter.detect(blob) == adapter.statement_map.layout, adapter.explain(blob)
    rows = adapter.parse(blob, adapter.statement_map.layout, document_id(blob), name)
    return adapter.map(rows, adapter.statement_map.layout, name)


def run_case(folder: Path):
    return run(load_case(folder), SETTLEMENT_BANK, local_ports(folder))


def fields(line: SettlementLine) -> tuple:
    """A line without the file and row it came from."""
    return (line.sequence, line.type, line.entity_id, line.order_id, line.created_on, line.amount, line.fee, line.tax,
            line.debit, line.credit, line.settlement_id, line.settlement_utr, line.settled_on)  # fmt: skip


def outcome(result) -> dict:
    """What a run found, without the files or rows it came from: each line, each settlement's pairing, the totals."""
    matched = result.matched
    return {
        "lines": [fields(record) for record in result.records if isinstance(record, SettlementLine)],
        "settlements": [(s.settlement_id, s.utr, s.settled_on, s.net, matched.status(s.id), matched.paired_by(s.id))
                        for s in matched.settlements],
        "totals": result.computed.totals,
        "codes": sorted(finding.code for finding in result.findings),
    }  # fmt: skip


def table(blob: bytes) -> list[list[str]]:
    return list(csv.reader(io.StringIO(blob.decode("utf-8"))))


def written(rows: list[list[str]]) -> bytes:
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(rows)
    return out.getvalue().encode("utf-8")


def test_a_gateways_own_export_read_by_a_map_gives_the_templates_lines_pairings_and_figures(tmp_path):
    template = run_case(samples.write(tmp_path / "settlements"))
    mapped = run_case(samples.write_mapped(tmp_path / "settlements-mapped"))
    assert outcome(mapped) == outcome(template) and outcome(mapped)["codes"] == []
    assert [(used.id, used.version) for used in mapped.maps] == [("example-gateway-settlements", 1)]
    layouts = {document.layout for document in mapped.documents}
    assert "map:example-gateway-settlements/v1" in layouts and len(layouts) == 2


def test_the_problem_month_in_the_gateways_own_layout_raises_the_same_exceptions(tmp_path):
    problems = run_case(samples.write(tmp_path / "problems", samples.PROBLEMS, samples.PROBLEM_BANK, samples.PROBLEM_CASE))
    folder = samples.write_mapped(tmp_path / "mapped")
    (folder / samples.GATEWAY_FILE).write_bytes(samples.gateway_export(samples.PROBLEM_LINES, samples.PROBLEM_CHANGES))
    (folder / "bank.csv").write_bytes(samples.PROBLEM_BANK)
    mapped = run_case(folder)
    assert outcome(mapped) == outcome(problems)
    assert outcome(mapped)["codes"] == ["E15", "E16", "E20", "E21", "E22", "E23"]


def test_a_net_below_zero_is_what_a_line_took_and_one_above_what_it_gave():
    lines = {line.entity_id: line for line in read(samples.GATEWAY_MAP, samples.GATEWAY_EXPORT)}
    refund, payment = lines["rfnd_EX0001"], lines["pay_EX0001"]
    assert (refund.type, refund.debit.amount, refund.credit.amount) == ("refund", Decimal("799.00"), Decimal("0.00"))
    assert (payment.type, payment.debit.amount, payment.credit.amount) == ("payment", Decimal("0.00"), Decimal("1463.62"))
    assert lines["cbk_EX0001"].type == "chargeback" and lines["adj_EX0001"].credit.amount == Decimal("150.00")
    assert (lines["pay_EX0014"].settlement_id, lines["pay_EX0014"].settled_on) == ("", "")
    assert (payment.created_on, payment.settled_on, payment.source.row) == ("2026-03-02", "2026-03-04", 5)


def test_debit_and_credit_columns_read_as_the_net_column_does():
    rows = table(samples.GATEWAY_EXPORT)
    at = rows[3].index("Net Amount")
    for row in rows:
        if row[:1] == ["Txn Id"]:
            row[at:at + 1] = ["Debit", "Credit"]
        elif row and row[0].startswith(("pay_", "rfnd_", "cbk_", "adj_")):
            net = Decimal(row[at].replace(",", ""))
            row[at:at + 1] = [f"{-net:.2f}" if net < 0 else "0.00", f"{net:.2f}" if net >= 0 else "0.00"]
        elif row:
            row[at:at + 1] = ["", ""]
    columns = {key: value for key, value in samples.GATEWAY_MAP["columns"].items() if key != "net"}
    raw = a_map(header=rows[3], columns={**columns, "debit": "Debit", "credit": "Credit"})
    by_net = [fields(line) for line in read(samples.GATEWAY_MAP, samples.GATEWAY_EXPORT)]
    assert [fields(line) for line in read(raw, written(rows))] == by_net


def test_a_report_with_no_type_column_lists_only_payments():
    rows = [row for row in table(samples.GATEWAY_EXPORT) if not row or row[1:2] not in (["Refund"], ["Dispute"], ["Adjustment"])]
    for row in rows:
        if len(row) > 1:
            del row[1]
    header = rows[3]
    columns = {key: value for key, value in samples.GATEWAY_MAP["columns"].items() if key != "type"}
    lines = read(a_map(header=header, columns=columns, types=None), written(rows))
    assert len(lines) == 14 and {line.type for line in lines} == {"payment"}
    assert "types are for a type column" in settlement_map.check(maps.parse(a_map(header=header, columns=columns), "test"))


def test_what_a_tried_map_says_about_the_report():
    said = settlement_map.summary(read(samples.GATEWAY_MAP, samples.GATEWAY_EXPORT))
    assert said.said == ("17 lines in INR: 14 payments for 32644.00, 1 refund for 799.00, 1 chargeback for 2999.00, "
                         "1 adjustment for 150.00; 4 settlements paying 24320.96 net, and 1 line not settled yet")  # fmt: skip
    assert said.facts["settlements"] == 4 and said.facts["with_utr"] == 4 and said.facts["settled_net"] == "24320.96"
    assert said.facts["not_settled"] == {"count": 1, "amount": "3999.00"}
    assert said.facts["refund"] == {"count": 1, "amount": "799.00"} and said.facts["payment"]["count"] == 14
    assert said.lines[7] == {
        "page": None, "row": 12, "type": "refund", "entity_id": "rfnd_EX0001", "order_id": "ord_1003",
        "created_on": "2026-03-10", "amount": "799.00", "fee": "0.00", "tax": "0.00", "net": "-799.00", "currency": "INR",
        "settlement_id": "setl_EX0002", "settlement_utr": "EXGWN26031100002", "settled_on": "2026-03-11",
    }  # fmt: skip
    no_utr = samples.GATEWAY_EXPORT.replace(b",EXGWN26031800003,", b",,")
    said = settlement_map.summary(read(samples.GATEWAY_MAP, no_utr)).said
    assert said.endswith("; 1 of the settlements gives no UTR, so it pairs with the bank by amount and date")


def _columns(**changes) -> dict:
    columns = dict(samples.GATEWAY_MAP["columns"])
    for field, title in changes.items():
        if title is None:
            columns.pop(field)
        else:
            columns[field] = title
    return columns


@pytest.mark.parametrize(
    "changes, said",
    [
        ({"columns": _columns(fee=None)}, "the map names no column for fee"),
        ({"columns": _columns(order_id=None, invoice="Order Ref")}, "a settlement report has no field invoice"),
        ({"columns": _columns(tax=None, debit="GST on Fee")}, "names a net column and a debit column"),
        ({"columns": _columns(net=None, debit="Net Amount")}, "a debit and a credit column, or one net column"),
        ({"types": None}, "types must say what each marker in the type column means"),
        ({"types": {"Sale": "refund", "Refund": "refund"}}, "with at least one meaning payment"),
        ({"types": {"Sale": "payment", "Refund": "reversal"}}, "payment, refund, chargeback or adjustment"),
        ({"order": "oldest first"}, "a settlement report map has none"),
        ({"sides": {"DR": "debit", "CR": "credit"}}, "a settlement report map has neither"),
        ({"tax_sign": "minus"}, "tax_sign is for a dividend report"),
        ({"columns": _columns(order_id=None, currency="Order Ref")}, "gives a currency and a currency column"),
        ({"currency": None}, "the map needs the lines' currency"),
        ({"form": "pdf", "wraps": ["Order Ref"]}, "none of a settlement report's fields wraps"),
    ],
)
def test_a_map_that_gives_what_a_settlement_report_does_not_read_is_refused_with_why(changes, said):
    assert said in settlement_map.check(maps.parse(a_map(**changes), "test"))


def test_a_line_that_does_not_read_is_refused_at_its_row_in_the_files_own_column():
    unknown = samples.GATEWAY_EXPORT.replace(b"pay_EX0005,Sale,", b"pay_EX0005,Payout,")
    with pytest.raises(RowError) as refused:
        read(samples.GATEWAY_MAP, unknown)
    message = str(refused.value)
    assert "row 9" in message and "Txn Type" in message and "'Payout' is not one of the map's types" in message
    below = samples.GATEWAY_EXPORT.replace(b",29.98,5.40,", b",-29.98,5.40,")
    with pytest.raises(RowError, match="row 5.*Gateway Fee.*below zero"):
        read(samples.GATEWAY_MAP, below)
    taken = samples.GATEWAY_EXPORT.replace(b'"1,463.62"', b'"-1,463.62"')
    with pytest.raises(RowError, match="row 5.*Net Amount.*a payment gives its settlement money, so its debit is zero"):
        read(samples.GATEWAY_MAP, taken)
    repeated = samples.GATEWAY_EXPORT.replace(b"pay_EX0002,", b"pay_EX0001,", 1)
    with pytest.raises(RowError, match="row 6.*Txn Id.*repeats row 5: the same payment twice in one report"):
        read(samples.GATEWAY_MAP, repeated)
    us_style = samples.GATEWAY_EXPORT.replace(b",02-03-2026,", b",03/02/2026,", 1)
    with pytest.raises(RowError, match="row 5.*Txn Date.*is not a date written DD-MM-YYYY"):
        read(samples.GATEWAY_MAP, us_style)


def test_a_settlement_map_does_not_read_a_bank_statement_or_the_template():
    gateway = settlement_map.MappedSettlementReport(maps.parse(samples.GATEWAY_MAP, "test"))
    assert gateway.detect(samples.BANK) is None and gateway.detect(samples.REPORT) is None
    assert "is not in the file's first 30 rows" in gateway.explain(samples.REPORT)


def test_arth_map_check_prints_what_a_settlement_map_reads(tmp_path, capsys):
    (tmp_path / "gateway.csv").write_bytes(samples.GATEWAY_EXPORT)
    (tmp_path / "gateway.map.json").write_text(json.dumps(samples.GATEWAY_MAP), encoding="utf-8")
    assert cli.main(["map", "check", str(tmp_path / "gateway.csv"), str(tmp_path / "gateway.map.json")]) == 0
    printed = capsys.readouterr().out
    assert "header at row 4; 17 lines, rows 5 to 21; the table ends at row 22" in printed
    assert "row 5    2026-03-02  payment    1499.00 INR      net 1463.62    pay_EX0001  setl_EX0001 on 2026-03-04" in printed
    assert "row 21   2026-03-30  payment    3999.00 INR      net 3904.62    pay_EX0014  (not settled)" in printed
    assert "4 settlements paying 24320.96 net, and 1 line not settled yet" in printed


def test_both_kinds_are_listed_and_a_map_of_the_wrong_kind_is_refused_before_a_run(tmp_path):
    assert [spec.kind for spec in SETTLEMENT_BANK.maps] == ["gateway.settlement_report", "bank.statement"]
    folder = samples.write_mapped(tmp_path / "case")
    other = dict(samples.GATEWAY_MAP, kind="bank.statement")
    (folder / samples.GATEWAY_MAP_FILE).write_text(json.dumps(other), encoding="utf-8")
    with pytest.raises(CaseFileError, match="a bank statement map says which line comes first"):
        run_case(folder)
