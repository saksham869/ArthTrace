"""Scanned PDFs in a case: read once by OCR at upload, the reading kept with the case for a CA to check against
the scan's pages and correct, and runs reading the scan through it (kernel/scans.py). The scan is Example Bank's
made-up statement (testpack/bank_samples.py), and its reading is the one Tesseract made, kept in the test pack."""
import json
import os
import shutil
import struct
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "testpack"))

import bank_samples  # noqa: E402
import ledger_samples  # noqa: E402

from arth_engine.kernel import scans  # noqa: E402
from arth_engine.kernel.ids import document_id  # noqa: E402
from arth_service.main import create_app  # noqa: E402

FIRM = "FIRM-DEMO"
SHA = document_id(bank_samples.EXAMPLE_SCAN)
SCAN = "example-bank-scan.pdf"
PDF_MAP = {key: value for key, value in bank_samples.EXAMPLE_PDF_MAP.items() if not key.startswith("confirmed")}
OCR = shutil.which("tesseract") is not None
REQUIRED = bool(os.environ.get("ARTH_REQUIRE_OCR"))  # CI's OCR job: the test that reads with Tesseract never skips


@pytest.fixture
def client(tmp_path) -> TestClient:
    return TestClient(create_app(tmp_path / "data"))


@pytest.fixture
def no_tesseract(monkeypatch):
    """A computer without Tesseract, whatever this one has: a scan reads only through a reading the case keeps."""
    monkeypatch.setattr(scans.shutil, "which", lambda name: None)


def new_case(client) -> str:
    body = {"firm_ref": FIRM, "case_ref": "SYN-SCAN-001", "tax_year": "2025-26", "origin": "synthetic",
            "workflow": "ledger_bank"}  # fmt: skip
    case_id = client.post("/cases", json=body).json()["id"]
    assert client.post(f"/cases/{case_id}/consent", json=bank_samples.CONSENT).status_code == 200
    return case_id


def upload(client, case_id: str, name: str, blob: bytes):
    return client.post(f"/cases/{case_id}/documents", files=[("files", (name, blob, "application/pdf"))])


def put_reading(client, case_id: str, text: bytes):
    files = [("file", ("example-bank-scan.reading.json", text, "application/json"))]
    return client.put(f"/cases/{case_id}/readings", files=files)


def record_pdf_map(client) -> None:
    assert client.post(f"/firms/{FIRM}/maps", json={"map": PDF_MAP, "confirmed_by": "CA-01"}).status_code == 200


def test_a_scan_reads_through_the_reading_a_ca_corrected_and_its_run_raises_e19(client, no_tesseract):
    record_pdf_map(client)
    case_id = new_case(client)
    assert upload(client, case_id, "ledger.pdf", ledger_samples.LEDGER).status_code == 200
    kept = put_reading(client, case_id, bank_samples.reading_file(corrections=[])).json()  # made with arth ocr
    assert (kept["document"], kept["words"], kept["names"], kept["pictures"]) == (SHA, 349, [], False)
    refused = upload(client, case_id, SCAN, bank_samples.EXAMPLE_SCAN)  # Tesseract read "No./" as "No/" in the header
    detail = refused.json()["detail"]
    assert refused.status_code == 422 and "is not a file ArthTrace reads for this case yet" in detail
    assert "It is a scan, read by OCR: check its reading against the scan" in detail
    read = scans.parse(bank_samples.EXAMPLE_SCAN_OCR, "test")
    low = scans.check([read], [])[0].detail["low_confidence"]["lines"]
    brief = {"pages": 2, "words": 349, "corrections": 0, "low_lines": low, "in_case": False}
    assert client.get(f"/cases/{case_id}").json()["readings"] == {SHA: brief}
    shown = client.get(f"/cases/{case_id}/readings/{SHA}").json()
    assert shown["pictures"] is True  # the scan is kept beside its reading from its first upload
    header = next(word for line in shown["pages"][0]["lines"] for word in line["words"] if word["text"] == "No/")
    assert (header["place"], header["box"]) == (26, [1316, 483, 1378, 509])
    body = {"corrections": bank_samples.SCAN_CORRECTIONS}
    fixed = client.put(f"/cases/{case_id}/readings/{SHA}/corrections", json=body).json()
    assert len(fixed["corrections"]) == 5 and fixed["corrections"][1]["read"] == "2,31 ,649.60"
    assert upload(client, case_id, SCAN, bank_samples.EXAMPLE_SCAN).status_code == 200
    run = client.post(f"/cases/{case_id}/runs").json()
    assert (run["counts"]["bank_lines"], run["counts"]["pairings"], run["counts"]["findings"]) == (24, 5, 1)
    (exception,) = client.get(f"/runs/{run['id']}/exceptions").json()["exceptions"]
    detail = exception["detail"]
    assert (exception["code"], detail["document"], len(detail["corrections"])) == ("E19", SHA, 5)
    assert client.get(f"/cases/{case_id}").json()["readings"][SHA]["in_case"] is True


def test_a_correction_that_does_not_hold_together_is_refused_and_nothing_changes(client, no_tesseract):
    case_id = new_case(client)
    put_reading(client, case_id, bank_samples.reading_file(corrections=[]))
    for wrong, said in (
        ({"page": 1, "words": [26], "text": "No./", "by": "Asha Verma"}, "by is the CA's reference"),
        ({"page": 1, "words": [105, 107], "text": "x", "by": "CA-01"}, "words in a row on page 1"),
        ({"page": 3, "words": [1], "text": "x", "by": "CA-01"}, "page is one of the reading's pages"),
    ):
        refused = client.put(f"/cases/{case_id}/readings/{SHA}/corrections", json={"corrections": [wrong]})
        assert refused.status_code == 422 and said in refused.json()["detail"]
    assert client.get(f"/cases/{case_id}/readings/{SHA}").json()["corrections"] == []


def test_a_scans_page_is_drawn_to_check_its_reading_against(client, no_tesseract):
    case_id = new_case(client)
    put_reading(client, case_id, bank_samples.reading_file())
    missing = client.get(f"/cases/{case_id}/readings/{SHA}/pages/1")
    assert missing.status_code == 404 and "upload the scan to see its pages" in missing.json()["detail"]
    upload(client, case_id, SCAN, bank_samples.EXAMPLE_SCAN)  # no map reads it here, and the scan is kept all the same
    picture = client.get(f"/cases/{case_id}/readings/{SHA}/pages/2")
    assert picture.status_code == 200 and picture.headers["content-type"] == "image/png"
    assert picture.content[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", picture.content[16:24]) == (827, 1170)
    sharp = client.get(f"/cases/{case_id}/readings/{SHA}/pages/2", params={"dpi": 200})  # for sharper screens
    assert struct.unpack(">II", sharp.content[16:24])[0] in (1653, 1654)  # pdfium rounds the side its own way
    assert client.get(f"/cases/{case_id}/readings/{SHA}/pages/2", params={"dpi": 600}).status_code == 422
    assert client.get(f"/cases/{case_id}/readings/{SHA}/pages/3").status_code == 422


def test_without_tesseract_or_a_reading_a_scan_is_refused_with_how_to_read_it(client, no_tesseract):
    case_id = new_case(client)
    refused = upload(client, case_id, SCAN, bank_samples.EXAMPLE_SCAN)
    detail = refused.json()["detail"]
    assert refused.status_code == 422 and "cannot read it on this computer: Tesseract is not installed" in detail
    assert "A reading made with arth ocr elsewhere can be uploaded for it" in detail
    assert client.get(f"/cases/{case_id}").json()["readings"] == {}


def test_a_reading_goes_with_its_file_and_a_reading_of_no_file_can_be_forgotten(client, no_tesseract):
    record_pdf_map(client)
    case_id = new_case(client)
    put_reading(client, case_id, bank_samples.reading_file())
    assert upload(client, case_id, SCAN, bank_samples.EXAMPLE_SCAN).status_code == 200
    kept = client.delete(f"/cases/{case_id}/readings/{SHA}")
    assert kept.status_code == 409 and "remove the file, and its reading goes with it" in kept.json()["detail"]
    assert client.delete(f"/cases/{case_id}/documents/{SCAN}").json()["readings"] == {}
    put_reading(client, case_id, bank_samples.reading_file())
    assert client.delete(f"/cases/{case_id}/readings/{SHA}").json()["readings"] == {}
    assert client.get(f"/cases/{case_id}/readings/{SHA}").status_code == 404


def test_the_map_screens_read_a_scan_through_its_cases_reading(client, no_tesseract):
    case_id = new_case(client)
    put_reading(client, case_id, bank_samples.reading_file())
    files = [("file", (SCAN, bank_samples.EXAMPLE_SCAN, "application/pdf"))]
    without = client.post(f"/firms/{FIRM}/maps/preview", files=files)
    assert without.status_code == 422 and "no text, only pictures" in without.json()["detail"]
    shown = client.post(f"/firms/{FIRM}/maps/preview", files=files, data={"case_id": case_id}).json()
    assert shown["pages"] == 2 and any(row["cells"][:2] == ["Txn Date", "Value Date"] for row in shown["rows"])
    data = {"map": json.dumps(PDF_MAP), "case_id": case_id}
    tried = client.post(f"/firms/{FIRM}/maps/check", files=files, data=data).json()
    assert (tried["fits"], tried["count"], tried["balances_follow"]) == (True, 24, True)


@pytest.mark.skipif(not OCR and not REQUIRED, reason="Tesseract is not installed")
def test_a_scan_is_read_by_ocr_at_upload_and_its_reading_kept(client):
    record_pdf_map(client)
    case_id = new_case(client)
    refused = upload(client, case_id, SCAN, bank_samples.EXAMPLE_SCAN)  # Tesseract misreads the header's "No./"
    assert refused.status_code == 422 and "It is a scan, read by OCR" in refused.json()["detail"]
    kept = client.get(f"/cases/{case_id}/readings/{SHA}").json()
    assert kept["engine"]["ocr"].startswith("tesseract") and kept["pictures"] is True and kept["words"] > 300
