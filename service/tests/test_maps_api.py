"""A firm's maps of statement layouts no adapter reads: a CA records one, the firm's uploads and runs read
files in that layout from then on, and every version is kept. The bank is Example Bank, made up for the
test pack (testpack/bank_samples.py), as is every file here."""
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "testpack"))

import bank_samples  # noqa: E402
import ledger_samples  # noqa: E402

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
    (kind,) = listed["kinds"]
    assert (kind["kind"], kind["workflows"]) == ("bank.statement", ["ledger_bank"])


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
        "row": 9, "posted": "2025-04-03", "narration": "Card purchase, Sample Grocers (made up)", "reference": "",
        "debit": "2350.40", "credit": "0.00", "balance": "202649.60", "currency": "INR",
    }  # fmt: skip
    other = check(bank_samples.BANK).json()
    assert other["fits"] is False and "its header row (Txn Date, Value Date" in other["said"]
    broken = check(bank_samples.EXAMPLE.decode().replace('"2,350.40"', '"2,3,50.40"', 1).encode()).json()
    assert "row 9, column Debit: '2,3,50.40' is not a number written 1,23,456.78" in broken["refused"]
    wrong = check(bank_samples.EXAMPLE, dict(DRAFT, dates="D/M/Y"))
    assert wrong.status_code == 422 and "a map's dates are one of" in wrong.json()["detail"]
    assert client.get(f"/firms/{FIRM}/maps").json()["history"] == []  # trying a map records nothing
