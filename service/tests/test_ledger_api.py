"""The service runs the third workflow: a funds ledger, checked line by line, on a made-up statement in
the layout of Groww's (testpack/ledger_samples.py). Two clicks lead from a figure to an entry's line."""
import io
import sys
import zipfile
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "testpack"))

import ledger_samples  # noqa: E402
import pdf_samples  # noqa: E402

from arth_service.main import create_app  # noqa: E402

CASE = {
    "firm_ref": "FIRM-DEMO",
    "case_ref": "SYN-LEDGER-001",
    "tax_year": "2025-26",
    "origin": "synthetic",
    "workflow": "funds_ledger",
}


@pytest.fixture
def client(tmp_path) -> TestClient:
    return TestClient(create_app(tmp_path / "data"))


def upload(client, case_id: str, *files: tuple[str, bytes]):
    sent = [("files", (name, blob, "application/pdf")) for name, blob in files]
    return client.post(f"/cases/{case_id}/documents", files=sent)


def run_ledger(client, blob: bytes = ledger_samples.LEDGER, case_ref: str = CASE["case_ref"], name: str = "ledger.pdf"):
    case_id = client.post("/cases", json=dict(CASE, case_ref=case_ref)).json()["id"]
    assert client.post(f"/cases/{case_id}/consent", json=ledger_samples.CASE["consent"]).status_code == 200
    assert upload(client, case_id, (name, blob)).status_code == 200
    response = client.post(f"/cases/{case_id}/runs")
    assert response.status_code == 200, response.text
    return response.json()


def test_the_ledger_workflow_is_listed(client):
    listed = {item["id"]: item for item in client.get("/workflows").json()}
    assert listed["funds_ledger"]["inputs"] == ["broker.funds_ledger"]
    assert listed["funds_ledger"]["references"] == []
    assert "one per case" in listed["funds_ledger"]["reads"]


def test_a_run_gives_the_statement_figures_in_reading_order(client):
    run = run_ledger(client)
    assert run["workflow"]["id"] == "funds_ledger"
    assert run["counts"] == {"documents": 1, "entries": 13, "findings": 0, "balance_breaks": 0, "other": 0}
    figures = {item["field"]: item for item in run["figures"]}
    assert [item["field"] for item in run["figures"]] == [
        "ledger.opening_balance", "ledger.deposit", "ledger.withdrawal", "ledger.settlement", "ledger.other",
        "ledger.closing_balance", "ledger.difference",
    ]  # fmt: skip
    amounts = {field.removeprefix("ledger."): item["amount"] for field, item in figures.items()}
    assert amounts == {
        "opening_balance": "2500.00", "deposit": "40000.00", "withdrawal": "37000.00", "settlement": "1249.50",
        "other": "0.00", "closing_balance": "6749.50", "difference": "0.00",
    }  # fmt: skip
    assert (figures["ledger.deposit"]["entries"], figures["ledger.settlement"]["entries"]) == (2, 8)
    assert all(item["rule"] == "LEDGER-TOTALS" and item["awaiting_ca_confirmation"] for item in run["figures"])
    assert run["statement"]["period"] == {"from": "2025-04-01", "to": "2026-03-31"}
    assert run["formula_check"]["status"] in ("passed", "skipped")


def test_two_clicks_lead_from_a_figure_to_the_entry_and_its_line(client):
    run = run_ledger(client)
    withdrawals = next(item for item in run["figures"] if item["field"] == "ledger.withdrawal")
    first = client.get(f"/values/{withdrawals['id']}/evidence").json()
    assert [entry["traded"] for entry in first["entries"]] == ["2025-05-02", "2025-09-23", "2025-12-11"]
    assert first["value"]["amount"] == "37000.00" and len(first["next"]) == 3
    second = client.get(f"/values/{first['next'][2]}/evidence").json()
    source = second["entry"]["source"]
    assert (source["file"], source["page"], source["row"]) == ("ledger.pdf", 1, 8)
    assert source["cells"]["Debit(Rs.)"] == "12000" and "\n" in source["cells"]["Voucher No."]
    assert second["balance"] == {
        "before": "21869.75", "before_is": "the balance printed after the entry before", "credit": "0.00",
        "debit": "12000.00", "expected": "9869.75", "printed": "9869.75", "difference": "0.00",
    }  # fmt: skip
    opening = client.get(f"/values/{run['id']}~ledger.opening_balance/evidence").json()
    assert [entry["sequence"] for entry in opening["entries"]] == [1]
    oldest = client.get(f"/values/{opening['next'][0]}/evidence").json()
    assert oldest["balance"]["before_is"] == "the opening balance, which this entry gives"
    assert client.get(f"/values/{run['id']}~ledger.nothing/evidence").status_code == 404


def test_a_balance_that_breaks_is_an_exception_with_its_lines_and_the_difference_leads_to_it(client):
    run = run_ledger(client, ledger_samples.BROKEN)
    assert run["counts"]["balance_breaks"] == 1 and run["exceptions_by_code"] == {"E3": 1}
    (exception,) = client.get(f"/runs/{run['id']}/exceptions").json()["exceptions"]
    assert (exception["code"], exception["severity"], exception["status"]) == ("E3", "high", "open")
    assert [(line["page"], line["row"], line["role"]) for line in exception["detail"]["lines"]] == [
        (1, 22, "the balance before"),
        (1, 20, "the entry"),
    ]
    difference = client.get(f"/values/{run['id']}~ledger.difference/evidence").json()
    assert difference["value"]["amount"] == "-45.00"
    assert [(entry["page"], entry["line"]) for entry in difference["entries"]] == [(1, 20)]
    entry = client.get(f"/values/{difference['next'][0]}/evidence").json()
    assert (entry["balance"]["expected"], entry["balance"]["printed"], entry["balance"]["difference"]) == (
        "7948.60", "7903.60", "-45.00",
    )  # fmt: skip
    decided = client.post(f"/exceptions/{exception['id']}/decisions", json={"decision": "noted", "reviewer_ref": "CA-1"})
    assert decided.status_code == 200
    again = decided.json()["run"]
    assert again["id"] != run["id"] and again["figures"] == [dict(item, id=item["id"].replace(run["id"], again["id"]))
                                                             for item in run["figures"]]  # fmt: skip


def test_files_the_ledger_workflow_does_not_read_are_refused_at_upload(client):
    case_id = client.post("/cases", json=CASE).json()["id"]
    refused = upload(client, case_id, ("statement.pdf", pdf_samples.STATEMENT))
    assert refused.status_code == 422
    assert "not a file ArthTrace reads for this case yet" in refused.json()["detail"]
    assert "Statement of accounts of funds" in refused.json()["detail"]
    assert client.get(f"/cases/{case_id}").json()["documents"] == []


def test_two_statements_in_one_case_are_refused_at_the_run(client):
    case_id = client.post("/cases", json=CASE).json()["id"]
    client.post(f"/cases/{case_id}/consent", json=ledger_samples.CASE["consent"])
    assert upload(client, case_id, ("a.pdf", ledger_samples.LEDGER), ("b.pdf", ledger_samples.TWO_PAGES)).status_code == 200
    refused = client.post(f"/cases/{case_id}/runs")
    assert refused.status_code == 422 and "one statement per case" in refused.json()["detail"]


def test_the_evidence_pack_carries_the_ledger(client):
    run = run_ledger(client)
    response = client.post(f"/runs/{run['id']}/export")
    assert response.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
    assert {"working_paper.xlsx", "manifest.json", "ledger.json", "manifest.sha256"} <= set(names)


@pytest.mark.parametrize("name", ["Groww Ledger (01 Apr, 2025 - 31 Mar, 2026).pdf", "P&L ledger [copy].pdf", "खाता.pdf"])
def test_a_download_keeps_the_name_it_came_with(client, name):
    run = run_ledger(client, name=name)
    figure = client.get(f"/values/{run['id']}~ledger.deposit/evidence").json()
    entry = client.get(f"/values/{figure['next'][0]}/evidence").json()
    assert entry["entry"]["source"]["file"] == name
    taken_out = client.delete(f"/cases/{run['case_id']}/documents/{quote(name, safe='')}")  # as the screens send it
    assert taken_out.status_code == 200 and taken_out.json()["documents"] == []


@pytest.mark.parametrize("name", [".ledger.pdf", "_ledger.pdf", "ledger:2025.pdf", "ledger?.pdf", "ledger|2025.pdf"])
def test_a_name_that_is_not_safe_on_every_system_is_refused_and_nothing_is_added(client, name):
    case_id = client.post("/cases", json=CASE).json()["id"]
    refused = upload(client, case_id, (name, ledger_samples.LEDGER))
    assert refused.status_code == 409
    assert "cannot be kept under that name" in refused.json()["detail"] and "rename the file" in refused.json()["detail"]
    assert client.get(f"/cases/{case_id}").json()["documents"] == []
