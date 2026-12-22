"""A firm's CA signs off a rule version once; each later run of the firm's cases records it, earlier runs
keep what they had, and a withdrawn sign-off stays on record."""
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "testpack"))

import make_pack  # noqa: E402
from test_api import CASE, CONSENT, upload  # noqa: E402

from arth_engine.packs.capital_markets.compute import fifo  # noqa: E402
from arth_service.main import create_app  # noqa: E402


@pytest.fixture(scope="module")
def pack(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("pack")
    make_pack.build(out)
    return out


@pytest.fixture
def client(tmp_path) -> TestClient:
    return TestClient(create_app(tmp_path / "data"))


def pnl_fifo() -> dict:
    rule = fifo.rule()
    return {"rule_id": rule["id"], "version": rule["version"], "params_sha256": rule["params_sha256"]}


def clean_case(client, pack, **changes) -> str:
    case_id = client.post("/cases", json=dict(CASE, **changes)).json()["id"]
    assert client.post(f"/cases/{case_id}/consent", json=CONSENT).status_code == 200
    assert upload(client, case_id, pack / "clean").status_code == 200
    return case_id


def awaiting(run: dict) -> dict[str, bool]:
    return {figure["field"]: figure["awaiting_ca_confirmation"] for figure in run["figures"]}


def test_the_catalogue_lists_every_rule_version_the_workflows_apply(client):
    listed = client.get("/rules").json()
    found = {(rule["id"], rule["params_sha256"][:8]): rule["workflows"] for rule in listed}
    assert found[("PNL-FIFO", "af1068a9")] == ["itr3_fno"]
    assert found[("LEDGER-TOTALS", "dc5e0fc3")] == ["funds_ledger"]
    assert found[("MATCH-LEDGER-BANK", "b5a60de2")] == ["ledger_bank"]
    # One version of a rule can hold different parameters for different years, so the hash tells them apart
    assert sorted(rule["applies_from"] for rule in listed if rule["id"] == "FX-SBI-TT") == ["2025-04-01", "2026-04-01"]
    assert all(rule["basis"] and rule["params"] for rule in listed)


def test_a_sign_off_is_recorded_once_for_the_firm_and_each_later_run_records_it(client, pack):
    case_id = clean_case(client, pack)
    before = client.post(f"/cases/{case_id}/runs").json()
    assert awaiting(before)["fo.realised_pnl"] is True
    assert client.get("/firms/FIRM-DEMO/rules").json()["confirmations"] == []

    sent = client.post("/firms/FIRM-DEMO/rule_confirmations",
                       json=dict(pnl_fifo(), confirmed_by="CA-01", note="read the method", reviewed=True))  # fmt: skip
    assert sent.status_code == 200, sent.text
    stored = sent.json()["confirmation"]
    today = date.today().isoformat()  # the service's day, never the caller's
    assert (stored["confirmed_by"], stored["confirmed_on"], stored["note"]) == ("CA-01", today, "read the method")
    shown = {rule["id"]: rule["confirmation"] for rule in client.get("/firms/FIRM-DEMO/rules").json()["rules"]}
    assert shown["PNL-FIFO"]["confirmed_by"] == "CA-01" and shown["TURNOVER-ICAI"] is None

    after = client.post(f"/cases/{case_id}/runs").json()
    assert after["id"] != before["id"]  # a sign-off is an input, so the run is a new one
    assert awaiting(after)["fo.realised_pnl"] is False and awaiting(after)["fo.turnover_trade_basis"] is True
    rules = {rule["id"]: rule for rule in after["rules"]}
    assert rules["PNL-FIFO"]["confirmed_by"] == "CA-01" and rules["TURNOVER-ICAI"]["ca_confirmed"] is False
    evidence = client.get(f"/values/{after['id']}~fo.realised_pnl/evidence").json()
    assert evidence["awaiting_ca_confirmation"] is False and evidence["rule"]["confirmed_on"] == today
    assert awaiting(client.get(f"/runs/{before['id']}").json())["fo.realised_pnl"] is True  # runs never change

    other = clean_case(client, pack, firm_ref="FIRM-OTHER")  # the same files at another firm
    assert awaiting(client.post(f"/cases/{other}/runs").json())["fo.realised_pnl"] is True


def test_a_sign_off_needs_a_review_a_reference_and_a_rule_version_the_engine_applies(client):
    good = dict(pnl_fifo(), confirmed_by="CA-01", reviewed=True)
    refusals = {
        "reviewed": dict(good, reviewed=False),
        "never a name": dict(good, confirmed_by="Asha Verma"),
        "not a rule version this engine applies": dict(good, params_sha256="0" * 64),
        "500 characters": dict(good, note="x" * 501),
    }
    for words, body in refusals.items():
        response = client.post("/firms/FIRM-DEMO/rule_confirmations", json=body)
        assert response.status_code == 422 and words in response.json()["detail"], (words, response.text)
    assert client.get("/firms/FIRM-DEMO/rules").json()["confirmations"] == []

    assert client.post("/firms/FIRM-DEMO/rule_confirmations", json=good).status_code == 200
    second = client.post("/firms/FIRM-DEMO/rule_confirmations", json=dict(good, confirmed_by="CA-02"))
    assert second.status_code == 409 and "already confirmed by CA-01" in second.json()["detail"]


def test_a_withdrawn_sign_off_stays_on_record_and_the_next_run_is_without_it(client, pack):
    case_id = clean_case(client, pack)
    before = client.post(f"/cases/{case_id}/runs").json()["id"]
    sign_off = pnl_fifo()
    client.post("/firms/FIRM-DEMO/rule_confirmations", json=dict(sign_off, confirmed_by="CA-01", reviewed=True))
    confirmed = client.post(f"/cases/{case_id}/runs").json()["id"]

    path = f"/firms/FIRM-DEMO/rule_confirmations/{sign_off['rule_id']}/{sign_off['version']}/{sign_off['params_sha256']}"
    withdrawn = client.delete(path)
    assert withdrawn.status_code == 200
    (entry,) = withdrawn.json()["confirmations"]
    assert entry["confirmed_by"] == "CA-01" and entry["withdrawn_at"] and entry["in_catalogue"] is True
    assert all(rule["confirmation"] is None for rule in withdrawn.json()["rules"])
    assert client.post(f"/cases/{case_id}/runs").json()["id"] == before  # the same inputs again: the same run
    assert client.get(f"/runs/{confirmed}").json()["rules"][0]["confirmed_by"] == "CA-01"  # kept as it was
    assert client.delete(path).status_code == 404

    again = client.post("/firms/FIRM-DEMO/rule_confirmations", json=dict(sign_off, confirmed_by="CA-02", reviewed=True))
    assert again.status_code == 200  # once withdrawn, another CA can sign it off
    history = client.get("/firms/FIRM-DEMO/rules").json()["confirmations"]
    assert [(item["confirmed_by"], bool(item["withdrawn_at"])) for item in history] == [("CA-01", True), ("CA-02", False)]
