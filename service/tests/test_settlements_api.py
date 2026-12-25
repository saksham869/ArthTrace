"""The service runs a payment gateway's settlements against the bank: each settlement matched to the bank line
it was paid in, by its UTR or its amount, on made-up files (testpack/settlement_samples.py). Two clicks lead from
a figure to a settlement, its lines in the report and the bank line it paired with, each at its place in its
own file. The case's consent must cover reconciling payments, not a tax working paper."""
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "testpack"))

import settlement_samples  # noqa: E402

from arth_service import samples  # noqa: E402
from arth_service.main import create_app  # noqa: E402

CASE = {
    "firm_ref": "FIRM-DEMO",
    "case_ref": "SYN-SETTLE-001",
    "tax_year": "2025-26",
    "origin": "synthetic",
    "workflow": "settlement_bank",
}
CONSENT = {key: settlement_samples.CASE["consent"][key] for key in ("notice_version", "purposes", "data_categories",
                                                                    "given_at", "channel")}  # fmt: skip


@pytest.fixture
def client(tmp_path) -> TestClient:
    return TestClient(create_app(tmp_path / "data"))


def run_settlements(client, report: bytes = settlement_samples.PROBLEMS, bank: bytes = settlement_samples.PROBLEM_BANK,
                    consent: dict = CONSENT) -> dict:  # fmt: skip
    case_id = client.post("/cases", json=CASE).json()["id"]
    assert client.post(f"/cases/{case_id}/consent", json=consent).status_code == 200
    files = [("files", ("settlements.csv", report, "text/csv")), ("files", ("bank.csv", bank, "text/csv"))]
    assert client.post(f"/cases/{case_id}/documents", files=files).status_code == 200
    response = client.post(f"/cases/{case_id}/runs")
    assert response.status_code == 200, response.text
    return response.json()


def figure(run: dict, field: str) -> dict:
    return next(item for item in run["figures"] if item["field"] == field)


def test_the_workflow_is_listed_with_its_purpose_and_both_files(client):
    listed = {item["id"]: item for item in client.get("/workflows").json()}
    assert listed["settlement_bank"]["purpose"] == "payment_reconciliation"
    assert listed["settlement_bank"]["inputs"] == ["gateway.settlement_report", "bank.statement"]
    assert listed["settlement_bank"]["maps"] == ["gateway.settlement_report", "bank.statement"]
    assert listed["ledger_bank"]["purpose"] == "tax_working_paper"


def test_the_run_shows_how_the_money_flowed_and_each_settlement_by_status(client):
    run = run_settlements(client)
    assert run["workflow"]["id"] == "settlement_bank"
    assert run["counts"] == {"documents": 2, "report_lines": 21, "settlements": 6, "bank_lines": 10, "pairings": 3,
                             "findings": 6, "short": 1, "missing": 1, "ambiguous": 1, "disagree": 1, "lines_off": 1,
                             "not_settled": 2, "pending": 1}  # fmt: skip
    assert run["exceptions_by_code"] == {"E15": 1, "E16": 1, "E20": 1, "E21": 1, "E22": 1, "E23": 1}
    assert figure(run, "settlements.flow.difference")["amount"] == "0.38"
    assert figure(run, "settlements.settlement.short")["amount"] == "4929.84"
    assert figure(run, "settlements.settlement.missing")["entries"] == 1
    assert all(item["awaiting_ca_confirmation"] for item in run["figures"])


def test_two_clicks_lead_from_a_figure_to_the_settlement_its_lines_and_its_bank_line(client):
    run = run_settlements(client)
    short = client.get(f"/values/{figure(run, 'settlements.settlement.short')['id']}/evidence").json()
    assert [item["kind"] for item in short["lines"]] == ["Settlement setl_EX0004"]
    settlement = client.get(f"/values/{short['next'][0]}/evidence").json()
    assert settlement["status"] == "credited short" and "paid 15.00 less" in settlement["said"]
    assert settlement["sides"] == {"left": "Report", "right": "Bank"}
    assert [item["kind"] for item in settlement["report"]] == ["payment pay_EX0011", "payment pay_EX0012", "payment pay_EX0013"]
    assert [(item["place"]["file"], item["place"]["row"]) for item in settlement["bank"]] == [("bank.csv", 9)]
    assert settlement["link"]["kind"] == "reference" and settlement["link"]["difference"] == "-15.00"


def test_a_figure_of_the_money_flow_lists_its_lines_and_each_opens_its_settlement(client):
    run = run_settlements(client)
    off = client.get(f"/values/{figure(run, 'settlements.flow.difference')['id']}/evidence").json()
    assert [item["kind"] for item in off["lines"]] == ["payment pay_EX0001"]
    opened = client.get(f"/values/{off['next'][0]}/evidence").json()
    assert opened["value"]["label"].startswith("Settlement setl_EX0001") and opened["status"] == "matched"
    pending = client.get(f"/values/{figure(run, 'settlements.flow.payments')['id']}/evidence").json()
    waiting = [item for item in pending["lines"] if item["status"] == "not settled"]
    assert [item["kind"] for item in waiting] == ["payment pay_EX0018", "payment pay_EX0014"]
    alone = client.get(f"/values/{pending['next'][pending['lines'].index(waiting[0])]}/evidence").json()
    assert alone["status"] == "not settled" and alone["bank"] == []


def test_bank_money_in_with_no_settlement_lists_its_lines(client):
    run = run_settlements(client)
    unpaired = client.get(f"/values/{figure(run, 'settlements.bank.in')['id']}/evidence").json()
    assert [item["reference"] for item in unpaired["lines"]] == ["EXGWN26032900006"]
    line = client.get(f"/values/{unpaired['next'][0]}/evidence").json()
    assert line["status"] == "not matched" and line["report"] == []


def test_a_case_whose_consent_covers_a_tax_working_paper_is_refused(client):
    taxed = dict(CONSENT, purposes=["tax_working_paper"])
    case_id = client.post("/cases", json=CASE).json()["id"]
    assert client.post(f"/cases/{case_id}/consent", json=taxed).status_code == 200
    files = [("files", ("settlements.csv", settlement_samples.REPORT, "text/csv")),
             ("files", ("bank.csv", settlement_samples.BANK, "text/csv"))]  # fmt: skip
    client.post(f"/cases/{case_id}/documents", files=files)
    response = client.post(f"/cases/{case_id}/runs")
    assert response.status_code >= 400 and "payment_reconciliation" in response.text


def test_the_settlements_sample_opens_with_one_problem_of_each_kind(client):
    made = client.post("/samples/settlement_bank").json()
    assert made["made"] and made["case"]["firm_ref"] == "SAMPLE" and made["case"]["workflow"] == "settlement_bank"
    assert made["case"]["consent"]["purposes"] == ["payment_reconciliation"]
    run = client.get(f"/runs/{made['run_id']}").json()
    assert run["exceptions_by_code"] == {"E15": 1, "E16": 1, "E20": 1, "E21": 1, "E22": 1, "E23": 1}
    assert client.post("/samples/settlement_bank").json()["made"] is False


def test_the_shipped_settlements_sample_is_the_test_pack_problem_month():
    shipped = dict(samples.SAMPLES["settlement_bank"].files())
    assert shipped == {"bank.csv": settlement_samples.PROBLEM_BANK, "settlements.csv": settlement_samples.PROBLEMS}, (
        "copy testpack/settlement_samples.py's PROBLEMS and PROBLEM_BANK again"
    )
