"""A firm's maps of its own payment files: a CA tries and records a map of the ERP's payment run export and of
the bank's payment status report, and the firm's uploads and runs read them from then on, with the same checks
and figures as ArthTrace's two payment templates. Example ERP and Example Bank are made up for the test pack
(testpack/payment_samples.py), as is every file here."""
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "testpack"))

import payment_samples  # noqa: E402

from arth_service.main import create_app  # noqa: E402

FIRM = "FIRM-DEMO"
CONSENT = {key: payment_samples.CASE["consent"][key] for key in ("notice_version", "purposes", "data_categories",
                                                                 "given_at", "channel")}  # fmt: skip


def draft(found: dict) -> dict:
    return {key: value for key, value in found.items() if not key.startswith("confirmed")}


@pytest.fixture
def client(tmp_path) -> TestClient:
    return TestClient(create_app(tmp_path / "data"))


def new_case(client, case_ref: str) -> str:
    body = {"firm_ref": FIRM, "case_ref": case_ref, "tax_year": "2025-26", "origin": "synthetic",
            "workflow": "payment_execution"}  # fmt: skip
    case_id = client.post("/cases", json=body).json()["id"]
    assert client.post(f"/cases/{case_id}/consent", json=CONSENT).status_code == 200
    return case_id


def upload(client, case_id: str, name: str, blob: bytes):
    return client.post(f"/cases/{case_id}/documents", files=[("files", (name, blob, "text/csv"))])


def tried(client, found: dict, name: str, blob: bytes) -> dict:
    response = client.post(f"/firms/{FIRM}/maps/check", files={"file": (name, blob, "text/csv")},
                           data={"map": json.dumps(draft(found))})  # fmt: skip
    assert response.status_code == 200, response.text
    return response.json()


def test_the_workflow_lists_both_kinds_a_ca_can_map(client):
    listed = {item["id"]: item for item in client.get("/workflows").json()}
    assert listed["payment_execution"]["maps"] == ["company.approved_payments", "bank.payment_report"]
    kinds = {kind["kind"]: kind for kind in client.get(f"/firms/{FIRM}/maps").json()["kinds"]}
    assert kinds["bank.payment_report"]["workflows"] == ["payment_execution"]
    assert kinds["company.approved_payments"]["fields"].startswith("payment_id, beneficiary, beneficiary_account")


def test_a_tried_map_shows_what_it_reads_before_anyone_confirms_it(client):
    erp = tried(client, payment_samples.ERP_MAP, "erp.csv", payment_samples.ERP_EXPORT)
    assert (erp["fits"], erp["count"], erp["header_row"], erp["end_row"], erp["approved_total"]) == (True, 8, 4, 13, "200950.00")
    assert erp["names_preparer"] is True and erp["lines"][0]["payment_id"] == "P-2603-001"
    bank = tried(client, payment_samples.BANK_MAP, "bank.csv", payment_samples.BANK_DOWNLOAD)
    assert bank["paid"] == {"count": 7, "amount": "149750.00"} and bank["with_payment_id"] == 7
    assert bank["summary"] == "8 lines in INR: 7 paid for 149750.00, 1 rejected for 35400.00; 7 give a payment id"
    unknown = payment_samples.BANK_DOWNLOAD.replace(b"8260.00,17-Mar-2026,SUCCESS", b"8260.00,17-Mar-2026,ON HOLD")
    refused = tried(client, payment_samples.BANK_MAP, "bank.csv", unknown)
    assert refused["fits"] is True and "'ON HOLD' is not one of the map's types" in refused["refused"]
    other = tried(client, payment_samples.BANK_MAP, "erp.csv", payment_samples.ERP_EXPORT)
    assert other["fits"] is False and "is not in the file's first 30 rows" in other["said"]


def test_a_map_its_kind_cannot_read_is_refused_when_recorded(client):
    wrong = dict(draft(payment_samples.BANK_MAP), types={"SUCCESS": "done"})
    response = client.post(f"/firms/{FIRM}/maps", json={"map": wrong, "confirmed_by": "CA-01"})
    assert response.status_code == 422 and "paid, rejected or returned" in response.json()["detail"]


def test_recorded_maps_let_the_firm_upload_and_run_its_own_files(client):
    case_id = new_case(client, "SYN-PAY-MAP")
    assert upload(client, case_id, "erp.csv", payment_samples.ERP_EXPORT).status_code == 422  # no map yet
    for found in (payment_samples.ERP_MAP, payment_samples.BANK_MAP):
        recorded = client.post(f"/firms/{FIRM}/maps", json={"map": draft(found), "confirmed_by": "CA-01"})
        assert recorded.status_code == 200, recorded.text
    assert upload(client, case_id, "erp.csv", payment_samples.ERP_EXPORT).status_code == 200
    assert upload(client, case_id, "bank.csv", payment_samples.BANK_DOWNLOAD).status_code == 200
    run = client.post(f"/cases/{case_id}/runs").json()
    assert run["counts"]["approved"] == 8 and run["counts"]["bank_lines"] == 8 and run["counts"]["findings"] == 0
    assert sorted(used["id"] for used in run["maps"]) == ["example-bank-payment-status", "example-erp-payment-runs"]
    template = new_case(client, "SYN-PAY-001")
    upload(client, template, "approved.csv", payment_samples.PAYMENTS)
    upload(client, template, "bank-report.csv", payment_samples.REPORT)
    same = client.post(f"/cases/{template}/runs").json()
    figures = lambda found: [(item["field"], item["amount"], item["entries"]) for item in found["figures"]]  # noqa: E731
    assert figures(run) == figures(same)
    paid = next(item for item in run["figures"] if item["field"] == "payments.flow.paid")
    listed = client.get(f"/values/{paid['id']}/evidence").json()
    place = listed["lines"][0]["place"]
    assert (place["file"], place["row"]) == ("bank.csv", 5)  # the bank's own file and row, under its preamble
