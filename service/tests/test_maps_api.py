"""A firm's maps of statement layouts no adapter reads: a CA records one, the firm's uploads and runs read
files in that layout from then on, and every version is kept. The bank is Example Bank, made up for the
test pack (testpack/bank_samples.py), as is every file here."""
import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "testpack"))

import bank_samples  # noqa: E402
import fsi_samples
import ledger_samples  # noqa: E402
import pdf_samples  # noqa: E402

from arth_service.main import create_app  # noqa: E402

FIRM = "FIRM-DEMO"
DRAFT = {key: value for key, value in bank_samples.EXAMPLE_MAP.items() if not key.startswith("confirmed")}


@pytest.fixture
def client(tmp_path) -> TestClient:
    return TestClient(create_app(tmp_path / "data"))


def new_case(client, case_ref: str = "SYN-MAP-001", firm: str = FIRM) -> str:
    body = {"firm_ref": firm, "case_ref": case_ref, "tax_year": "2025-26", "origin": "synthetic", "workflow": "ledger_bank"}
    case_id = client.post("/cases", json=body).json()["id"]
    assert client.post(f"/cases/{case_id}/consent", json=bank_samples.CONSENT).status_code == 200
    return case_id


def upload(client, case_id: str, name: str, blob: bytes):
    return client.post(f"/cases/{case_id}/documents", files=[("files", (name, blob, "application/octet-stream"))])


def record(client, firm: str = FIRM, **changes):
    return client.post(f"/firms/{firm}/maps", json={"map": dict(DRAFT, **changes), "confirmed_by": "CA-01"})


def test_a_cas_map_lets_the_firm_upload_and_run_a_banks_own_download(client):
    case_id = new_case(client)
    assert upload(client, case_id, "example-bank.csv", bank_samples.EXAMPLE).status_code == 422  # no map yet
    recorded = record(client)
    assert recorded.status_code == 200, recorded.text
    stored = recorded.json()["map"]
    assert (stored["id"], stored["version"], stored["kind"], stored["map"]["confirmed_by"]) == (
        "example-bank-savings", 1, "bank.statement", "CA-01",
    )  # fmt: skip
    assert len(stored["sha256"]) == 64 and stored["map"]["confirmed_on"]  # the service's day
    assert upload(client, case_id, "ledger.pdf", ledger_samples.LEDGER).status_code == 200
    assert upload(client, case_id, "example-bank.csv", bank_samples.EXAMPLE).status_code == 200
    run = client.post(f"/cases/{case_id}/runs").json()
    assert run["counts"]["bank_lines"] == 24 and run["counts"]["pairings"] == 5 and run["counts"]["findings"] == 0
    (used,) = run["maps"]
    assert (used["id"], used["version"], used["sha256"], used["confirmed_by"]) == (
        "example-bank-savings", 1, stored["sha256"], "CA-01",
    )  # fmt: skip
    figure = next(item["id"] for item in run["figures"] if item["field"] == "recon.withdrawal.matched")
    first = client.get(f"/values/{figure}/evidence")
    (bank,) = client.get(f"/values/{first.json()['next'][0]}/evidence").json()["bank"]
    assert (bank["place"]["file"], bank["place"]["page"], bank["place"]["row"]) == ("example-bank.csv", None, 13)
    assert bank["place"]["cells"]["Credit"] == "5,000.00" and bank["posted"] == "2025-05-03"  # as the bank prints it


def test_before_its_map_the_download_is_refused_at_upload_with_each_readers_reason(client):
    refused = upload(client, new_case(client), "example-bank.csv", bank_samples.EXAMPLE)
    assert refused.status_code == 422
    assert "missing columns: date, value_date, narration" in refused.json()["detail"]


def test_each_map_version_is_kept_and_the_next_must_be_one_more(client):
    assert record(client).status_code == 200
    again = record(client)
    assert again.status_code == 409 and "the next is version 2, not 1" in again.json()["detail"]
    assert record(client, version=3).status_code == 409
    assert record(client, version=2, title="Example Bank (made up): savings account, 2026 download").status_code == 200
    listed = client.get(f"/firms/{FIRM}/maps").json()
    assert [(item["id"], item["version"]) for item in listed["maps"]] == [("example-bank-savings", 2)]
    assert [item["version"] for item in listed["history"]] == [1, 2]
    kinds = {kind["kind"]: kind["workflows"] for kind in listed["kinds"]}
    assert kinds == {"bank.statement": ["ledger_bank", "tds_bank", "settlement_bank"],
                     "foreign.dividends": ["fsi_dividends"],
                     "gateway.settlement_report": ["settlement_bank"], "ais.sale_of_securities": ["ais_trades"],
                     "tax.tds_lines": ["tds_bank"], "company.approved_payments": ["payment_execution"],
                     "bank.payment_report": ["payment_execution"]}


@pytest.mark.parametrize(
    ("changes", "by", "said"),
    [
        ({}, "Asha Verma", "never a name"),
        ({"colums": {}}, "CA-01", "colums is not part of a map"),
        ({"kind": "broker.contract_notes"}, "CA-01", "no workflow reads a map of kind broker.contract_notes"),
        ({"columns": {"date": "Txn Date", "narration": "Description", "debit": "Debit", "credit": "Credit"}}, "CA-01",
         "the map names no column for balance"),  # fmt: skip
    ],
)
def test_a_map_the_engine_could_not_read_is_refused_and_nothing_is_recorded(client, changes, by, said):
    refused = client.post(f"/firms/{FIRM}/maps", json={"map": dict(DRAFT, **changes), "confirmed_by": by})
    assert refused.status_code == 422 and said in refused.json()["detail"], refused.json()
    assert client.get(f"/firms/{FIRM}/maps").json()["history"] == []


def test_a_withdrawn_map_reads_nothing_and_runs_made_before_keep_it(client):
    record(client)
    case_id = new_case(client)
    upload(client, case_id, "ledger.pdf", ledger_samples.LEDGER)
    upload(client, case_id, "example-bank.csv", bank_samples.EXAMPLE)
    run = client.post(f"/cases/{case_id}/runs").json()
    withdrawn = client.delete(f"/firms/{FIRM}/maps/example-bank-savings")
    assert withdrawn.status_code == 200 and withdrawn.json()["maps"] == []
    assert withdrawn.json()["history"][0]["withdrawn_at"]
    assert client.delete(f"/firms/{FIRM}/maps/example-bank-savings").status_code == 404
    assert upload(client, new_case(client, "SYN-MAP-002"), "example-bank.csv", bank_samples.EXAMPLE).status_code == 422
    assert client.post(f"/cases/{case_id}/runs").status_code == 422  # the case's download has no map to read it now
    assert client.get(f"/runs/{run['id']}").json()["maps"][0]["id"] == "example-bank-savings"


def test_one_firms_map_is_not_another_firms(client):
    record(client, firm="FIRM-OTHER")
    assert upload(client, new_case(client), "example-bank.csv", bank_samples.EXAMPLE).status_code == 422


def test_a_map_is_tried_on_a_file_before_a_ca_confirms_it_and_nothing_is_kept(client):
    def check(blob: bytes, draft: dict = DRAFT):
        files = [("file", ("example-bank.csv", blob, "text/csv"))]
        return client.post(f"/firms/{FIRM}/maps/check", files=files, data={"map": json.dumps(draft)})

    tried = check(bank_samples.EXAMPLE).json()
    shape = (tried["fits"], tried["header_row"], tried["end_row"], tried["count"], tried["balances_follow"])
    assert shape == (True, 7, 33, 24, True)
    assert tried["lines"][1] == {
        "page": None, "row": 9, "posted": "2025-04-03", "narration": "Card purchase, Sample Grocers (made up)",
        "reference": "", "debit": "2350.40", "credit": "0.00", "balance": "202649.60", "currency": "INR",
    }  # fmt: skip
    other = check(bank_samples.BANK).json()
    assert other["fits"] is False and "its header row (Txn Date, Value Date" in other["said"]
    broken = check(bank_samples.EXAMPLE.decode().replace('"2,350.40"', '"2,3,50.40"', 1).encode()).json()
    assert "row 9, column Debit: '2,3,50.40' is not a number written 1,23,456.78" in broken["refused"]
    wrong = check(bank_samples.EXAMPLE, dict(DRAFT, dates="D/M/Y"))
    assert wrong.status_code == 422 and "a map's dates are one of" in wrong.json()["detail"]
    assert client.get(f"/firms/{FIRM}/maps").json()["history"] == []  # trying a map records nothing


def preview(client, name: str, blob: bytes, firm: str = FIRM):
    return client.post(f"/firms/{firm}/maps/preview", files=[("file", (name, blob, "application/octet-stream"))])


@pytest.mark.parametrize("name", ["example-bank.csv", "example-bank.xlsx"])
def test_a_files_rows_are_shown_as_a_map_reads_them_to_write_a_map_from(client, name):
    blob = bank_samples.EXAMPLE if name.endswith(".csv") else bank_samples.EXAMPLE_WORKBOOK
    shown = preview(client, name, blob)
    assert shown.status_code == 200, shown.text
    body = shown.json()
    assert (body["form"], body["sheet"]) == (("csv", "") if name.endswith(".csv") else ("xlsx", "Statement"))
    assert (body["omitted"], body["gap_after"], body["max_preamble"]) == (0, None, 30)
    assert body["total_rows"] == len(body["rows"])
    numbers = [row["row"] for row in body["rows"]]
    assert numbers[:6] == [1, 2, 3, 4, 5, 7]  # row 6 has no text, so it is not listed, and every row keeps its number
    (header,) = [row for row in body["rows"] if row["cells"] == bank_samples.EXAMPLE_HEADER]
    assert header["row"] == 7 and "cut" not in header
    assert client.get(f"/firms/{FIRM}/maps").json()["history"] == []  # nothing is kept


def test_a_long_file_shows_its_first_rows_and_its_last(client):
    lines = "".join(f"2025-04-{1 + number % 28:02d},Line {number},{number}.00\n" for number in range(1, 150))
    body = preview(client, "long.csv", ("Date,Narration,Amount,,,\n" + lines).encode()).json()
    assert (body["total_rows"], body["omitted"], len(body["rows"]), body["gap_after"]) == (150, 70, 80, 60)
    assert [row["row"] for row in body["rows"]][58:62] == [59, 60, 131, 132]
    assert body["rows"][0]["cells"] == ["Date", "Narration", "Amount"]  # empty cells at a row's end are dropped
    assert body["rows"][-1]["row"] == 150


def test_a_cell_longer_than_the_preview_shows_marks_its_row_cut(client):
    body = preview(client, "wide.csv", ("Date," + "x" * 1500 + "\n").encode()).json()
    (row,) = body["rows"]
    assert row["cut"] is True and len(row["cells"][1]) == 1000


@pytest.mark.parametrize(
    ("name", "blob", "said"),
    [
        ("junk.csv", b"\xff\xfe\x00junk", "junk.csv: "),
        ("scanned.pdf", pdf_samples.SCANNED, "scanned.pdf: the PDF has no text"),
    ],
)
def test_a_file_a_map_cannot_read_is_refused_at_preview(client, name, blob, said):
    refused = preview(client, name, blob)
    assert refused.status_code == 422 and refused.json()["detail"].startswith(said), refused.json()


def test_the_screens_learn_what_a_map_may_declare_and_which_workflows_read_maps(client):
    listed = client.get(f"/firms/{FIRM}/maps").json()["formats"]
    assert listed["format"] == "arthtrace.statement_map/v1" and listed["max_preamble"] == 30
    assert listed["orders"] == ["oldest first", "newest first"]
    assert "DD/MM/YYYY" in listed["dates"] and listed["numbers"] == ["1,23,456.78", "123,456.78", "123456.78"]
    reads = {workflow["id"]: workflow["maps"] for workflow in client.get("/workflows").json()}
    assert reads == {"itr3_fno": [], "fsi_dividends": ["foreign.dividends"], "funds_ledger": [], "ledger_bank": ["bank.statement"],
                     "ais_trades": ["ais.sale_of_securities"], "tds_bank": ["tax.tds_lines", "bank.statement"],
                     "settlement_bank": ["gateway.settlement_report", "bank.statement"],
                     "payment_execution": ["company.approved_payments", "bank.payment_report"]}


def test_a_tried_map_gives_its_rows_and_the_opening_and_closing_balances(client):
    files = [("file", ("example-bank.csv", bank_samples.EXAMPLE, "text/csv"))]
    tried = client.post(f"/firms/{FIRM}/maps/check", files=files, data={"map": json.dumps(DRAFT)}).json()
    first, last = tried["lines"][0], tried["lines"][-1]
    opening = Decimal(first["balance"]) - Decimal(first["credit"]) + Decimal(first["debit"])
    assert (tried["rows"], tried["currency"], tried["count"]) == ([8, 31], "INR", len(tried["lines"]))
    assert (Decimal(tried["opening"]), tried["closing"]) == (opening, last["balance"])
    assert tried["kind"] == "bank.statement" and tried["summary"].startswith("Opening balance 120000.00 INR")



DIVIDEND_DRAFT = {key: value for key, value in fsi_samples.BROKER_MAP.items() if not key.startswith("confirmed")}


def test_a_cas_dividend_map_lets_the_firm_upload_and_run_a_brokers_report(client):
    body = {"firm_ref": FIRM, "case_ref": "SYN-FSI-MAP", "tax_year": "2025-26", "origin": "synthetic", "workflow": "fsi_dividends"}
    case_id = client.post("/cases", json=body).json()["id"]
    assert client.post(f"/cases/{case_id}/consent", json=fsi_samples.CONSENT).status_code == 200
    refused = upload(client, case_id, fsi_samples.BROKER_FILE, fsi_samples.BROKER)
    assert refused.status_code == 422 and "is not a file ArthTrace reads for this case yet" in refused.json()["detail"]
    recorded = client.post(f"/firms/{FIRM}/maps", json={"map": DIVIDEND_DRAFT, "confirmed_by": "CA-01"})
    assert recorded.status_code == 200 and recorded.json()["map"]["kind"] == "foreign.dividends"
    assert upload(client, case_id, fsi_samples.BROKER_FILE, fsi_samples.BROKER).status_code == 200
    rates = {"file": (fsi_samples.RATES_FILE, fsi_samples.RATES, "text/csv")}
    assert client.put(f"/cases/{case_id}/references/{fsi_samples.RATES_KIND}", files=rates).status_code == 200
    assert client.put(f"/cases/{case_id}/ca_inputs", json={"ca_inputs": fsi_samples.CA_INPUTS}).status_code == 200
    run = client.post(f"/cases/{case_id}/runs").json()
    figures = {figure["field"]: figure["amount"] for figure in run["figures"]}
    assert figures == {
        "dividends.gross_inr": "21681.18",
        "dividends.country.GB": "8420.00",
        "dividends.country.US": "13261.18",
        "foreign_tax.country.US": "3315.09",
        "foreign_tax.credit_inr": "3315.09",
    }  # the schedule's figures, from the broker's own report
    (used,) = run["maps"]
    assert (used["id"], used["kind"], used["confirmed_by"]) == ("example-broker-dividends", "foreign.dividends", "CA-01")


def test_a_dividend_map_is_tried_with_its_totals_by_currency(client):
    files = [("file", (fsi_samples.BROKER_FILE, fsi_samples.BROKER, "text/csv"))]
    tried = client.post(f"/firms/{FIRM}/maps/check", files=files, data={"map": json.dumps(DIVIDEND_DRAFT)}).json()
    assert (tried["kind"], tried["fits"], tried["header_row"], tried["end_row"], tried["count"], tried["rows"]) == (
        "foreign.dividends", True, 6, 11, 3, [7, 9],
    )  # fmt: skip
    assert tried["totals"] == [
        {"currency": "GBP", "gross": "80.00", "tax_withheld": "0.00", "count": 1},
        {"currency": "USD", "gross": "163.45", "tax_withheld": "40.86", "count": 2},
    ]
    assert tried["summary"] == "GBP: gross 80.00, tax withheld 0.00; USD: gross 163.45, tax withheld 40.86"
    assert tried["lines"][2]["payer"] == "Sample Pharma plc" and "balances_follow" not in tried
    wrong = dict(DIVIDEND_DRAFT, order="oldest first")
    refused = client.post(f"/firms/{FIRM}/maps/check", files=files, data={"map": json.dumps(wrong)})
    assert refused.status_code == 422 and "a dividend map has none" in refused.json()["detail"]


def test_a_banks_xls_download_is_previewed_mapped_and_run_like_its_csv(client):
    shown = preview(client, "example-bank.xls", bank_samples.EXAMPLE_XLS).json()
    assert (shown["form"], shown["sheet"]) == ("xls", "Statement")
    (header,) = [row for row in shown["rows"] if row["cells"] == bank_samples.EXAMPLE_HEADER]
    assert header["row"] == 7
    assert record(client).status_code == 200
    case_id = new_case(client)
    assert upload(client, case_id, "ledger.pdf", ledger_samples.LEDGER).status_code == 200
    assert upload(client, case_id, "example-bank.xls", bank_samples.EXAMPLE_XLS).status_code == 200
    run = client.post(f"/cases/{case_id}/runs").json()
    assert (run["counts"]["bank_lines"], run["counts"]["pairings"], run["counts"]["findings"]) == (24, 5, 0)


PDF_DRAFT = {key: value for key, value in bank_samples.EXAMPLE_PDF_MAP.items() if not key.startswith("confirmed")}


def test_a_banks_pdf_statement_is_tried_and_run_through_its_map_like_its_csv(client):
    files = [("file", ("example-bank.pdf", bank_samples.EXAMPLE_PDF, "application/pdf"))]
    tried = client.post(f"/firms/{FIRM}/maps/check", files=files, data={"map": json.dumps(PDF_DRAFT)}).json()
    where = (tried["form"], tried["header_page"], tried["header_row"], tried["end_page"], tried["end_row"])
    assert where == ("pdf", 1, 6, 2, 19)
    assert (tried["count"], tried["pages"], tried["rows"][0], tried["balances_follow"]) == (24, [1, 2], 9, True)
    assert [(item["page"], item["row"]) for item in tried["skipped"]] == [(1, 8), (1, 27), (1, 28), (2, 6)]
    assert (tried["lines"][0]["page"], tried["lines"][0]["row"]) == (1, 9)
    pdf_parts = {key: PDF_DRAFT[key] for key in ("id", "title", "form", "skip", "wraps")}
    assert record(client, **pdf_parts).status_code == 200
    case_id = new_case(client)
    assert upload(client, case_id, "ledger.pdf", ledger_samples.LEDGER).status_code == 200
    assert upload(client, case_id, "example-bank.pdf", bank_samples.EXAMPLE_PDF).status_code == 200
    run = client.post(f"/cases/{case_id}/runs").json()
    assert (run["counts"]["bank_lines"], run["counts"]["pairings"], run["counts"]["findings"]) == (24, 5, 0)


def preview_pdf(client, blob: bytes = bank_samples.EXAMPLE_PDF, **data):
    files = [("file", ("example-bank.pdf", blob, "application/pdf"))]
    return client.post(f"/firms/{FIRM}/maps/preview", files=files, data=data)


SPLIT_HEADER = ["Txn Date", "Value Date", "Description", "Ref No./ Cheque No.", "Debit", "Credit", "Balance"]


def test_a_pdfs_lines_are_shown_by_page_then_split_under_the_header_a_ca_picks(client):
    lines = preview_pdf(client).json()
    assert (lines["form"], lines["pages"], lines["titles"]) == ("pdf", 2, [])
    (header,) = [row for row in lines["rows"] if (row["page"], row["row"]) == (1, 6)]
    assert header["cells"][3] == "Ref No./" and header["below"] == SPLIT_HEADER  # a header printed over two lines
    split = preview_pdf(client, header_page=1, header_line=6, header_below="true").json()
    assert split["titles"] == SPLIT_HEADER
    at = next(index for index, row in enumerate(split["rows"]) if row.get("header"))
    assert (split["rows"][at]["page"], split["rows"][at]["row"], split["rows"][at]["cells"]) == (1, 6, SPLIT_HEADER)
    assert split["rows"][at + 1]["cells"] == ["", "", "Opening Balance", "", "", "", "1,20,000.00 Cr"]
    salary = ["01/04/2025", "01/04/2025", "Salary, Example Employer (made up)", "", "", "85,000.00", "2,05,000.00 Cr"]
    assert split["rows"][at + 2] == {"row": 9, "cells": salary, "page": 1}
    assert {row["page"] for row in split["rows"][at + 1 :]} == {1, 2}
    assert "has no line 99 on page 1" in preview_pdf(client, header_page=1, header_line=99).json()["detail"]


def test_a_password_protected_pdf_is_read_with_its_password_and_kept_nowhere(client, tmp_path):
    locked = bank_samples.EXAMPLE_PDF_LOCKED
    assert "is password-protected: give its password" in preview_pdf(client, locked).json()["detail"]
    assert "the password does not open this PDF" in preview_pdf(client, locked, password="wrong").json()["detail"]
    assert preview_pdf(client, locked, password=bank_samples.PDF_PASSWORD).json()["pages"] == 2
    files = [("file", ("example-bank.pdf", locked, "application/pdf"))]
    data = {"map": json.dumps(PDF_DRAFT), "password": bank_samples.PDF_PASSWORD}
    tried = client.post(f"/firms/{FIRM}/maps/check", files=files, data=data).json()
    assert (tried["fits"], tried["count"], tried["balances_follow"]) == (True, 24, True)
    written = [path.read_bytes() for path in (tmp_path / "data").rglob("*") if path.is_file()]
    assert not any(bank_samples.PDF_PASSWORD.encode() in blob for blob in written)


def test_a_banks_web_page_download_is_refused_until_mapped_then_previewed_tried_and_run_like_its_csv(client):
    case_id = new_case(client)
    refused = upload(client, case_id, "example-bank-web.xls", bank_samples.EXAMPLE_WEB)
    assert refused.status_code == 422 and "is not a file ArthTrace reads for this case yet" in refused.json()["detail"]
    shown = preview(client, "example-bank-web.xls", bank_samples.EXAMPLE_WEB).json()
    assert (shown["form"], shown["sheet"], shown["total_rows"]) == ("html", "", 34)  # 35 rows down the page, one empty
    (header,) = [row for row in shown["rows"] if row["cells"] == bank_samples.EXAMPLE_HEADER]
    assert header["row"] == 6  # under the bank's name and the account's own table
    files = [("file", ("example-bank-web.xls", bank_samples.EXAMPLE_WEB, "application/vnd.ms-excel"))]
    tried = client.post(f"/firms/{FIRM}/maps/check", files=files, data={"map": json.dumps(DRAFT)}).json()
    found = (tried["fits"], tried["form"], tried["header_row"], tried["count"], tried["end_row"])
    assert found == (True, "html", 6, 24, 32)
    assert record(client).status_code == 200
    assert upload(client, case_id, "ledger.pdf", ledger_samples.LEDGER).status_code == 200
    assert upload(client, case_id, "example-bank-web.xls", bank_samples.EXAMPLE_WEB).status_code == 200
    run = client.post(f"/cases/{case_id}/runs").json()
    assert (run["counts"]["bank_lines"], run["counts"]["pairings"], run["counts"]["findings"]) == (24, 5, 0)


def test_an_excel_2003_xml_file_saved_as_a_spreadsheet_is_refused_at_preview_as_what_it_is(client):
    xml = b'<?xml version="1.0"?><Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet"></Workbook>'
    refused = preview(client, "statement.xls", xml)
    assert refused.status_code == 422
    assert "is an Excel 2003 XML file saved under a spreadsheet's name" in refused.json()["detail"]


def test_a_report_with_the_tax_on_rows_of_its_own_is_tried_with_each_tax_paired(client):
    draft = {key: value for key, value in fsi_samples.ACTIVITY_MAP.items() if not key.startswith("confirmed")}
    files = [("file", (fsi_samples.ACTIVITY_FILE, fsi_samples.ACTIVITY, "text/csv"))]
    tried = client.post(f"/firms/{FIRM}/maps/check", files=files, data={"map": json.dumps(draft)}).json()
    assert (tried["fits"], tried["kind"], tried["count"]) == (True, "foreign.dividends", 3)
    totals = [(item["currency"], item["gross"], item["tax_withheld"]) for item in tried["totals"]]
    assert totals == [("GBP", "80.00", "0.00"), ("USD", "163.45", "40.86")]
    unpaired = dict(draft, tax_sign="plus")  # the report prints its tax as a negative amount
    refused = client.post(f"/firms/{FIRM}/maps/check", files=files, data={"map": json.dumps(unpaired)}).json()
    assert "row 8, column Amount: '-10.00' is not a tax as the map prints one (positive" in refused["refused"]
