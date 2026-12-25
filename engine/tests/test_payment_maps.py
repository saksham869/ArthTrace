"""Payment files in a firm's own layouts, read by a CA's maps (kernel/maps.py): an ERP's export of its approved
payment runs (company.approved_payments) and a bank's bulk payment status report (bank.payment_report), read
into the same records as ArthTrace's two payment templates, with the same checks. Example ERP and Example Bank
are made up for the test pack, layouts and all (testpack/payment_samples.py), as is every file here."""
from __future__ import annotations

import copy
import io
import csv
import json
from pathlib import Path

import pytest

from arth_engine import cli
from arth_engine.errors import CaseFileError, RowError
from arth_engine.kernel import maps
from arth_engine.kernel.ids import document_id
from arth_engine.local import load_case, local_ports
from arth_engine.packs import PAYMENT_EXECUTION
from arth_engine.packs.assurance.adapters import approved_map, report_map
from arth_engine.runner import run

import payment_samples as samples  # testpack is on the path (conftest.py)


def a_map(base: dict, **changes) -> dict:
    found = copy.deepcopy(base)
    found.update(changes)
    return {key: value for key, value in found.items() if value is not None}


def read(adapter_type, raw: dict, blob: bytes, name: str = "file.csv"):
    """The records a map reads from a file, as a run reads them."""
    adapter = adapter_type(maps.parse(raw, "test"))
    assert adapter.detect(blob) == adapter.statement_map.layout, adapter.explain(blob)
    rows = adapter.parse(blob, adapter.statement_map.layout, document_id(blob), name)
    return adapter.map(rows, adapter.statement_map.layout, name)


def run_case(folder: Path):
    return run(load_case(folder), PAYMENT_EXECUTION, local_ports(folder))


def outcome(result) -> dict:
    """What a run found, without the files or rows it came from: each payment and line by status, and the totals."""
    matched = result.matched
    return {
        "payments": [(p.payment_id, p.amount, p.account, p.bank_code, p.pay_from, p.pay_until, matched.status(p.id),
                      matched.paired_by(p.id)) for p in matched.payments],
        "lines": [(line.payment_id, line.amount, line.account, line.executed_on, line.status, matched.status(line.id))
                  for line in matched.lines],
        "totals": result.computed.totals,
        "codes": sorted(finding.code for finding in result.findings),
    }  # fmt: skip


def test_an_erp_export_and_a_bank_download_read_by_maps_give_the_templates_records_and_figures(tmp_path):
    template = run_case(samples.write(tmp_path / "payments"))
    mapped = run_case(samples.write_mapped(tmp_path / "payments-mapped"))
    assert outcome(mapped) == outcome(template) and outcome(mapped)["codes"] == []
    assert [(used.id, used.version) for used in mapped.maps] == [
        ("example-bank-payment-status", 1), ("example-erp-payment-runs", 1),
    ]  # fmt: skip
    assert {document.layout for document in mapped.documents} == {"map:example-bank-payment-status/v1",
                                                                  "map:example-erp-payment-runs/v1"}  # fmt: skip


def test_the_problem_month_in_the_firms_own_layouts_raises_the_same_exceptions(tmp_path):
    problems = run_case(samples.write(tmp_path / "problems", samples.PROBLEMS, samples.PROBLEM_REPORT, samples.PROBLEM_CASE))
    folder = samples.write_mapped(tmp_path / "mapped")
    (folder / samples.ERP_FILE).write_bytes(samples.erp_export(samples.rows(samples.PROBLEM_APPROVED, samples.PROBLEM_CHANGES)))
    (folder / samples.BANK_FILE).write_bytes(samples.bank_download(samples.PROBLEM_LINES))
    mapped = run_case(folder)
    assert outcome(mapped) == outcome(problems)
    assert outcome(mapped)["codes"] == ["E16", "E24", "E25", "E26", "E27", "E28", "E29", "E30", "E31", "E32"]
    finding = next(item for item in mapped.findings if item.code == "E27")
    assert [item["row"] for item in finding.detail["lines"]] == [7, 7]  # each file's own row, under its preamble


def test_a_tried_map_says_what_it_read_and_what_it_cannot_check():
    payments = read(approved_map.MappedApprovedPayments, samples.ERP_MAP, samples.ERP_EXPORT)
    said = approved_map.summary(payments)
    assert said.said == ("8 approved payments for 200950.00 INR, to be paid from 2026-03-03 to 2026-04-03; each names "
                         "who prepared it and the account it is paid from")  # fmt: skip
    assert said.lines[0]["account"] == "501000000101" and said.lines[0]["row"] == 5
    lines = read(report_map.MappedPaymentReport, samples.BANK_MAP, samples.BANK_DOWNLOAD)
    told = report_map.summary(lines)
    assert told.said == "8 lines in INR: 7 paid for 149750.00, 1 rejected for 35400.00; 7 give a payment id"
    assert told.facts["paid"] == {"count": 7, "amount": "149750.00"} and told.facts["returned"]["count"] == 0


def _without(blob: bytes, titles: tuple[str, ...]) -> tuple[bytes, list[str]]:
    """A file with some columns taken out, and its header without them."""
    rows = list(csv.reader(io.StringIO(blob.decode())))
    header = rows[3]
    keep = [index for index, title in enumerate(header) if title not in titles]
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    for number, row in enumerate(rows):
        writer.writerow([row[index] for index in keep if index < len(row)] if number >= 3 else row)
    return out.getvalue().encode(), [header[index] for index in keep]


def test_a_list_that_names_no_preparer_or_source_account_is_read_and_those_checks_are_not_made(tmp_path):
    blob, header = _without(samples.erp_export(samples.rows(samples.PROBLEM_APPROVED, samples.PROBLEM_CHANGES)),
                            ("Prepared By", "Pay From A/c", "Pay By"))  # fmt: skip
    columns = {field: title for field, title in samples.ERP_MAP["columns"].items() if title in header}
    raw = a_map(samples.ERP_MAP, header=header, columns=columns)
    payments = read(approved_map.MappedApprovedPayments, raw, blob)
    assert {(p.prepared_by, p.source_account) for p in payments} == {("", "")}
    assert all(p.pay_until == p.pay_from for p in payments)  # one date each: a window of one day
    said = approved_map.summary(payments).said
    assert said.endswith("; the file does not name who prepared each payment or the account each is paid from, so a run "
                         "cannot check for a payment approved by its preparer (E24) or a payment from another account (E32)")
    folder = samples.write_mapped(tmp_path / "case")
    (folder / samples.ERP_FILE).write_bytes(blob)
    (folder / samples.ERP_MAP_FILE).write_text(json.dumps(raw), encoding="utf-8")
    (folder / samples.BANK_FILE).write_bytes(samples.bank_download(samples.PROBLEM_LINES))
    codes = sorted(finding.code for finding in run_case(folder).findings)
    assert "E24" not in codes and "E32" not in codes and {"E25", "E26", "E27", "E28", "E31"} <= set(codes)


def test_a_report_with_no_status_column_lists_payments_made_and_reads_each_as_paid():
    paid_only = tuple(line for line in samples.LINES if line[8] == "paid")
    blob, header = _without(samples.bank_download(paid_only), ("Status", "Remarks"))
    columns = {field: title for field, title in samples.BANK_MAP["columns"].items() if title in header}
    lines = read(report_map.MappedPaymentReport, a_map(samples.BANK_MAP, header=header, columns=columns, types=None), blob)
    assert len(lines) == 7 and {line.status for line in lines} == {"paid"}


@pytest.mark.parametrize(
    "base, changes, said",
    [
        (samples.ERP_MAP, {"columns": {"payment_id": "Voucher No"}}, "the map names no column for beneficiary"),
        (samples.ERP_MAP, {"columns": {**{key: value for key, value in samples.ERP_MAP["columns"].items() if key != "batch_id"},
                                       "invoice": "Batch"}}, "an approved payment list has no field invoice"),
        (samples.ERP_MAP, {"order": "oldest first"}, "an approved payment list has none"),
        (samples.ERP_MAP, {"sides": {"DR": "debit", "CR": "credit"}}, "an approved payment map has neither"),
        (samples.ERP_MAP, {"types": {"Approved": "paid"}}, "an approved payment map has neither"),
        (samples.ERP_MAP, {"currency": None}, "the map needs the payments' currency"),
        (samples.BANK_MAP, {"types": None}, "types must say what each marker in the status column means"),
        (samples.BANK_MAP, {"types": {"SUCCESS": "rejected", "FAILED": "rejected"}}, "with at least one meaning paid"),
        (samples.BANK_MAP, {"types": {"SUCCESS": "paid", "PENDING": "pending"}}, "paid, rejected or returned"),
        (samples.BANK_MAP, {"balance_marks": {"Cr": "plus"}}, "a payment report map has neither"),
        (samples.BANK_MAP, {"form": "pdf", "wraps": ["UTR No"]}, "only the beneficiary and the reason may wrap"),
    ],
)
def test_a_map_that_gives_what_its_kind_does_not_read_is_refused_with_why(base, changes, said):
    spec = {kind.kind: kind for kind in PAYMENT_EXECUTION.maps}[base["kind"]]
    refused = spec.check(maps.parse(a_map(base, **changes), "test"))
    assert said in refused


def test_a_status_the_map_does_not_name_is_refused_at_its_row_in_the_files_own_column():
    blob = samples.BANK_DOWNLOAD.replace(b"8260.00,17-Mar-2026,SUCCESS", b"8260.00,17-Mar-2026,IN PROCESS")
    with pytest.raises(RowError) as refused:
        read(report_map.MappedPaymentReport, samples.BANK_MAP, blob)
    message = str(refused.value)
    assert "row 8" in message and "Status" in message and "'IN PROCESS' is not one of the map's types" in message


def test_a_masked_account_or_a_date_in_another_format_is_refused_in_the_files_own_column():
    masked = samples.BANK_DOWNLOAD.replace(b",501000000101,", b",XXXXXXXX0101,", 1)
    with pytest.raises(RowError, match="Beneficiary A/c.*hides some of its characters"):
        read(report_map.MappedPaymentReport, samples.BANK_MAP, masked)
    us_style = samples.ERP_EXPORT.replace(b"03/03/2026,06/03/2026", b"2026-03-03,06/03/2026", 1)
    payments = read(approved_map.MappedApprovedPayments, samples.ERP_MAP, us_style)  # a date cell's ISO reads too
    assert payments[0].pay_from == "2026-03-03"
    wrong = samples.ERP_EXPORT.replace(b"03/03/2026,06/03/2026", b"3 Mar 2026,06/03/2026", 1)
    with pytest.raises(RowError, match="Value Date.*is not a date written DD/MM/YYYY"):
        read(approved_map.MappedApprovedPayments, samples.ERP_MAP, wrong)
    repeated = samples.ERP_EXPORT.replace(b"P-2603-002,", b"p-2603-001,", 1)
    with pytest.raises(RowError, match="Voucher No.*repeats row 5: the same payment id twice in one list"):
        read(approved_map.MappedApprovedPayments, samples.ERP_MAP, repeated)


def test_a_map_of_one_kind_does_not_read_the_other_kinds_file():
    erp = approved_map.MappedApprovedPayments(maps.parse(samples.ERP_MAP, "test"))
    bank = report_map.MappedPaymentReport(maps.parse(samples.BANK_MAP, "test"))
    assert erp.detect(samples.BANK_DOWNLOAD) is None and bank.detect(samples.ERP_EXPORT) is None
    assert "is not in the file's first 30 rows" in erp.explain(samples.PAYMENTS)


def test_arth_map_check_prints_what_a_payment_map_reads(tmp_path, capsys):
    (tmp_path / "erp.csv").write_bytes(samples.ERP_EXPORT)
    (tmp_path / "erp.map.json").write_text(json.dumps(samples.ERP_MAP), encoding="utf-8")
    assert cli.main(["map", "check", str(tmp_path / "erp.csv"), str(tmp_path / "erp.map.json")]) == 0
    printed = capsys.readouterr().out
    assert "header at row 4; 8 lines, rows 5 to 12; the table ends at row 13" in printed
    assert "row 5    P-2603-001     48500.00 INR       to 501000000101 at EXBK0000101  2026-03-03 to 2026-03-06" in printed
    assert "8 approved payments for 200950.00 INR" in printed


def test_both_kinds_are_listed_and_a_map_of_the_wrong_kind_is_refused_before_a_run(tmp_path):
    assert [(spec.kind, spec.fields.split(";")[0]) for spec in PAYMENT_EXECUTION.maps] == [
        ("company.approved_payments", approved_map.FIELDS.split(";")[0]),
        ("bank.payment_report", report_map.FIELDS.split(";")[0]),
    ]  # fmt: skip
    folder = samples.write_mapped(tmp_path / "case")
    other = dict(samples.ERP_MAP, kind="bank.payment_report")
    (folder / samples.ERP_MAP_FILE).write_text(json.dumps(other), encoding="utf-8")
    with pytest.raises(CaseFileError, match="a payment report has no field approved_by"):
        run_case(folder)
