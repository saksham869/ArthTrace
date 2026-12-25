"""The service runs the second workflow too: Schedule FSI for dividends from abroad, on made-up files
(testpack/fsi_samples.py). A case picks its workflow; the rate file is uploaded as reference data."""
import hashlib
import io
import sys
import zipfile
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader, PdfWriter

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "testpack"))

import fsi_samples  # noqa: E402
import make_pack  # noqa: E402
import pdf_samples  # noqa: E402

from arth_engine.kernel import scans  # noqa: E402
from arth_service.main import create_app  # noqa: E402

CASE = {
    "firm_ref": "FIRM-DEMO",
    "case_ref": "SYN-FSI-001",
    "tax_year": "2025-26",
    "origin": "synthetic",
    "workflow": "fsi_dividends",
}
RATES_URL = "/cases/{}/references/" + fsi_samples.RATES_KIND


@pytest.fixture
def client(tmp_path) -> TestClient:
    return TestClient(create_app(tmp_path / "data"))


def add_dividends(client, case_id: str):
    return client.post(
        f"/cases/{case_id}/documents", files=[("files", (fsi_samples.DIVIDENDS_FILE, fsi_samples.DIVIDENDS, "text/csv"))]
    )


def put_rates(client, case_id: str, name: str = fsi_samples.RATES_FILE, blob: bytes = fsi_samples.RATES):
    return client.put(RATES_URL.format(case_id), files={"file": (name, blob, "text/csv")})


def ready_case(client) -> str:
    """A dividend case with consent, the schedule, SBI's rates and the CA's inputs for the credit."""
    case_id = client.post("/cases", json=CASE).json()["id"]
    assert client.post(f"/cases/{case_id}/consent", json=fsi_samples.CONSENT).status_code == 200
    assert add_dividends(client, case_id).status_code == 200
    assert put_rates(client, case_id).status_code == 200
    assert client.put(f"/cases/{case_id}/ca_inputs", json={"ca_inputs": fsi_samples.CA_INPUTS}).status_code == 200
    return case_id


def test_the_workflows_are_listed_with_what_they_read_and_need(client):
    listed = {item["id"]: item for item in client.get("/workflows").json()}
    assert set(listed) == {"itr3_fno", "fsi_dividends", "funds_ledger", "ledger_bank", "ais_trades", "tds_bank",
                           "settlement_bank", "payment_execution"}
    assert (listed["fsi_dividends"]["inputs"], listed["fsi_dividends"]["references"]) == (
        ["foreign.dividends"],
        ["sbi.tt_buying_rates"],
    )
    assert listed["itr3_fno"]["references"] == [] and listed["itr3_fno"]["reads"] == "a Zerodha tradebook CSV"


def test_an_unknown_workflow_is_refused(client):
    response = client.post("/cases", json=dict(CASE, workflow="itr9"))
    assert response.status_code == 422 and "/workflows" in response.json()["detail"]


def test_one_client_and_year_can_have_a_case_in_each_workflow(client):
    fno = client.post("/cases", json=dict(CASE, workflow="itr3_fno")).json()
    fsi = client.post("/cases", json=CASE).json()
    assert fno["id"] != fsi["id"] and (fno["workflow"], fsi["workflow"]) == ("itr3_fno", "fsi_dividends")


def test_a_dividend_run_reports_its_figures_by_country(client):
    run = client.post(f"/cases/{ready_case(client)}/runs").json()
    assert (run["workflow"]["id"], run["origin"], run["status"]) == ("fsi_dividends", "synthetic", "finished")
    assert run["counts"] == {
        "documents": 1,
        "reference_files": 1,
        "dividends": 3,
        "set_aside": 0,
        "findings": 0,
        "rates_from_an_earlier_date": 2,
    }
    figures = {figure["field"]: figure["amount"] for figure in run["figures"]}
    assert figures == {
        "dividends.gross_inr": "21681.18",
        "dividends.country.GB": "8420.00",
        "dividends.country.US": "13261.18",
        "foreign_tax.country.US": "3315.09",
        "foreign_tax.credit_inr": "3315.09",
    }
    assert all(figure["awaiting_ca_confirmation"] for figure in run["figures"])
    assert run["references"] == [{"kind": "sbi.tt_buying_rates", "sha256": hashlib.sha256(fsi_samples.RATES).hexdigest()}]
    assert run["formula_check"]["status"] in ("passed", "skipped")
    assert client.get(f"/runs/{run['id']}").json() == run


def test_two_clicks_from_a_country_total_to_the_statement_row_and_the_rate_row(client):
    run = client.post(f"/cases/{ready_case(client)}/runs").json()
    us = next(figure for figure in run["figures"] if figure["field"] == "dividends.country.US")
    first = client.get(f"/values/{us['id']}/evidence").json()
    assert [rule["id"] for rule in first["rules"]] == ["FSI-DIVIDENDS", "FX-SBI-TT"]
    assert sum(Decimal(conversion["rupees"]) for conversion in first["conversions"]) == Decimal(us["amount"])
    assert [(item["dividend"]["pay_date"], item["dividend"]["payer"]) for item in first["conversions"]] == [
        ("2025-09-15", "Example Software Inc"),
        ("2025-11-20", "Example Software Inc"),
    ]
    november = client.get(f"/values/{first['next'][1]}/evidence").json()  # by payment date: September, then November
    source = november["dividend"]["source"]
    assert (source["file"], source["row"], source["cells"]["gross"]) == ("dividends.csv", 3, "123.45")
    assert november["rate"] == {"file": "sbi-tt-rates.csv", "row": 3, "date": "2025-10-31", "value": "81.5000"}
    assert (november["value"]["amount"], november["conversion"]["converted"]["amount"]) == ("10061.18", "10061.175000")
    assert client.get(f"/values/{run['id']}~dividends.country.FR/evidence").status_code == 404


def test_reference_files_are_checked_before_they_enter_the_case(client):
    case_id = client.post("/cases", json=CASE).json()["id"]
    wrong_kind = client.put(f"/cases/{case_id}/references/rbi.reference_rates", files={"file": ("r.csv", b"x", "text/csv")})
    assert wrong_kind.status_code == 422 and "sbi.tt_buying_rates" in wrong_kind.json()["detail"]
    refused = put_rates(client, case_id, "rates.csv", b"day,rate\n2025-08-29,80\n").json()["detail"]
    assert refused.startswith("rates.csv, row 1") and refused.count("rates.csv") == 1 and "nothing was added" in refused
    assert client.get(f"/cases/{case_id}").json()["references"] == {}


def test_a_run_without_its_rate_file_is_refused_and_a_tradebook_is_not_a_dividend_file(client, tmp_path):
    case_id = client.post("/cases", json=CASE).json()["id"]
    client.post(f"/cases/{case_id}/consent", json=fsi_samples.CONSENT)
    add_dividends(client, case_id)
    response = client.post(f"/cases/{case_id}/runs")
    assert response.status_code == 422 and "sbi.tt_buying_rates" in response.json()["detail"]
    make_pack.build(tmp_path / "pack")
    tradebook = (tmp_path / "pack" / "clean" / make_pack.FO_FILE).read_bytes()
    refused = client.post(f"/cases/{case_id}/documents", files=[("files", (make_pack.FO_FILE, tradebook, "text/csv"))])
    assert refused.status_code == 422 and "dividend schedule" in refused.json()["detail"]


def test_a_reference_file_and_a_document_cannot_share_a_name(client):
    case_id = client.post("/cases", json=CASE).json()["id"]
    add_dividends(client, case_id)
    assert put_rates(client, case_id, name=fsi_samples.DIVIDENDS_FILE).status_code == 409


def test_a_new_rate_file_replaces_the_old_one_and_gives_a_new_run(client):
    case_id = ready_case(client)
    first = client.post(f"/cases/{case_id}/runs").json()
    changed = fsi_samples.RATES.replace(b"81.5000", b"81.6000")
    assert put_rates(client, case_id, "sbi-tt-rates-v2.csv", changed).status_code == 200
    second = client.post(f"/cases/{case_id}/runs").json()
    assert second["id"] != first["id"]
    assert {figure["field"]: figure["amount"] for figure in second["figures"]}["dividends.gross_inr"] == "21693.52"
    assert client.get(f"/cases/{case_id}").json()["references"]["sbi.tt_buying_rates"]["name"] == "sbi-tt-rates-v2.csv"
    assert client.delete(RATES_URL.format(case_id)).json()["references"] == {}


def test_the_dividend_evidence_pack_holds_the_rates_and_the_figures(client):
    run = client.post(f"/cases/{ready_case(client)}/runs").json()
    names = set(zipfile.ZipFile(io.BytesIO(client.post(f"/runs/{run['id']}/export").content)).namelist())
    assert {"working_paper.xlsx", "manifest.json", "manifest.sha256", "dividends.json", "references.json"} <= names


def test_a_pdf_statement_runs_like_the_schedule_and_its_evidence_names_page_and_line(client):
    case_id = client.post("/cases", json=CASE).json()["id"]
    client.post(f"/cases/{case_id}/consent", json=fsi_samples.CONSENT)
    statement = [("files", ("statement.pdf", pdf_samples.STATEMENT, "application/pdf"))]
    added = client.post(f"/cases/{case_id}/documents", files=statement)
    assert added.status_code == 200
    assert put_rates(client, case_id).status_code == 200
    run = client.post(f"/cases/{case_id}/runs").json()
    figures = {figure["field"]: figure["amount"] for figure in run["figures"] if figure["field"].startswith("dividends.")}
    assert figures == {
        "dividends.gross_inr": "21681.18",
        "dividends.country.GB": "8420.00",
        "dividends.country.US": "13261.18",
    }
    us = next(figure for figure in run["figures"] if figure["field"] == "dividends.country.US")
    first = client.get(f"/values/{us['id']}/evidence").json()
    november = client.get(f"/values/{first['next'][1]}/evidence").json()  # by payment date
    source = november["dividend"]["source"]
    assert (source["file"], source["page"], source["row"]) == ("statement.pdf", 1, 8)
    assert (source["cells"]["Pay date"], source["cells"]["Gross"]) == ("20 Nov 2025", "123.45")


def test_a_locked_or_scanned_pdf_is_refused_at_upload_with_the_reason(client, monkeypatch):
    monkeypatch.setattr(scans, "find_tesseract", lambda: None)  # a computer without Tesseract, whatever this one has
    case_id = client.post("/cases", json=CASE).json()["id"]
    for name, blob, reason in (
        ("locked.pdf", pdf_samples.LOCKED, "password-protected"),
        ("scan.pdf", pdf_samples.SCANNED, "a PDF of pictures with no text, and ArthTrace cannot read it on this"),
    ):
        refused = client.post(f"/cases/{case_id}/documents", files=[("files", (name, blob, "application/pdf"))])
        assert refused.status_code == 422 and reason in refused.json()["detail"]
    assert client.get(f"/cases/{case_id}").json()["documents"] == []


def locked_statement(password: str) -> bytes:
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf_samples.STATEMENT)))
    writer.encrypt(user_password=password, algorithm="AES-256")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def test_a_locked_statement_is_kept_unlocked_and_its_password_nowhere(client, tmp_path):
    password = "Ar7h-Locked-Statement"
    locked = locked_statement(password)
    case_id = client.post("/cases", json=CASE).json()["id"]
    client.post(f"/cases/{case_id}/consent", json=fsi_samples.CONSENT)
    statement = [("files", ("statement.pdf", locked, "application/pdf"))]
    refused = client.post(f"/cases/{case_id}/documents", files=statement)
    assert refused.status_code == 422 and "upload it again with its password" in refused.json()["detail"]
    wrong = client.post(f"/cases/{case_id}/documents", files=statement, data={"password": "not-it"})
    assert wrong.status_code == 422 and "the password does not open this PDF" in wrong.json()["detail"]
    added = client.post(f"/cases/{case_id}/documents", files=statement, data={"password": password})
    assert added.status_code == 200
    origin = {"sha256": hashlib.sha256(locked).hexdigest(), "size": len(locked)}
    assert added.json()["added"][0]["unlocked_from"] == origin
    assert put_rates(client, case_id).status_code == 200
    run = client.post(f"/cases/{case_id}/runs").json()
    assert {figure["field"]: figure["amount"] for figure in run["figures"]}["dividends.gross_inr"] == "21681.18"
    client.post(f"/runs/{run['id']}/export")
    stored = [path.read_bytes() for path in (tmp_path / "data").rglob("*") if path.is_file()]
    assert len(stored) > 10 and not any(password.encode() in blob for blob in stored)


def test_a_dividend_in_the_schedule_and_the_statement_is_counted_once_and_shown_to_the_ca(client):
    case_id = ready_case(client)
    statement = [("files", ("statement.pdf", pdf_samples.STATEMENT, "application/pdf"))]
    assert client.post(f"/cases/{case_id}/documents", files=statement).status_code == 200
    run = client.post(f"/cases/{case_id}/runs").json()
    assert {figure["field"]: figure["amount"] for figure in run["figures"]}["dividends.gross_inr"] == "21681.18"
    assert (run["counts"]["dividends"], run["counts"]["set_aside"], run["exceptions_by_code"]) == (3, 3, {"E4": 3})
    listed = client.get(f"/runs/{run['id']}/exceptions").json()["exceptions"]
    assert {item["status"] for item in listed} == {"open"} and all(len(item["detail"]["copies"]) == 2 for item in listed)
    decided = client.post(
        f"/exceptions/{listed[0]['id']}/decisions",
        json={"decision": "accepted", "note": "the same payment in two files", "reviewer_ref": "CA-1"},
    ).json()
    assert decided["run"]["id"] != run["id"] and decided["run"]["decisions"][0]["decision"] == "accepted"


def test_rejecting_a_duplicate_counts_both_copies_in_the_next_run(client):
    case_id = ready_case(client)
    statement = [("files", ("statement.pdf", pdf_samples.STATEMENT, "application/pdf"))]
    client.post(f"/cases/{case_id}/documents", files=statement)
    run = client.post(f"/cases/{case_id}/runs").json()
    listed = client.get(f"/runs/{run['id']}/exceptions").json()["exceptions"]
    september = next(item for item in listed if item["code"] == "E4" and item["detail"]["pay_date"] == "2025-09-15")
    assert len(september["set_aside"]) == 1
    decision = {"decision": "rejected", "note": "two separate payments", "reviewer_ref": "CA-1"}
    after = client.post(f"/exceptions/{september['id']}/decisions", json=decision).json()["run"]
    figures = {figure["field"]: figure["amount"] for figure in after["figures"]}
    assert (figures["dividends.country.US"], figures["dividends.gross_inr"]) == ("16461.18", "24881.18")
    assert (after["counts"]["dividends"], after["counts"]["set_aside"]) == (4, 2)
    listed = client.get(f"/runs/{after['id']}/exceptions").json()["exceptions"]
    rejected = next(item for item in listed if item["id"] == september["id"])
    assert (rejected["status"], rejected["set_aside"]) == ("rejected", [])


def test_a_tax_on_a_row_of_its_own_is_traced_to_that_row(client):
    """The proof behind a tax the statement lists on a row of its own: the dividend's row, and the tax's."""
    draft = {key: value for key, value in fsi_samples.ACTIVITY_MAP.items() if not key.startswith("confirmed")}
    assert client.post("/firms/FIRM-DEMO/maps", json={"map": draft, "confirmed_by": "CA-01"}).status_code == 200
    case_id = client.post("/cases", json=CASE).json()["id"]
    assert client.post(f"/cases/{case_id}/consent", json=fsi_samples.CONSENT).status_code == 200
    files = [("files", (fsi_samples.ACTIVITY_FILE, fsi_samples.ACTIVITY, "text/csv"))]
    assert client.post(f"/cases/{case_id}/documents", files=files).status_code == 200
    assert put_rates(client, case_id).status_code == 200
    assert client.put(f"/cases/{case_id}/ca_inputs", json={"ca_inputs": fsi_samples.CA_INPUTS}).status_code == 200
    run = client.post(f"/cases/{case_id}/runs").json()
    us = next(figure for figure in run["figures"] if figure["field"] == "dividends.country.US")
    listed = client.get(f"/values/{us['id']}/evidence").json()
    rows = client.get(f"/values/{listed['next'][0]}/evidence").json()["dividend"]  # September's, the first paid
    dividend, tax = rows["source"], rows["tax_source"]  # the tax: the row under it, of the same date, ISIN and currency
    assert (dividend["file"], dividend["page"], dividend["row"]) == (fsi_samples.ACTIVITY_FILE, None, 7)
    assert (tax["file"], tax["row"], tax["cells"]["Type"], tax["cells"]["Amount"]) == (
        fsi_samples.ACTIVITY_FILE, 8, "Withholding Tax", "-10.00"
    )
    credit = client.get(f"/values/{run['id']}~foreign_tax.country.US/evidence").json()
    withheld = client.get(f"/values/{credit['next'][1]}/evidence").json()  # November's tax
    assert (withheld["dividend"]["source"]["row"], withheld["dividend"]["tax_source"]["row"]) == (10, 11)
    gb = next(figure for figure in run["figures"] if figure["field"] == "dividends.country.GB")
    march = client.get(f"/values/{client.get(f'/values/{gb['id']}/evidence').json()['next'][0]}/evidence").json()
    assert "tax_source" not in march["dividend"]  # no tax row: none was withheld
