"""Deleting a case (DELETE /cases/{id}?confirm=): its files, readings and every run made of it go, once the
request names its client reference; a file another program holds open stops it with nothing changed; a delete
stopped part way is finished at the next start; and a backup made after holds nothing of it."""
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


@pytest.fixture(scope="module")
def pack(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("pack")
    make_pack.build(out)
    return out


@pytest.fixture
def data(tmp_path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def client(data) -> TestClient:
    return TestClient(create_app(data))


def run_case(client: TestClient, pack: Path, client_ref: str) -> tuple[str, str]:
    """A case with the test pack's two tradebooks, consent and one run: its id and its run's."""
    body = {"firm_ref": "FIRM-001", "case_ref": client_ref, "tax_year": "2025-26", "origin": "synthetic"}
    case_id = client.post("/cases", json=body).json()["id"]
    client.post(f"/cases/{case_id}/consent", json=CONSENT)
    names = (make_pack.EQ_FILE, make_pack.FO_FILE)
    files = [("files", (name, (pack / "seeded" / name).read_bytes(), "text/csv")) for name in names]
    assert client.post(f"/cases/{case_id}/documents", files=files).status_code == 200
    run = client.post(f"/cases/{case_id}/runs")
    assert run.status_code == 200
    return case_id, run.json()["id"]


def hidden(data: Path) -> list[str]:
    return sorted(path.name for top in ("cases", "runs") for path in (data / top).glob(".*"))


def test_a_case_is_deleted_with_its_files_and_every_run_once_its_client_reference_is_named(client, data, pack):
    gone, gone_run = run_case(client, pack, "SYN-101")
    kept, kept_run = run_case(client, pack, "SYN-102")
    client.put("/settings", json={"firm_ref": "FIRM-001"})
    answer = client.delete(f"/cases/{gone}", params={"confirm": " SYN-101 "})
    assert answer.status_code == 200
    assert answer.json() == {"deleted": gone, "firm_ref": "FIRM-001", "case_ref": "SYN-101", "tax_year": "2025-26",
                             "documents": 2, "runs": 1}  # fmt: skip
    assert client.get(f"/cases/{gone}").status_code == 404 and client.get(f"/runs/{gone_run}").status_code == 404
    assert not (data / "cases" / gone).exists() and not (data / "runs" / gone_run).exists() and hidden(data) == []
    assert [brief["id"] for brief in client.get("/cases").json()["cases"]] == [kept]  # the other case is as it was
    assert client.get(f"/runs/{kept_run}").status_code == 200
    assert len(client.get(f"/cases/{kept}").json()["documents"]) == 2
    assert client.get("/settings").json()["firm_ref"] == "FIRM-001"
    assert client.get("/about").json()["counts"] == {"cases": 1, "runs": 1, "firms": 0}


def test_without_its_client_reference_a_case_stays(client, data):
    body = {"firm_ref": "FIRM-001", "case_ref": "SYN-101", "tax_year": "2025-26", "origin": "synthetic"}
    case_id = client.post("/cases", json=body).json()["id"]
    for confirm in ({}, {"confirm": ""}, {"confirm": "SYN-10"}, {"confirm": "syn-101"}):
        refused = client.delete(f"/cases/{case_id}", params=confirm)
        assert refused.status_code == 422, confirm
        assert refused.json()["detail"] == "to delete case SYN-101, confirm it with its client reference"
    assert client.get(f"/cases/{case_id}").status_code == 200
    assert client.delete("/cases/0123456789abcdef", params={"confirm": "SYN-101"}).status_code == 404


def test_a_file_held_open_stops_the_delete_and_nothing_goes(client, data, pack, monkeypatch):
    case_id, run_id = run_case(client, pack, "SYN-101")
    real = store_module._rename

    def held(source: Path, target: Path, *args, **kwargs) -> None:
        if source.name == case_id:  # a document open in a PDF viewer on Windows: its folder cannot move
            raise PermissionError("the process cannot access the file because it is being used by another process")
        real(source, target, *args, **kwargs)

    monkeypatch.setattr(store_module, "_rename", held)
    refused = client.delete(f"/cases/{case_id}", params={"confirm": "SYN-101"})
    assert refused.status_code == 409
    assert refused.json()["detail"] == (
        "case SYN-101 was not deleted: one of its files is open in another program, such as a working paper in Excel. "
        "Close it, then delete the case again")
    assert (data / "runs" / run_id / "manifest.json").is_file() and hidden(data) == []  # the run was put back
    assert client.get(f"/cases/{case_id}").json()["runs"] == [run_id]
    monkeypatch.setattr(store_module, "_rename", real)
    assert client.delete(f"/cases/{case_id}", params={"confirm": "SYN-101"}).status_code == 200


def test_a_brief_hold_is_waited_out(tmp_path, monkeypatch):
    source, target = tmp_path / "folder", tmp_path / "moved"
    source.mkdir()
    tries = []
    real = store_module.os.replace

    def briefly_held(old, new):
        tries.append(old)
        if len(tries) < 3:  # an antivirus scan holds it for a moment
            raise PermissionError("held")
        real(old, new)

    monkeypatch.setattr(store_module.os, "replace", briefly_held)
    monkeypatch.setattr(store_module.time, "sleep", lambda seconds: None)
    store_module._rename(source, target)
    assert len(tries) == 3 and target.is_dir() and not source.exists()


def test_a_delete_stopped_part_way_is_finished_at_the_next_start(data):
    TestClient(create_app(data))
    for top in ("cases", "runs"):
        left = data / top / ".deleting-0123456789abcdef-1a2b3c4d"
        (left / "documents").mkdir(parents=True)
        (left / "documents" / "statement.csv").write_text("left behind")
    TestClient(create_app(data))  # the program started again
    assert hidden(data) == []


def test_a_backup_made_after_holds_nothing_of_a_deleted_case_which_can_be_made_again(client, data, pack):
    case_id, run_id = run_case(client, pack, "SYN-101")
    assert client.delete(f"/cases/{case_id}", params={"confirm": "SYN-101"}).status_code == 200
    with zipfile.ZipFile(io.BytesIO(client.get("/backup").content)) as backup:
        names = backup.namelist()
    assert not [name for name in names if case_id in name or run_id in name]
    body = {"firm_ref": "FIRM-001", "case_ref": "SYN-101", "tax_year": "2025-26", "origin": "synthetic"}
    again = client.post("/cases", json=body).json()
    assert again["id"] == case_id and again["documents"] == [] and again["runs"] == []
