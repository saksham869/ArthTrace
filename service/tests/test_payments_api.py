"""The service checks a company's approved payments against its bank's payment report: each payment the bank made
paired with its approval, by payment id or by account and amount, on made-up files (testpack/payment_samples.py).
Two clicks lead from a figure to an approved payment and the bank's lines for it, each at its place in its own
file. The case's consent must cover payment assurance, not a tax working paper or a reconciliation of payments."""
import io
import sys
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "testpack"))

import payment_samples  # noqa: E402

from arth_service import samples  # noqa: E402
from arth_service.main import create_app  # noqa: E402

CASE = {
    "firm_ref": "FIRM-DEMO",
    "case_ref": "SYN-PAY-001",
    "tax_year": "2025-26",
    "origin": "synthetic",
    "workflow": "payment_execution",
}
CONSENT = {key: payment_samples.CASE["consent"][key] for key in ("notice_version", "purposes", "data_categories",
                                                                 "given_at", "channel")}  # fmt: skip


@pytest.fixture
def client(tmp_path) -> TestClient:
    return TestClient(create_app(tmp_path / "data"))


def run_payments(client, approved: bytes = payment_samples.PROBLEMS, report: bytes = payment_samples.PROBLEM_REPORT,
                 consent: dict = CONSENT) -> dict:  # fmt: skip
    case_id = client.post("/cases", json=CASE).json()["id"]
    assert client.post(f"/cases/{case_id}/consent", json=consent).status_code == 200
    files = [("files", ("approved.csv", approved, "text/csv")), ("files", ("bank-report.csv", report, "text/csv"))]
    assert client.post(f"/cases/{case_id}/documents", files=files).status_code == 200
    response = client.post(f"/cases/{case_id}/runs")
    assert response.status_code == 200, response.text
    return response.json()


def figure(run: dict, field: str) -> dict:
    return next(item for item in run["figures"] if item["field"] == field)


def evidence(client, value_id: str) -> dict:
    response = client.get(f"/values/{value_id}/evidence")
    assert response.status_code == 200, response.text
    return response.json()


def test_the_workflow_is_listed_with_its_purpose_and_both_files(client):
    listed = {item["id"]: item for item in client.get("/workflows").json()}
    assert listed["payment_execution"]["purpose"] == "payment_assurance"
    assert listed["payment_execution"]["inputs"] == ["company.approved_payments", "bank.payment_report"]
    assert listed["payment_execution"]["maps"] == ["company.approved_payments", "bank.payment_report"]


def test_the_run_shows_the_flow_from_approved_to_paid_and_each_payment_by_status(client):
    run = run_payments(client)
    assert run["workflow"]["id"] == "payment_execution"
    assert run["counts"] == {"documents": 2, "approved": 11, "bank_lines": 12, "pairings": 7, "findings": 10,
                             "paid_as_approved": 1, "not_due": 1, "preparer": 1, "not_approved": 1, "beneficiary": 1,
                             "amount": 1, "twice": 1, "not_paid": 1, "window": 1, "before": 1, "source": 1,
                             "ambiguous": 1}  # fmt: skip
    assert run["exceptions_by_code"] == {code: 1 for code in ("E16", "E24", "E25", "E26", "E27", "E28", "E29", "E30",
                                                              "E31", "E32")}  # fmt: skip
    assert (figure(run, "payments.flow.approved")["amount"], figure(run, "payments.flow.paid")["amount"]) == (
        "233990.00", "240250.00")  # fmt: skip
    assert figure(run, "payments.flow.paid")["entries"] == 10
    assert figure(run, "payments.flow.not_approved")["amount"] == "27500.00"
    assert figure(run, "payments.payment.differences")["entries"] == 5
    assert figure(run, "payments.line.rejected")["entries"] == 2
    assert all(item["awaiting_ca_confirmation"] for item in run["figures"])


def test_two_clicks_lead_from_a_figure_to_the_payment_and_the_bank_lines_for_it(client):
    run = run_payments(client)
    twice = evidence(client, figure(run, "payments.payment.twice")["id"])
    assert [item["kind"] for item in twice["lines"]] == ["P-2603-001 to Sample Supplies"]
    payment = evidence(client, twice["next"][0])
    assert payment["status"] == "paid more than once" and "2 times for one approval" in payment["said"]
    assert payment["sides"] == {"left": "Approved", "right": "Bank report"} and payment["paired_by"] == "payment id"
    assert [(item["place"]["file"], item["place"]["row"]) for item in payment["report"]] == [("approved.csv", 2)]
    assert [(item["place"]["file"], item["place"]["row"], item["reference"]) for item in payment["bank"]] == [
        ("bank-report.csv", 2, "EXBKN26030300011"), ("bank-report.csv", 5, "EXBKN26030500019"),
    ]  # fmt: skip
    assert payment["link"]["kind"] == "payment_id" and payment["link"]["difference"] == "48500.00"


def test_a_payment_with_differences_says_what_differs_and_opens_from_its_bank_line(client):
    run = run_payments(client)
    paid = evidence(client, figure(run, "payments.flow.paid")["id"])
    portal = next(index for index, item in enumerate(paid["lines"]) if item["reference"] == "EXBKN26031800017")
    opened = evidence(client, paid["next"][portal])
    assert opened["value"]["label"] == "Payment P-2603-005 to Sample Facilities"
    assert opened["paired_by"] == "account and amount" and opened["link"]["kind"] == "one_to_one"
    assert opened["said"] == "paid, but not as approved: paid from another of the company's accounts (E32)"
    late = evidence(client, figure(run, "payments.payment.differences")["id"])
    software = late["next"][[item["kind"] for item in late["lines"]].index("P-2603-006 to Sample Software")]
    shown = evidence(client, software)
    assert "paid outside the days its approval covers (E30)" in shown["said"]
    assert [item["narration"].split(" to ")[0] for item in shown["bank"]] == ["Rejected", "Paid"]


def test_a_paid_line_no_approval_covers_and_one_that_fits_two_approvals(client):
    run = run_payments(client)
    unapproved = evidence(client, figure(run, "payments.flow.not_approved")["id"])
    assert [item["narration"] for item in unapproved["lines"]] == ["Paid to EXAMPLE CONSULTANTS, account 141000000999"]
    line = evidence(client, unapproved["next"][0])
    assert line["status"] == "not approved" and "(exception E25)" in line["said"] and line["report"] == []
    held = evidence(client, figure(run, "payments.flow.held_lines")["id"])
    both = evidence(client, held["next"][0])
    assert both["status"] == "ambiguous" and [item["kind"] for item in both["report"]] == [
        "P-2603-009 to Sample Security", "P-2603-010 to Sample Security",
    ]  # fmt: skip
    assert len(both["bank"]) == 1 and both["link"] is None


def test_a_payment_not_paid_and_one_not_due_yet(client):
    run = run_payments(client)
    unpaid = evidence(client, figure(run, "payments.flow.not_paid")["id"])
    opened = evidence(client, unpaid["next"][0])
    assert opened["status"] == "not paid" and "(exception E29)" in opened["said"]
    assert opened["bank"][0]["narration"].endswith("(the beneficiary's account is closed)")
    waiting = evidence(client, figure(run, "payments.flow.not_due")["id"])
    later = evidence(client, waiting["next"][0])
    assert later["status"] == "not due yet" and "runs to 2026-04-03" in later["said"] and later["bank"] == []


def test_a_case_whose_consent_covers_another_purpose_is_refused(client):
    other = dict(CONSENT, purposes=["payment_reconciliation"])
    case_id = client.post("/cases", json=CASE).json()["id"]
    assert client.post(f"/cases/{case_id}/consent", json=other).status_code == 200
    files = [("files", ("approved.csv", payment_samples.PAYMENTS, "text/csv")),
             ("files", ("bank-report.csv", payment_samples.REPORT, "text/csv"))]  # fmt: skip
    client.post(f"/cases/{case_id}/documents", files=files)
    response = client.post(f"/cases/{case_id}/runs")
    assert response.status_code >= 400 and "payment_assurance" in response.text


def test_the_export_holds_payments_json(client):
    run = run_payments(client, payment_samples.PAYMENTS, payment_samples.REPORT)
    assert run["exceptions_by_code"] == {}
    response = client.post(f"/runs/{run['id']}/export")
    assert response.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
    assert any(name.endswith("payments.json") for name in names) and any(name.endswith("working_paper.xlsx") for name in names)


def test_the_payments_sample_opens_with_one_problem_of_each_kind(client):
    made = client.post("/samples/payment_execution").json()
    assert made["made"] and made["case"]["firm_ref"] == "SAMPLE" and made["case"]["workflow"] == "payment_execution"
    assert made["case"]["consent"]["purposes"] == ["payment_assurance"]
    run = client.get(f"/runs/{made['run_id']}").json()
    assert sorted(run["exceptions_by_code"]) == ["E16", "E24", "E25", "E26", "E27", "E28", "E29", "E30", "E31", "E32"]
    assert client.post("/samples/payment_execution").json()["made"] is False


def test_the_shipped_payments_sample_is_the_test_pack_problem_month():
    shipped = dict(samples.SAMPLES["payment_execution"].files())
    assert shipped == {"approved.csv": payment_samples.PROBLEMS, "bank-report.csv": payment_samples.PROBLEM_REPORT}, (
        "copy testpack/payment_samples.py's PROBLEMS and PROBLEM_REPORT again"
    )
