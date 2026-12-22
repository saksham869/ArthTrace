"""The service end to end, on the test pack: case, consent, upload, run, evidence, decision, export."""
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "testpack"))

import make_pack  # noqa: E402

from arth_service import store as store_module  # noqa: E402
from arth_service.main import create_app  # noqa: E402

CONSENT = json.loads(json.dumps(make_pack.CONSENT))
CASE = {"firm_ref": "FIRM-DEMO", "case_ref": "SYN-001", "tax_year": "2025-26", "origin": "synthetic"}


@pytest.fixture(scope="module")
def pack(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("pack")
    make_pack.build(out)
    return out


@pytest.fixture
def client(tmp_path) -> TestClient:
    return TestClient(create_app(tmp_path / "data"))


def upload(client, case_id, folder: Path):
    files = [("files", (name, (folder / name).read_bytes(), "text/csv")) for name in (make_pack.EQ_FILE, make_pack.FO_FILE)]
    return client.post(f"/cases/{case_id}/documents", files=files)


def seeded_case(client, pack) -> str:
    case_id = client.post("/cases", json=CASE).json()["id"]
    assert client.post(f"/cases/{case_id}/consent", json=CONSENT).status_code == 200
    assert upload(client, case_id, pack / "seeded").status_code == 200
    return case_id


def test_a_run_without_consent_is_refused(client, pack):
    case_id = client.post("/cases", json=CASE).json()["id"]
    upload(client, case_id, pack / "clean")
    response = client.post(f"/cases/{case_id}/runs")
    assert response.status_code == 409 and "consent" in response.json()["detail"]


def test_a_pan_as_client_reference_is_refused(client):
    response = client.post("/cases", json=dict(CASE, case_ref="ABCDE1234F"))
    assert response.status_code == 422 and "PAN" in response.json()["detail"]


def test_the_same_file_twice_is_refused(client, pack):
    case_id = client.post("/cases", json=CASE).json()["id"]
    upload(client, case_id, pack / "clean")
    response = upload(client, case_id, pack / "clean")
    assert response.status_code == 409


def test_a_run_reports_counts_figures_and_labels(client, pack):
    case_id = seeded_case(client, pack)
    run = client.post(f"/cases/{case_id}/runs").json()
    assert run["origin"] == "synthetic" and run["status"] == "finished"
    assert run["exceptions_by_code"] == {"E4": 1}
    assert run["counts"]["trades_counted"] == run["counts"]["trades"] - 1
    expected = json.loads((pack / "seeded" / "expected.json").read_text())["pnl"]
    figures = {figure["field"]: figure for figure in run["figures"]}
    assert float(figures["fo.realised_pnl"]["amount"]) == float(expected["fo"]["realised_pnl"])
    assert all(figure["awaiting_ca_confirmation"] for figure in run["figures"])
    assert client.get(f"/runs/{run['id']}").json() == run
    assert client.post(f"/cases/{case_id}/runs").json()["id"] == run["id"]  # same inputs, same run


def test_two_clicks_from_a_figure_to_the_source_rows(client, pack):
    run = client.post(f"/cases/{seeded_case(client, pack)}/runs").json()
    figure = next(f for f in run["figures"] if f["field"] == "equity_delivery.short_term_gain")
    first = client.get(f"/values/{figure['id']}/evidence").json()
    assert first["rule"]["id"] == "PNL-FIFO" and first["awaiting_ca_confirmation"] is True
    assert sum(float(match["pnl"]) for match in first["matches"]) == pytest.approx(float(figure["amount"]))
    second = client.get(f"/values/{first['next'][0]}/evidence").json()
    sides = {item["trade"]["side"] for item in second["trades"]}
    assert sides == {"BUY", "SELL"}
    for item in second["trades"]:
        assert item["source"]["file"].startswith("tradebook-") and item["source"]["row"] >= 2
        assert item["source"]["cells"]["trade_id"] == item["trade"]["trade_id"]


def test_a_decision_is_an_input_and_starts_a_new_run(client, pack):
    case_id = seeded_case(client, pack)
    first = client.post(f"/cases/{case_id}/runs").json()
    (duplicate,) = client.get(f"/runs/{first['id']}/exceptions").json()["exceptions"]
    assert duplicate["status"] == "open"
    response = client.post(f"/exceptions/{duplicate['id']}/decisions", json={"decision": "accepted", "reviewer_ref": "CA-1"})
    second = response.json()["run"]
    assert second["id"] != first["id"] and second["manifest_sha256"] != first["manifest_sha256"]
    (decided,) = client.get(f"/runs/{second['id']}/exceptions").json()["exceptions"]
    assert decided["status"] == "accepted"
    assert client.get(f"/runs/{first['id']}/exceptions").json()["exceptions"][0]["status"] == "open"  # runs never change


def two_cases_with_the_same_files(client, pack) -> tuple[dict, dict]:
    """Two clients' cases holding byte-identical tradebooks: their runs raise exceptions with the same ids."""
    runs = []
    for case_ref in ("SYN-001", "SYN-002"):
        case_id = client.post("/cases", json=dict(CASE, case_ref=case_ref)).json()["id"]
        assert client.post(f"/cases/{case_id}/consent", json=CONSENT).status_code == 200
        assert upload(client, case_id, pack / "seeded").status_code == 200
        runs.append(client.post(f"/cases/{case_id}/runs").json())
    return runs[0], runs[1]


def test_a_decision_goes_to_the_case_of_the_run_it_was_made_on(client, pack):
    first, second = two_cases_with_the_same_files(client, pack)
    assert first["case_id"] != second["case_id"]
    (left,) = client.get(f"/runs/{first['id']}/exceptions").json()["exceptions"]
    (right,) = client.get(f"/runs/{second['id']}/exceptions").json()["exceptions"]
    assert left["id"] == right["id"]  # the same records, the same exception id
    decided = client.post(
        f"/runs/{second['id']}/exceptions/{right['id']}/decisions", json={"decision": "accepted", "reviewer_ref": "CA-1"}
    )
    assert decided.status_code == 200
    new = decided.json()["run"]
    assert new["case_id"] == second["case_id"] and new["id"] not in (first["id"], second["id"])
    assert [item["exception_id"] for item in client.get(f"/cases/{second['case_id']}").json()["decisions"]] == [right["id"]]
    assert client.get(f"/cases/{first['case_id']}").json()["decisions"] == []  # the other client's case is untouched
    assert client.get(f"/cases/{first['case_id']}").json()["runs"] == [first["id"]]


def test_a_decision_by_exception_id_alone_is_refused_when_two_cases_share_it(client, pack):
    first, second = two_cases_with_the_same_files(client, pack)
    (shared,) = client.get(f"/runs/{first['id']}/exceptions").json()["exceptions"]
    response = client.post(f"/exceptions/{shared['id']}/decisions", json={"decision": "accepted", "reviewer_ref": "CA-1"})
    assert response.status_code == 409
    assert "2 cases" in response.json()["detail"] and "nothing was recorded" in response.json()["detail"]
    for run in (first, second):
        assert client.get(f"/cases/{run['case_id']}").json()["decisions"] == []


def test_a_decision_on_a_run_names_an_exception_of_that_run(client, pack):
    run = client.post(f"/cases/{seeded_case(client, pack)}/runs").json()
    noted = {"decision": "noted", "reviewer_ref": "CA-1"}
    missing = client.post(f"/runs/{run['id']}/exceptions/{'0' * 64}/decisions", json=noted)
    assert missing.status_code == 404 and run["id"] in missing.json()["detail"]
    unknown = client.post(f"/runs/{'0' * 16}/exceptions/{'0' * 64}/decisions", json=noted)
    assert unknown.status_code == 404


def test_the_evidence_pack_holds_the_paper_and_the_manifest(client, pack):
    run = client.post(f"/cases/{seeded_case(client, pack)}/runs").json()
    response = client.post(f"/runs/{run['id']}/export")
    assert response.status_code == 200
    names = set(zipfile.ZipFile(io.BytesIO(response.content)).namelist())
    assert {"working_paper.xlsx", "manifest.json", "manifest.sha256"} <= names


def test_the_data_folder_must_be_outside_the_repository(monkeypatch):
    monkeypatch.setenv(store_module.DATA_ENV, str(REPO / "inside"))
    with pytest.raises(RuntimeError):
        store_module.data_dir()


def test_a_file_the_engine_cannot_read_is_refused_at_upload_and_nothing_is_added(client, pack):
    case_id = client.post("/cases", json=CASE).json()["id"]
    files = [
        ("files", ("tradebook-EQ-2025-26.csv", (pack / "seeded" / make_pack.EQ_FILE).read_bytes(), "text/csv")),
        ("files", ("expected.json", (pack / "seeded" / "expected.json").read_bytes(), "application/json")),
    ]
    response = client.post(f"/cases/{case_id}/documents", files=files)
    assert response.status_code == 422 and "expected.json" in response.json()["detail"]
    assert client.get(f"/cases/{case_id}").json()["documents"] == []


def test_a_file_can_be_taken_out_of_a_case(client, pack):
    case_id = client.post("/cases", json=CASE).json()["id"]
    upload(client, case_id, pack / "clean")
    case = client.delete(f"/cases/{case_id}/documents/{make_pack.EQ_FILE}").json()
    assert [document["name"] for document in case["documents"]] == [make_pack.FO_FILE]
    assert client.delete(f"/cases/{case_id}/documents/{make_pack.EQ_FILE}").status_code == 404
