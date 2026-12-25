"""A firm's map of a payment gateway's own settlement report: a CA tries and records it, and the firm's uploads
and runs read the gateway's export from then on, with the same checks and figures as ArthTrace's settlement
report template. Example Gateway and Sample Store are made up for the test pack
(testpack/settlement_samples.py), as is every file here."""
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "testpack"))

import settlement_samples  # noqa: E402

from arth_service.main import create_app  # noqa: E402

FIRM = "FIRM-DEMO"
CONSENT = {key: settlement_samples.CASE["consent"][key] for key in ("notice_version", "purposes", "data_categories",
                                                                    "given_at", "channel")}  # fmt: skip


def draft(found: dict) -> dict:
    return {key: value for key, value in found.items() if not key.startswith("confirmed")}


@pytest.fixture
def client(tmp_path) -> TestClient:
    return TestClient(create_app(tmp_path / "data"))


def new_case(client, case_ref: str) -> str:
    body = {"firm_ref": FIRM, "case_ref": case_ref, "tax_year": "2025-26", "origin": "synthetic",
            "workflow": "settlement_bank"}  # fmt: skip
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


def test_the_workflow_lists_the_settlement_report_as_a_kind_a_ca_can_map(client):
    listed = {item["id"]: item for item in client.get("/workflows").json()}
    assert listed["settlement_bank"]["maps"] == ["gateway.settlement_report", "bank.statement"]
    kinds = {kind["kind"]: kind for kind in client.get(f"/firms/{FIRM}/maps").json()["kinds"]}
    assert kinds["gateway.settlement_report"]["workflows"] == ["settlement_bank"]
    assert kinds["gateway.settlement_report"]["fields"].startswith("entity_id, created_on, amount, fee, settlement_id")


def test_a_tried_map_shows_what_it_reads_before_anyone_confirms_it(client):
    gateway = tried(client, settlement_samples.GATEWAY_MAP, "gateway.csv", settlement_samples.GATEWAY_EXPORT)
    assert (gateway["fits"], gateway["count"], gateway["header_row"], gateway["end_row"]) == (True, 17, 4, 22)
    assert (gateway["settlements"], gateway["with_utr"], gateway["settled_net"]) == (4, 4, "24320.96")
    assert gateway["not_settled"] == {"count": 1, "amount": "3999.00"} and gateway["chargeback"]["count"] == 1
    assert gateway["lines"][7]["net"] == "-799.00" and gateway["lines"][7]["type"] == "refund"
    assert gateway["summary"].endswith("4 settlements paying 24320.96 net, and 1 line not settled yet")
    unknown = settlement_samples.GATEWAY_EXPORT.replace(b"pay_EX0005,Sale,", b"pay_EX0005,Payout,")
    refused = tried(client, settlement_samples.GATEWAY_MAP, "gateway.csv", unknown)
    assert refused["fits"] is True and "'Payout' is not one of the map's types" in refused["refused"]
    other = tried(client, settlement_samples.GATEWAY_MAP, "bank.csv", settlement_samples.BANK)
    assert other["fits"] is False and "is not in the file's first 30 rows" in other["said"]


def test_a_map_its_kind_cannot_read_is_refused_when_recorded(client):
    wrong = dict(draft(settlement_samples.GATEWAY_MAP), types={"Sale": "sale"})
    response = client.post(f"/firms/{FIRM}/maps", json={"map": wrong, "confirmed_by": "CA-01"})
    assert response.status_code == 422 and "payment, refund, chargeback or adjustment" in response.json()["detail"]


def test_a_recorded_map_lets_the_firm_upload_and_run_the_gateways_own_report(client):
    case_id = new_case(client, "SYN-SETTLE-MAP")
    assert upload(client, case_id, "gateway.csv", settlement_samples.GATEWAY_EXPORT).status_code == 422  # no map yet
    recorded = client.post(f"/firms/{FIRM}/maps", json={"map": draft(settlement_samples.GATEWAY_MAP), "confirmed_by": "CA-01"})
    assert recorded.status_code == 200, recorded.text
    assert upload(client, case_id, "gateway.csv", settlement_samples.GATEWAY_EXPORT).status_code == 200
    assert upload(client, case_id, "bank.csv", settlement_samples.BANK).status_code == 200
    run = client.post(f"/cases/{case_id}/runs").json()
    assert (run["counts"]["report_lines"], run["counts"]["settlements"], run["counts"]["findings"]) == (17, 4, 0)
    assert [used["id"] for used in run["maps"]] == ["example-gateway-settlements"]
    template = new_case(client, "SYN-SETTLE-001")
    upload(client, template, "settlements.csv", settlement_samples.REPORT)
    upload(client, template, "bank.csv", settlement_samples.BANK)
    same = client.post(f"/cases/{template}/runs").json()
    figures = lambda found: [(item["field"], item["amount"], item["entries"]) for item in found["figures"]]  # noqa: E731
    assert figures(run) == figures(same)
    payments = next(item for item in run["figures"] if item["field"] == "settlements.flow.payments")
    listed = client.get(f"/values/{payments['id']}/evidence").json()
    place = listed["lines"][0]["place"]
    assert (place["file"], place["row"]) == ("gateway.csv", 5)  # the gateway's own file and row, under its heading
