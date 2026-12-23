"""Dividends in a layout a CA has mapped: the second kind of document a map reads (kernel/maps.py), after
a bank statement. A broker's own report, or a firm's own register, read into the same dividends as
ArthTrace's schedule, with the same checks. Example Broker is made up for the test pack, layout and all
(testpack/fsi_samples.py), as is every file here."""
from __future__ import annotations

import copy
import re
import json
from pathlib import Path

import pytest

from arth_engine import cli
from arth_engine.errors import RowError
from arth_engine.kernel import maps
from arth_engine.kernel.ids import document_id
from arth_engine.local import load_case, local_ports
from arth_engine.packs import FSI_DIVIDENDS
from arth_engine.packs.banking.adapters import bank_map
from arth_engine.packs.foreign_income.adapters import dividend_map
from arth_engine.runner import run

import bank_samples  # testpack is on the path (conftest.py)
import fsi_samples


def a_map(**changes) -> dict:
    found = copy.deepcopy(fsi_samples.BROKER_MAP)
    found.update(changes)
    return {key: value for key, value in found.items() if value is not None}


def write_cases(folder: Path) -> tuple[Path, Path]:
    """The schedule's case and the broker's mapped case beside it."""
    fsi_samples.write(folder / "fsi")
    return folder / "fsi", folder / "fsi-mapped"


def run_case(folder: Path):
    return run(load_case(folder), FSI_DIVIDENDS, local_ports(folder))


def dividends(result) -> list[tuple]:
    """Each dividend's values, without the file or row it came from."""
    return [(item.pay_date, item.payer, item.isin, item.country, item.gross, item.tax_withheld) for item, _ in result.computed.lines]


def read(blob: bytes, raw: dict | None = None, name: str = "report.csv"):
    """The dividends a map reads from a file, as a run reads them."""
    adapter = dividend_map.MappedDividends(maps.parse(raw or a_map(), "test"))
    assert adapter.detect(blob) == adapter.statement_map.layout, adapter.explain(blob)
    rows = adapter.parse(blob, adapter.statement_map.layout, document_id(blob), name)
    return adapter.map(rows, adapter.statement_map.layout, name)


def test_a_brokers_report_read_by_a_cas_map_gives_the_schedules_dividends_and_figures(tmp_path):
    schedule, mapped = write_cases(tmp_path)
    template, report = run_case(schedule), run_case(mapped)
    assert dividends(report) == dividends(template) and len(dividends(report)) == 3
    assert report.computed.totals == template.computed.totals
    by_country = report.computed.totals["dividends"]["by_country"]
    assert (str(by_country["US"]["gross_inr"]), str(by_country["GB"]["gross_inr"])) == ("13261.18", "8420.00")
    assert sorted(finding.code for finding in report.findings) == sorted(finding.code for finding in template.findings)
    layouts = {document.name: document.layout for document in report.documents}
    assert layouts == {"example-broker.csv": "map:example-broker-dividends/v1"}
    (used,) = report.manifest["maps"]
    assert (used["id"], used["version"], used["kind"], used["confirmed_by"]) == (
        "example-broker-dividends", 1, "foreign.dividends", "CA-01",
    )  # fmt: skip
    assert template.manifest["maps"] == []
    first = next(item for item, _ in report.computed.lines)
    assert first.source.row == 7  # the dividend keeps its row in the broker's file


def test_the_report_kept_as_a_workbook_gives_the_same_dividends(tmp_path):
    schedule, mapped = write_cases(tmp_path)
    case = json.loads((mapped / "case.json").read_text())
    (mapped / "case.json").write_text(json.dumps(dict(case, documents=[fsi_samples.BROKER_WORKBOOK_FILE])))
    assert dividends(run_case(mapped)) == dividends(run_case(schedule))


@pytest.mark.parametrize(
    ("folder", "name"), [("fsi", fsi_samples.WORKBOOK_XLS_FILE), ("fsi-mapped", fsi_samples.BROKER_XLS_FILE)]
)
def test_the_schedule_and_the_report_as_xls_workbooks_give_the_same_dividends(tmp_path, folder, name):
    schedule, _ = write_cases(tmp_path)
    case = json.loads((tmp_path / folder / "case.json").read_text())
    (tmp_path / folder / "case.json").write_text(json.dumps(dict(case, documents=[name])))
    assert dividends(run_case(tmp_path / folder)) == dividends(run_case(schedule))


def test_a_dividend_in_the_schedule_and_the_mapped_report_is_counted_once(tmp_path):
    schedule, mapped = write_cases(tmp_path)
    (mapped / fsi_samples.DIVIDENDS_FILE).write_bytes(fsi_samples.DIVIDENDS)
    case = json.loads((mapped / "case.json").read_text())
    (mapped / "case.json").write_text(json.dumps(dict(case, documents=[fsi_samples.BROKER_FILE, fsi_samples.DIVIDENDS_FILE])))
    both = run_case(mapped)
    assert [finding.code for finding in both.findings].count("E4") == 3
    assert both.computed.totals["dividends"]["by_country"] == run_case(schedule).computed.totals["dividends"]["by_country"]


@pytest.mark.parametrize(
    ("old", "new", "row", "column", "said"),
    [
        ("15-Sep-2025", "15/09/2025", 7, "Payment Date", "'15/09/2025' is not a date written DD-MMM-YYYY"),
        ("31-Sep-2025", "31-Sep-2025", 7, "Payment Date", "is not a real date"),
        (",123.45,", ",\"1.123,45\",", 8, "Gross Amount", "is not a number written 123,456.78"),
        (",30.86,", ",,", 8, "Tax Withheld", "is empty"),
        ("GB,GBP,", "GB,INR,", 9, "Currency", "a dividend paid in rupees is not foreign-currency income"),
        (",10.00,", ",50.00,", 7, "Tax Withheld", "is not between 0 and the gross amount"),
        ("US0000000001,US,USD,40.00", "US000000001,US,USD,40.00", 7, "ISIN", "is not an ISIN"),
    ],
)
def test_a_row_that_does_not_fit_is_refused_at_its_row_naming_the_brokers_column(old, new, row, column, said):
    text = fsi_samples.BROKER.decode()
    if old == new:  # a date that cannot be: September has 30 days
        text = text.replace("15-Sep-2025", old, 1)
    else:
        assert old in text
        text = text.replace(old, new, 1)
    with pytest.raises(RowError, match=said) as refused:
        read(text.encode())
    assert (refused.value.row, refused.value.column) == (row, column)


def test_a_map_without_a_currency_column_gives_every_dividend_its_currency():
    lines = tuple((*line[:4], *line[5:]) for line in fsi_samples.BROKER_LINES if line[4] == "USD")
    header = [title for title in fsi_samples.BROKER_HEADER if title != "Currency"]
    text = fsi_samples.broker(lines).decode().replace(",".join(fsi_samples.BROKER_HEADER), ",".join(header))
    columns = {field: title for field, title in fsi_samples.BROKER_MAP["columns"].items() if field != "currency"}
    read_back = read(text.encode(), a_map(header=header, columns=columns, currency="USD"))
    assert [(item.gross.currency, str(item.gross.amount)) for item in read_back] == [("USD", "40.00"), ("USD", "123.45")]


@pytest.mark.parametrize(
    ("changes", "said"),
    [
        ({"columns": {key: value for key, value in fsi_samples.BROKER_MAP["columns"].items() if key != "tax_withheld"}},
         "the map names no column for tax_withheld"),
        ({"columns": dict(fsi_samples.BROKER_MAP["columns"], net="Net Amount")}, "a dividend list has no field net"),
        ({"balance_marks": {"Cr": "plus"}}, "balance_marks and sides are for bank statements"),
        ({"order": "oldest first"}, "order is for a statement whose lines follow one another"),
        ({"currency": "USD"}, "the map gives a currency and a currency column"),
        ({"columns": {key: value for key, value in fsi_samples.BROKER_MAP["columns"].items() if key != "currency"}},
         "the map needs the dividends' currency"),
        ({"columns": {key: value for key, value in fsi_samples.BROKER_MAP["columns"].items() if key != "currency"},
          "currency": "INR"}, "a dividend paid in rupees is not foreign income"),
    ],
)
def test_a_map_that_cannot_read_dividends_says_why(changes, said):
    assert said in dividend_map.check(maps.parse(a_map(**changes), "test"))


def test_the_example_map_reads_dividends_and_a_bank_map_is_not_a_dividend_map():
    assert dividend_map.check(maps.parse(a_map(), "test")) == ""
    assert "a dividend list has no field" in dividend_map.check(maps.parse(bank_samples.EXAMPLE_MAP, "test"))


def test_a_bank_map_still_needs_its_order_and_currency_and_hashes_as_before():
    bank = dict(bank_samples.EXAMPLE_MAP)
    assert maps.parse(bank, "test").sha256.startswith("942308d91d50")  # the hash maps had before order was optional
    without = {key: value for key, value in bank.items() if key != "order"}
    assert "says which line comes first" in bank_map.check(maps.parse(without, "test"))
    without = {key: value for key, value in bank.items() if key != "currency"}
    assert "gives the account's currency" in bank_map.check(maps.parse(without, "test"))
    absent = {key: value for key, value in fsi_samples.BROKER_MAP.items() if key not in ("order", "currency")}
    assert maps.parse(absent, "test").sha256 == maps.parse(dict(absent, order="", currency=""), "test").sha256


def test_what_a_tried_map_read_is_summed_by_currency():
    summary = dividend_map.summary(read(fsi_samples.BROKER))
    assert summary.facts == {"totals": [
        {"currency": "GBP", "gross": "80.00", "tax_withheld": "0.00", "count": 1},
        {"currency": "USD", "gross": "163.45", "tax_withheld": "40.86", "count": 2},
    ]}  # fmt: skip
    assert summary.said == "GBP: gross 80.00, tax withheld 0.00; USD: gross 163.45, tax withheld 40.86"
    assert summary.lines[0] == {
        "page": None, "row": 7, "pay_date": "2025-09-15", "payer": "Example Software Inc", "isin": "US0000000001",
        "country": "US", "currency": "USD", "gross": "40.00", "tax_withheld": "10.00",
    }  # fmt: skip


def test_the_command_line_runs_the_mapped_case_and_tries_the_map(tmp_path, capsys):
    _, mapped = write_cases(tmp_path)
    assert cli.main(["run", str(mapped), "--pack", "fsi_dividends", "--out", str(tmp_path / "out")]) == 0
    printed = capsys.readouterr().out
    assert "example-broker.csv  map:example-broker-dividends/v1" in printed
    assert "map example-broker-dividends v1: Example Broker (made up): dividend report, sha256" in printed
    report, chart = mapped / fsi_samples.BROKER_FILE, mapped / fsi_samples.BROKER_MAP_FILE
    assert cli.main(["map", "check", str(report), str(chart)]) == 0
    printed = capsys.readouterr().out
    assert "example-broker.csv: header at row 6; 3 lines, rows 7 to 9; the table ends at row 11" in printed
    assert "row 7    2025-09-15  40.00 USD, tax 10.00" in printed
    assert "GBP: gross 80.00, tax withheld 0.00; USD: gross 163.45, tax withheld 40.86" in printed


def activity_map(**changes) -> dict:
    found = copy.deepcopy(fsi_samples.ACTIVITY_MAP)
    found.update(changes)
    return {key: value for key, value in found.items() if value is not None}


def activity_with(old: str, new: str) -> bytes:
    text = fsi_samples.ACTIVITY.decode("utf-8")
    assert text.count(old) == 1
    return text.replace(old, new).encode("utf-8")


def test_a_report_with_the_tax_on_rows_of_its_own_pairs_each_tax_with_its_dividend():
    paired = read(fsi_samples.ACTIVITY, activity_map(), "activity.csv")
    beside = read(fsi_samples.BROKER, a_map(), "report.csv")

    def shown(found) -> list[tuple]:
        return [(d.pay_date, d.payer, d.isin, d.country, d.gross, d.tax_withheld) for d in found]

    assert shown(paired) == shown(beside)
    rows = [(d.source.row, d.tax_source.row if d.tax_source else None) for d in paired]
    assert rows == [(7, 8), (10, 11), (12, None)]
    assert all(d.tax_raw_row_id for d in paired[:2]) and paired[2].tax_raw_row_id is None
    assert "tax_raw_row_id" not in paired[2].to_canonical()  # a dividend with its tax beside it keeps its bytes
    assert paired[0].to_canonical()["tax_source"]["row"] == 8
    said = "GBP: gross 80.00, tax withheld 0.00; USD: gross 163.45, tax withheld 40.86"
    assert dividend_map.summary(paired).said == said


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        ("USD,-10.00", "USD,10.00", "row 8, column Amount: '10.00' is not a tax as the map prints one (negative"),
        ("2025-09-15,Withholding Tax", "2025-09-16,Withholding Tax",
         "row 8, column Type: is a tax on 2025-09-16 for US0000000001 in USD, and the report has no dividend that day"),
        ("USD,-30.86", "USD,-30.86\n2025-11-20,Withholding Tax,Example Software Inc,US0000000001,US,USD,-1.00",
         "row 12, column Type: is a second tax row for one dividend, whose tax is at row 11"),
        ("USD,-10.00", "USD,-50.00", "row 8, column Amount: is a tax larger than its dividend"),
        ("Interest,", "Fee,", "row 9, column Type: 'Fee' is not one of the map's types (Dividend, Withholding Tax"),
        ("USD,40.00", "USD,-40.00", "row 7, column Amount: '-40.00' is not a positive amount"),
    ],
)  # fmt: skip
def test_a_tax_row_that_cannot_be_paired_exactly_is_refused_at_its_row(old, new, said):
    with pytest.raises(RowError, match=re.escape(said)):
        read(activity_with(old, new), activity_map(), "activity.csv")


@pytest.mark.parametrize(
    ("changes", "said"),
    [
        ({"types": {"Dividend": "dividend"}}, "types must say which markers mean a dividend and which its tax"),
        ({"types": {"Dividend": "dividend", "Withholding Tax": "tax", "Fee": "fee"}}, "types must say which markers"),
        ({"tax_sign": None}, 'tax_sign says how a tax row prints the tax: "minus"'),
        ({"columns": {k: v for k, v in fsi_samples.ACTIVITY_MAP["columns"].items() if k != "type"}},
         "the map names no column for type"),
    ],
)  # fmt: skip
def test_a_map_of_tax_rows_says_what_it_lacks(changes, said):
    assert said in dividend_map.check(maps.parse(activity_map(**changes), "test"))


def test_maps_with_the_tax_beside_each_dividend_keep_their_hashes():
    beside = maps.parse(fsi_samples.BROKER_MAP, "test")
    assert "types" not in beside.definition and "tax_sign" not in beside.definition
    assert maps.parse(a_map(types={}, tax_sign=""), "test").sha256 == beside.sha256
    mixed = "a report with the tax on rows of its own has an amount and a type column, not gross and tax_withheld"
    assert dividend_map.check(maps.parse(a_map(tax_sign="minus"), "test")) == mixed


def test_a_run_on_the_activity_report_gives_the_schedules_figures(tmp_path):
    schedule, mapped = write_cases(tmp_path)
    case = json.loads((mapped / "case.json").read_text(encoding="utf-8"))
    case["documents"], case["maps"] = [fsi_samples.ACTIVITY_FILE], [fsi_samples.ACTIVITY_MAP_FILE]
    (mapped / "case.json").write_text(json.dumps(case), encoding="utf-8")
    template, report = run_case(schedule), run_case(mapped)
    assert dividends(report) == dividends(template)
    assert report.computed.totals == template.computed.totals
    credit = report.computed.totals["foreign_tax"]
    assert str(credit["credit_inr"]) == "3315.09"
