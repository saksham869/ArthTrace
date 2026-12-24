"""Backups of a data folder, and restoring one onto another computer's: every file checked, nothing here changed."""
import io
import json
import re
import sys
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "testpack"))

import make_pack  # noqa: E402

from arth_service import backups  # noqa: E402
from arth_service.main import create_app  # noqa: E402

CONSENT = json.loads(json.dumps(make_pack.CONSENT))
CASE = {"firm_ref": "FIRM-001", "case_ref": "SYN-001", "tax_year": "2025-26", "origin": "synthetic"}


def computer(tmp_path: Path, name: str) -> tuple[TestClient, Path]:
    data = tmp_path / name
    return TestClient(create_app(data)), data


def files_in(data: Path) -> dict[str, bytes]:
    return {path.relative_to(data).as_posix(): path.read_bytes() for path in data.rglob("*") if path.is_file()}


def backup_of(client: TestClient) -> bytes:
    response = client.get("/backup")
    assert response.status_code == 200 and response.headers["content-type"] == "application/zip"
    return response.content


def made_later(path: Path) -> None:
    """Give a record the times of another day, as a copy made on another computer has, whatever the clock read."""
    record = json.loads(path.read_text(encoding="utf-8"))
    for key in ("created_at", "updated_at"):
        if key in record:
            record[key] = "2026-12-25T09:00:00+00:00"
    path.write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")


def upload(blob: bytes, name: str = "arthtrace-backup.zip") -> dict:
    return {"file": (name, blob, "application/zip")}


@pytest.fixture
def first(tmp_path) -> tuple[TestClient, Path]:
    """A firm's computer: its reference saved, the sample case run, and a case of its own with consent."""
    client, data = computer(tmp_path, "first")
    client.put("/settings", json={"firm_ref": "FIRM-001"})
    client.post("/samples/itr3_fno")
    case_id = client.post("/cases", json=CASE).json()["id"]
    client.post(f"/cases/{case_id}/consent", json=CONSENT)
    return client, data


def test_a_backup_holds_every_file_of_the_data_folder_with_its_sha256(first):
    client, data = first
    (data / "cases" / ".DS_Store").write_bytes(b"left by a Mac")  # a hidden file is not the firm's
    response = client.get("/backup")
    named = r'attachment; filename="arthtrace-backup-\d{4}-\d{2}-\d{2}-\d{4}\.zip"'
    assert re.fullmatch(named, response.headers["content-disposition"])
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        manifest = json.loads(archive.read("backup.json"))
        kept = {name: archive.read(name) for name in archive.namelist() if name != "backup.json"}
    expected = {path: blob for path, blob in files_in(data).items() if not path.endswith(".DS_Store")}
    assert kept == expected and "settings.json" in kept
    assert manifest["format"] == "arthtrace.backup/v1" and manifest["counts"] == {"cases": 2, "runs": 1, "firms": 0}
    assert [item["path"] for item in manifest["files"]] == sorted(expected)
    for item in manifest["files"]:
        assert item["size"] == len(expected[item["path"]])
        assert item["sha256"] == __import__("hashlib").sha256(expected[item["path"]]).hexdigest()


def test_the_same_files_give_the_same_backup(first, tmp_path):
    _, data = first
    one, two = tmp_path / "one.zip", tmp_path / "two.zip"
    backups.write_backup(data, one, "2026-12-24T10:00:00+00:00", "0.2.0")
    backups.write_backup(data, two, "2026-12-24T10:00:00+00:00", "0.2.0")
    assert one.read_bytes() == two.read_bytes()


def test_restoring_on_a_new_computer_gives_back_every_case_run_and_setting(first, tmp_path):
    client, data = first
    blob = backup_of(client)
    other, elsewhere = computer(tmp_path, "second")
    plan = other.post("/restore/check", files=upload(blob)).json()
    assert plan["can_restore"] is True and plan["clashes"] == []
    assert plan["add"] == {"files": plan["files"], "cases": 2, "runs": 1, "firms": 0, "settings": True}
    assert files_in(elsewhere).keys() <= {"settings.json"}  # a check writes nothing
    restored = other.post("/restore", files=upload(blob)).json()
    assert restored["restored"] is True and restored["add"]["cases"] == 2
    assert files_in(elsewhere) == files_in(data)
    assert other.get("/cases").json() == client.get("/cases").json()
    assert other.get("/settings").json()["firm_ref"] == "FIRM-001"
    (run_id,) = [case["latest_run"] for case in other.get("/cases").json()["cases"] if case["latest_run"]]
    assert other.get(f"/runs/{run_id}").status_code == 200
    for case in other.get("/cases").json()["cases"]:
        assert (elsewhere / "cases" / case["id"] / "documents").is_dir()  # as a new case has, files or none


def test_restoring_twice_changes_nothing(first, tmp_path):
    client, _ = first
    blob = backup_of(client)
    other, elsewhere = computer(tmp_path, "second")
    other.post("/restore", files=upload(blob))
    before = files_in(elsewhere)
    again = other.post("/restore", files=upload(blob)).json()
    assert again["add"]["files"] == 0 and again["same"] == again["files"]
    assert files_in(elsewhere) == before


def test_the_sample_case_runs_and_firm_reference_here_are_kept(first, tmp_path):
    client, _ = first
    blob = backup_of(client)
    other, elsewhere = computer(tmp_path, "second")
    other.put("/settings", json={"firm_ref": "FIRM-002"})
    other.post("/samples/itr3_fno")  # its own sample case and run, the same run id as the first computer's
    sample = next(case for case in other.get("/cases").json()["cases"] if case["firm_ref"] == "SAMPLE")
    made_later(elsewhere / "cases" / sample["id"] / "case.json")  # made in the same second, they would match
    made_later(elsewhere / "runs" / sample["latest_run"] / "service_run.json")
    sample_before = (elsewhere / "cases" / sample["id"] / "case.json").read_bytes()
    plan = other.post("/restore/check", files=upload(blob)).json()
    assert plan["can_restore"] is True
    assert plan["kept"]["settings"] is True and plan["kept"]["sample_cases"] == 1 and plan["kept"]["runs"] == 1
    assert other.post("/restore", files=upload(blob)).status_code == 200
    assert other.get("/settings").json()["firm_ref"] == "FIRM-002"
    assert (elsewhere / "cases" / sample["id"] / "case.json").read_bytes() == sample_before
    assert {case["case_ref"] for case in other.get("/cases").json()["cases"]} == {"SAMPLE-FNO", "SYN-001"}


def test_a_case_here_with_other_contents_clashes_and_nothing_is_restored(first, tmp_path):
    client, _ = first
    client.post("/cases", json=dict(CASE, case_ref="SYN-002"))
    blob = backup_of(client)
    other, elsewhere = computer(tmp_path, "second")
    other.post("/cases", json=CASE)  # the same client and year, made here without consent
    before = files_in(elsewhere)
    plan = other.post("/restore/check", files=upload(blob)).json()
    assert plan["can_restore"] is False
    (clash,) = plan["clashes"]
    assert (clash["kind"], clash["case_ref"]) == ("case", "SYN-001")
    assert (clash["firm_ref"], clash["tax_year"]) == ("FIRM-001", "2025-26")
    assert clash["files"] == [f"cases/{clash['id']}/case.json"]
    refused = other.post("/restore", files=upload(blob))
    assert refused.status_code == 409
    assert "nothing was restored" in refused.json()["detail"] and "SYN-001" in refused.json()["detail"]
    assert files_in(elsewhere) == before  # not even the cases that would not clash


def rezip(blob: bytes, change, manifest_name: str = "backup.json") -> bytes:
    """The backup with its entries changed by change(entries, manifest), written again."""
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        entries = {name: archive.read(name) for name in archive.namelist()}
    manifest = json.loads(entries.pop("backup.json"))
    change(entries, manifest)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
        archive.writestr(manifest_name, json.dumps(manifest))
    return out.getvalue()


def tamper(entries, manifest):
    name = next(name for name in entries if name.endswith(".csv"))
    entries[name] = entries[name][:40] + bytes([entries[name][40] ^ 1]) + entries[name][41:]  # one bit, same size


def escape(entries, manifest):
    entries["../outside.txt"] = b"x"
    manifest["files"].append({"path": "../outside.txt", "sha256": "0" * 64, "size": 1})


def unlisted(entries, manifest):
    entries["cases/0123456789abcdef/case.json"] = b"{}"


def other_format(entries, manifest):
    manifest["format"] = "arthtrace.backup/v9"


@pytest.mark.parametrize(
    ("make", "why"),
    [
        (lambda blob: b"not a zip at all", "not a zip file"),
        (lambda blob: rezip(blob, lambda entries, manifest: None, manifest_name="manifest.json"), "no backup.json"),
        (lambda blob: rezip(blob, other_format), "this version of ArthTrace reads"),
        (lambda blob: rezip(blob, escape), "no place in a data folder"),
        (lambda blob: rezip(blob, unlisted), "does not match its backup.json"),
        (lambda blob: rezip(blob, tamper), "damaged"),
    ],
)
def test_a_file_that_is_not_a_sound_backup_is_refused_and_nothing_is_written(first, tmp_path, make, why):
    client, _ = first
    bad = make(backup_of(client))
    other, elsewhere = computer(tmp_path, "second")
    for path in ("/restore/check", "/restore"):
        response = other.post(path, files=upload(bad, "suspect.zip"))
        assert response.status_code == 422 and why in response.json()["detail"], response.json()
        assert response.json()["detail"].startswith("suspect.zip cannot be restored: ")
    assert other.get("/cases").json() == {"cases": []} and not (elsewhere / "settings.json").exists()
