"""This copy of ArthTrace: its version and system, the tools it finds, and the support report a firm can send when
something goes wrong, which holds no client's name, reference or file and not the firm's reference."""
import json
import platform
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "testpack"))

import make_pack  # noqa: E402

from arth_engine.packs import PACKS  # noqa: E402
from arth_engine.version import ENGINE_VERSION  # noqa: E402

from arth_service import about  # noqa: E402
from arth_service.main import create_app  # noqa: E402

CONSENT = json.loads(json.dumps(make_pack.CONSENT))
COMMIT = "0123456789abcdef0123456789abcdef01234567"


@pytest.fixture
def data(tmp_path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def client(data) -> TestClient:
    return TestClient(create_app(data))


def unzipped(folder: Path, first_line: str, windows: bool = True) -> str:
    """A folder as the Windows zip unzips, or as the Linux build makes it: its Python, and BUILD.txt beside it."""
    python = folder / "python" / "python.exe" if windows else folder / "python" / "bin" / "python3"
    python.parent.mkdir(parents=True)
    ending = "\r\n" if windows else "\n"
    (folder / "BUILD.txt").write_bytes(f"{first_line}{ending}Python 3.12.13{ending}".encode("utf-8"))
    return str(python)


def test_this_copy_names_its_versions_its_system_and_what_its_data_folder_holds(client, data):
    view = client.get("/about").json()
    assert (view["arthtrace"], view["commit"], view["build"]) == (None, None, None)  # run from the repository
    assert (view["engine"], view["python"]) == (ENGINE_VERSION, platform.python_version())
    assert view["system"].startswith(platform.system()) and view["platform"] == platform.platform()
    assert view["data_dir"] == str(data.resolve()) and view["workflows"] == list(PACKS)
    assert view["counts"] == {"cases": 0, "runs": 0, "firms": 0} and view["firm_ref_saved"] is False
    assert set(view["tools"]["ocr"]) >= {"available", "tesseract", "problem", "install", "installer"}
    assert set(view["tools"]["formula_check"]) == {"available", "program", "problem", "install", "installer"}
    assert view["tools"]["ocr"]["available"] is client.get("/ocr").json()["available"]
    assert view["report"].startswith(about.REPORT_HEAD) and "\nCases: 0; runs: 0; " in view["report"]


def test_the_version_is_read_from_build_txt_in_the_folder_arthtrace_was_unzipped_to(tmp_path):
    windows = unzipped(tmp_path / "ArthTrace-v0.1-windows", f"ArthTrace v0.1, built from commit {COMMIT}")
    assert about.build_line(windows) == f"ArthTrace v0.1, built from commit {COMMIT}"
    assert about.parsed(about.build_line(windows)) == ("v0.1", COMMIT)
    linux = unzipped(tmp_path / "ArthTrace-linux", f"ArthTrace built from commit {COMMIT}", windows=False)
    assert about.parsed(about.build_line(linux)) == (None, COMMIT)  # a build given no version
    other = unzipped(tmp_path / "other", "Some other program, built today")
    assert about.build_line(other) is None and about.parsed(None) == (None, None)


def test_an_unzipped_copy_shows_its_version_and_its_report_names_it(client, tmp_path, monkeypatch):
    python = unzipped(tmp_path / "ArthTrace-v0.1-windows", f"ArthTrace v0.1, built from commit {COMMIT}")
    monkeypatch.setattr(about.sys, "executable", python)
    view = client.get("/about").json()
    assert (view["arthtrace"], view["commit"]) == ("v0.1", COMMIT)
    assert f"Version: v0.1, built from commit {COMMIT}\n" in client.get("/about/report").text


def test_the_support_report_counts_cases_and_runs_but_holds_no_client_firm_or_file(client, data, tmp_path):
    pack = tmp_path / "pack"
    make_pack.build(pack)
    assert client.put("/settings", json={"firm_ref": "FIRM-QUILL"}).status_code == 200
    body = {"firm_ref": "FIRM-QUILL", "case_ref": "CLIENT-ZEPHYR-77", "tax_year": "2025-26", "origin": "synthetic",
            "workflow": "itr3_fno"}  # fmt: skip
    case_id = client.post("/cases", json=body).json()["id"]
    client.post(f"/cases/{case_id}/consent", json=CONSENT)
    names = (make_pack.EQ_FILE, make_pack.FO_FILE)
    files = [("files", (name, (pack / "seeded" / name).read_bytes(), "text/csv")) for name in names]
    assert client.post(f"/cases/{case_id}/documents", files=files).status_code == 200
    assert client.post(f"/cases/{case_id}/runs").status_code == 200
    view = client.get("/about").json()
    assert view["counts"]["cases"] == 1 and view["counts"]["runs"] == 1 and view["firm_ref_saved"] is True
    response = client.get("/about/report")
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/plain")
    report = response.text
    assert report.startswith(about.REPORT_HEAD) and "\nCases: 1; runs: 1; " in report
    assert "\nFirm reference saved: yes\n" in report and f"\nEngine: {ENGINE_VERSION}\n" in report
    for private in ("FIRM-QUILL", "CLIENT-ZEPHYR-77", case_id, *names):
        assert private not in report, private


def test_a_path_in_the_users_own_folder_is_written_from_home_so_the_report_never_names_the_user(client):
    home = "C:\\Users\\Meera"
    view = client.get("/about").json()
    view["data_dir"] = home + "\\ArthTrace data"
    view["tools"]["ocr"] = {"available": True, "engine": "tesseract 5.5.3", "language": "eng",
                            "tesseract": "c:\\users\\meera\\AppData\\Local\\Programs\\Tesseract-OCR\\tesseract.exe"}
    soffice = "C:\\Program Files\\LibreOffice\\program\\soffice.exe"
    view["tools"]["formula_check"] = {"available": True, "program": soffice}
    report = about.report(view, "2026-12-24T10:00:00+00:00", home=home + "\\")
    assert "\nData folder: ~\\ArthTrace data\n" in report and "Meera" not in report and "meera" not in report
    assert "tesseract 5.5.3 at ~\\AppData\\Local\\Programs\\Tesseract-OCR\\tesseract.exe, with eng" in report
    assert "\nFormula check: LibreOffice at C:\\Program Files\\LibreOffice\\program\\soffice.exe\n" in report
    assert about._from_home("C:\\Users\\Meeraj\\data", home) == "C:\\Users\\Meeraj\\data"  # another user's folder
    assert about._from_home("/home/meera", "/home/meera") == "~"


def test_a_report_says_why_a_tool_is_missing(client):
    view = client.get("/about").json()
    view["tools"]["ocr"] = {"available": False, "problem": "Tesseract is not installed"}
    view["tools"]["formula_check"] = {"available": False, "problem": "LibreOffice is not installed"}
    report = about.report(view, "2026-12-24T10:00:00+00:00")
    assert "\nReading scans: not available: Tesseract is not installed\n" in report
    assert report.endswith("\nFormula check: not available: LibreOffice is not installed\n")
    assert "\nVersion: none (run from the repository, not an unzipped release)\n" in report
    view.update(platform="Windows-11-10.0.26100-SP0", machine="AMD64")
    assert "\nSystem: Windows-11-10.0.26100-SP0 (AMD64)\n" in about.report(view, "2026-12-24T10:00:00+00:00")
    view.update(platform="Linux-6.8.0-x86_64-with-glibc2.39", machine="x86_64")  # the machine named once
    assert "\nSystem: Linux-6.8.0-x86_64-with-glibc2.39\n" in about.report(view, "2026-12-24T10:00:00+00:00")
