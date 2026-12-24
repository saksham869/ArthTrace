"""First start: the firm's reference, saved once in the data folder, and the sample case a firm can open first."""
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "testpack"))

import make_pack  # noqa: E402

from arth_service import samples  # noqa: E402
from arth_service.main import create_app  # noqa: E402


@pytest.fixture
def data(tmp_path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def client(data) -> TestClient:
    return TestClient(create_app(data))


def test_a_new_data_folder_has_no_firm_reference_yet(client, data):
    assert client.get("/settings").json() == {"firm_ref": None, "data_dir": str(data.resolve())}


def test_the_firm_reference_is_kept_in_the_data_folder_after_a_restart(client, data):
    response = client.put("/settings", json={"firm_ref": "  FIRM-001 "})
    assert response.status_code == 200 and response.json()["firm_ref"] == "FIRM-001"
    assert json.loads((data / "settings.json").read_text(encoding="utf-8")) == {"firm_ref": "FIRM-001"}
    again = TestClient(create_app(data))  # the program started again on the same folder
    assert again.get("/settings").json()["firm_ref"] == "FIRM-001"
    assert again.put("/settings", json={"firm_ref": "FIRM.002_B"}).json()["firm_ref"] == "FIRM.002_B"


@pytest.mark.parametrize(
    ("value", "why"),
    [
        ("", "missing"),
        ("   ", "missing"),
        ("F", "2 to 40"),
        ("F" * 41, "2 to 40"),
        ("Rahul Mehta", "2 to 40"),  # a space: a person's name is never a firm's reference
        ("-FIRM", "starting with a letter or digit"),
        ("FIRM/01", "letters, digits"),
        ("ABCDE1234F", "looks like a PAN"),
        ("sample", "sample cases"),
    ],
)
def test_a_firm_reference_that_is_not_a_short_code_is_refused_and_not_kept(client, data, value, why):
    response = client.put("/settings", json={"firm_ref": value})
    assert response.status_code == 422 and why in response.json()["detail"]
    assert client.get("/settings").json()["firm_ref"] is None
    assert not (data / "settings.json").exists()


def test_the_sample_case_is_made_and_run_under_its_own_firm(client):
    client.put("/settings", json={"firm_ref": "FIRM-001"})
    response = client.post("/samples/itr3_fno")
    assert response.status_code == 200
    body = response.json()
    case, run_id = body["case"], body["run_id"]
    assert body["made"] is True
    assert (case["firm_ref"], case["case_ref"], case["tax_year"]) == ("SAMPLE", "SAMPLE-FNO", "2025-26")
    assert case["origin"] == "synthetic" and case["workflow"] == "itr3_fno"
    assert case["consent"]["purposes"] == ["tax_working_paper"] and case["consent"]["notice_version"] == "synthetic-v1"
    assert sorted(document["name"] for document in case["documents"]) == [make_pack.EQ_FILE, make_pack.FO_FILE]
    assert case["latest_run"] == run_id and case["runs"] == [run_id]
    run = client.get(f"/runs/{run_id}").json()
    assert run["origin"] == "synthetic" and run["counts"]["documents"] == 2
    assert run["exceptions_by_code"].get("E4") == 1  # the duplicate row the test pack planted
    assert client.get("/settings").json()["firm_ref"] == "FIRM-001"  # the firm's own reference is untouched


def test_asking_for_the_sample_again_opens_the_same_case_as_it_stands(client):
    first = client.post("/samples/itr3_fno").json()
    again = client.post("/samples/itr3_fno").json()
    assert again["made"] is False and again["run_id"] == first["run_id"]
    assert again["case"]["id"] == first["case"]["id"] and len(again["case"]["documents"]) == 2


def test_a_sample_left_half_made_is_finished(client, data):
    case_id = client.post("/cases", json={"firm_ref": "SAMPLE", "case_ref": "SAMPLE-FNO", "tax_year": "2025-26",
                                          "origin": "synthetic"}).json()["id"]  # fmt: skip
    files = [("files", (make_pack.EQ_FILE, samples.SAMPLES["itr3_fno"].files()[0][1], "text/csv"))]
    assert client.post(f"/cases/{case_id}/documents", files=files).status_code == 200  # stopped after one file
    body = client.post("/samples/itr3_fno").json()
    assert body["made"] is True and body["case"]["id"] == case_id and len(body["case"]["documents"]) == 2
    assert client.get(f"/runs/{body['run_id']}").status_code == 200


def test_a_workflow_with_no_sample_says_which_have_one(client):
    response = client.post("/samples/fsi_dividends")
    assert response.status_code == 404 and "itr3_fno" in response.json()["detail"]


def test_the_shipped_sample_is_the_test_pack_seeded_case(tmp_path):
    make_pack.build(tmp_path / "pack")
    seeded = tmp_path / "pack" / "seeded"
    shipped = dict(samples.SAMPLES["itr3_fno"].files())
    assert sorted(shipped) == [make_pack.EQ_FILE, make_pack.FO_FILE]
    for name, blob in shipped.items():
        assert blob == (seeded / name).read_bytes(), f"{name} differs: copy testpack/out/seeded/{name} again"


def test_the_service_says_whether_scans_can_be_read_here_and_how_to_install_tesseract(client, monkeypatch):
    from arth_engine.kernel import scans

    monkeypatch.setattr(scans, "find_tesseract", lambda: None)
    status = client.get("/ocr").json()
    assert status["available"] is False and status["tesseract"] is None
    assert "not installed" in status["problem"] and status["install"] == scans.how_to_install()
    monkeypatch.undo()
    status = client.get("/ocr").json()
    keys = {"available", "tesseract", "engine", "language", "languages", "problem", "install", "installer"}
    assert set(status) >= keys
    assert status["available"] is (status["problem"] is None)
