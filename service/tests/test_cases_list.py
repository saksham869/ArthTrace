"""Every case in the data folder, for the Cases page: last changed first, with what each holds and what is open."""
import itertools
import json
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "testpack"))

import make_pack  # noqa: E402

from arth_service import store as store_module  # noqa: E402
from arth_service.main import create_app  # noqa: E402

CONSENT = json.loads(json.dumps(make_pack.CONSENT))


def case_body(firm: str, client_ref: str, workflow: str = "itr3_fno") -> dict:
    return {"firm_ref": firm, "case_ref": client_ref, "tax_year": "2025-26", "origin": "synthetic",
            "workflow": workflow}  # fmt: skip


@pytest.fixture
def clock(monkeypatch):
    """The store's clock, one second on at each reading, so the order of changes is the order of the list."""
    seconds = itertools.count()

    def now() -> str:
        second = next(seconds)
        return f"2026-12-24T10:{second // 60:02d}:{second % 60:02d}+00:00"

    monkeypatch.setattr(store_module, "_now", now)


@pytest.fixture
def client(tmp_path) -> TestClient:
    return TestClient(create_app(tmp_path / "data"))


@pytest.fixture(scope="module")
def pack(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("pack")
    make_pack.build(out)
    return out


def tradebooks(pack: Path) -> list:
    names = (make_pack.EQ_FILE, make_pack.FO_FILE)
    return [("files", (name, (pack / "seeded" / name).read_bytes(), "text/csv")) for name in names]


def test_an_empty_data_folder_has_no_cases(client):
    assert client.get("/cases").json() == {"cases": []}


def test_every_case_is_listed_the_one_changed_last_first(client, clock):
    first = client.post("/cases", json=case_body("FIRM-A", "SYN-001")).json()
    second = client.post("/cases", json=case_body("FIRM-A", "SYN-002", "fsi_dividends")).json()
    assert [brief["case_ref"] for brief in client.get("/cases").json()["cases"]] == ["SYN-002", "SYN-001"]
    assert client.post(f"/cases/{first['id']}/consent", json=CONSENT).status_code == 200  # the first changes last
    cases = client.get("/cases").json()["cases"]
    assert [brief["id"] for brief in cases] == [first["id"], second["id"]]
    brief = cases[0]
    assert brief["created_at"] < brief["updated_at"] and brief["consent"] is True
    assert {key: brief[key] for key in ("firm_ref", "tax_year", "workflow", "origin", "documents", "runs")} == {
        "firm_ref": "FIRM-A", "tax_year": "2025-26", "workflow": "itr3_fno", "origin": "synthetic",
        "documents": 0, "runs": 0,
    }  # fmt: skip
    assert cases[1]["workflow"] == "fsi_dividends" and cases[1]["consent"] is False
    assert brief["latest_run"] is None and brief["exceptions"] is None and brief["open_exceptions"] is None


def test_a_case_lists_its_latest_run_and_the_exceptions_still_open(client, pack):
    case_id = client.post("/cases", json=case_body("FIRM-A", "SYN-001")).json()["id"]
    client.post(f"/cases/{case_id}/consent", json=CONSENT)
    files = tradebooks(pack)
    assert client.post(f"/cases/{case_id}/documents", files=files).status_code == 200
    first = client.post(f"/cases/{case_id}/runs").json()
    (brief,) = client.get("/cases").json()["cases"]
    assert (brief["documents"], brief["runs"], brief["latest_run"]) == (2, 1, first["id"])
    assert (brief["exceptions"], brief["open_exceptions"]) == (1, 1)  # the duplicate row, with no decision yet
    (duplicate,) = client.get(f"/runs/{first['id']}/exceptions").json()["exceptions"]
    decision = {"decision": "accepted", "reviewer_ref": "CA-1"}
    second = client.post(f"/exceptions/{duplicate['id']}/decisions", json=decision)
    (brief,) = client.get("/cases").json()["cases"]
    assert (brief["runs"], brief["latest_run"]) == (2, second.json()["run"]["id"])
    assert (brief["exceptions"], brief["open_exceptions"]) == (1, 0)  # decided in the latest run, so none open


def test_one_firms_cases(client):
    client.post("/cases", json=case_body("FIRM-A", "SYN-001"))
    client.post("/cases", json=case_body("FIRM-B", "SYN-001"))
    kept = client.get("/cases", params={"firm": "FIRM-B"}).json()["cases"]
    assert [brief["firm_ref"] for brief in kept] == ["FIRM-B"]
    assert len(client.get("/cases").json()["cases"]) == 2


def test_a_case_made_before_its_times_were_kept_shows_when_its_file_changed(client, tmp_path):
    case_id = client.post("/cases", json=case_body("FIRM-A", "SYN-001")).json()["id"]
    path = tmp_path / "data" / "cases" / case_id / "case.json"
    older = json.loads(path.read_text(encoding="utf-8"))
    del older["created_at"], older["updated_at"]
    path.write_text(json.dumps(older), encoding="utf-8")
    (brief,) = client.get("/cases").json()["cases"]
    assert brief["created_at"] is None
    assert brief["updated_at"].startswith("20") and brief["updated_at"].endswith("+00:00")


def test_a_case_whose_latest_run_is_missing_is_still_listed(client, pack, tmp_path):
    case_id = client.post("/cases", json=case_body("FIRM-A", "SYN-001")).json()["id"]
    client.post(f"/cases/{case_id}/consent", json=CONSENT)
    files = tradebooks(pack)
    client.post(f"/cases/{case_id}/documents", files=files)
    run_id = client.post(f"/cases/{case_id}/runs").json()["id"]
    shutil.rmtree(tmp_path / "data" / "runs" / run_id)
    (brief,) = client.get("/cases").json()["cases"]
    assert brief["id"] == case_id and brief["runs"] == 1 and brief["latest_run"] is None and brief["exceptions"] is None
