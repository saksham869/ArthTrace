"""The service runs the funds ledger against the bank: each deposit and withdrawal matched to a bank
line, on made-up files (testpack/ledger_samples.py and bank_samples.py). Two clicks lead from a figure
to a ledger entry and the bank line it paired with, each at its place in its own statement. The bank
statement may be a CSV file or an Excel workbook."""
import io
import sys
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "testpack"))

import bank_samples  # noqa: E402
import ledger_samples  # noqa: E402
import xls_writer

from arth_service.main import create_app  # noqa: E402

CASE = {
    "firm_ref": "FIRM-DEMO",
    "case_ref": "SYN-RECON-001",
    "tax_year": "2025-26",
    "origin": "synthetic",
    "workflow": "ledger_bank",
}


@pytest.fixture
def client(tmp_path) -> TestClient:
    return TestClient(create_app(tmp_path / "data"))


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def run_recon(client, bank: bytes = bank_samples.BANK, case_ref: str = CASE["case_ref"], name: str = "bank.csv") -> dict:
    case_id = client.post("/cases", json=dict(CASE, case_ref=case_ref)).json()["id"]
    assert client.post(f"/cases/{case_id}/consent", json=bank_samples.CONSENT).status_code == 200
    files = [("files", ("ledger.pdf", ledger_samples.LEDGER, "application/pdf")),
             ("files", (name, bank, XLSX if name.endswith(".xlsx") else "text/csv"))]  # fmt: skip
    assert client.post(f"/cases/{case_id}/documents", files=files).status_code == 200
    response = client.post(f"/cases/{case_id}/runs")
    assert response.status_code == 200, response.text
    return response.json()


def figure(run: dict, field: str) -> dict:
    return next(item for item in run["figures"] if item["field"] == field)


def test_the_reconciliation_is_listed_with_both_statements(client):
    listed = {item["id"]: item for item in client.get("/workflows").json()}
    assert listed["ledger_bank"]["inputs"] == ["broker.funds_ledger", "bank.statement"]
    assert "bank statement" in listed["ledger_bank"]["reads"]


def test_a_run_gives_what_matched_what_is_missing_and_what_is_ambiguous(client):
    run = run_recon(client)
    assert run["workflow"]["id"] == "ledger_bank"
    assert run["counts"] == {"documents": 2, "ledger_movements": 5, "bank_lines": 24, "pairings": 5, "findings": 0,
                             "missing": 0, "ambiguous": 0}  # fmt: skip
    assert [item["field"] for item in run["figures"]] == [
        "recon.deposit", "recon.deposit.matched", "recon.deposit.missing", "recon.deposit.ambiguous",
        "recon.withdrawal", "recon.withdrawal.matched", "recon.withdrawal.missing", "recon.withdrawal.ambiguous",
        "recon.bank.out", "recon.bank.in",
    ]  # fmt: skip
    assert (figure(run, "recon.deposit")["amount"], figure(run, "recon.deposit")["entries"]) == ("40000.00", 2)
    matched = figure(run, "recon.withdrawal.matched")
    assert (matched["amount"], matched["entries"]) == ("37000.00", 3)
    assert (figure(run, "recon.bank.out")["amount"], figure(run, "recon.bank.out")["entries"]) == ("100691.15", 7)
    assert (figure(run, "recon.bank.in")["amount"], figure(run, "recon.bank.in")["entries"]) == ("1020000.00", 12)
    assert all(item["awaiting_ca_confirmation"] for item in run["figures"])


def test_two_clicks_lead_from_a_figure_to_both_lines_of_a_pairing(client):
    run = run_recon(client)
    first = client.get(f"/values/{figure(run, 'recon.withdrawal.matched')['id']}/evidence").json()
    assert [line["traded"] for line in first["lines"]] == ["2025-05-02", "2025-09-23", "2025-12-11"]
    assert first["lines"][0]["place"]["page"] == 1
    second = client.get(f"/values/{first['next'][0]}/evidence").json()
    assert (second["status"], second["link"]["kind"]) == ("matched", "one_to_one")
    (ledger,) = second["ledger"]
    (bank,) = second["bank"]
    assert (ledger["place"]["file"], ledger["place"]["page"], ledger["place"]["row"]) == ("ledger.pdf", 1, 22)
    assert (bank["place"]["file"], bank["place"]["page"], bank["place"]["row"]) == ("bank.csv", None, 7)
    assert bank["place"]["cells"]["credit"] == "5000.00" and bank["posted"] == "2025-05-03"
    back = client.get(f"/values/{run['id']}~{bank['line']}/evidence").json()
    assert back["link"] == second["link"]


def test_a_missing_payout_and_an_ambiguous_deposit_show_what_the_ca_must_decide(client):
    run = run_recon(client, bank_samples.PROBLEMS, case_ref="SYN-RECON-002")
    assert (run["counts"]["missing"], run["counts"]["ambiguous"]) == (1, 1)
    codes = sorted(item["code"] for item in client.get(f"/runs/{run['id']}/exceptions").json()["exceptions"])
    assert codes == ["E15", "E16"]
    missing = client.get(f"/values/{figure(run, 'recon.withdrawal.missing')['id']}/evidence").json()
    entry = client.get(f"/values/{missing['next'][0]}/evidence").json()
    assert entry["status"] == "missing from the bank" and entry["bank"] == [] and "E15" in entry["said"]
    ambiguous = client.get(f"/values/{figure(run, 'recon.deposit.ambiguous')['id']}/evidence").json()
    candidates = client.get(f"/values/{ambiguous['next'][0]}/evidence").json()
    assert candidates["status"] == "ambiguous" and "E16" in candidates["said"]
    assert sorted(line["posted"] for line in candidates["bank"]) == ["2025-08-01", "2025-08-02"]


def test_a_bank_line_no_ledger_entry_explains_says_so(client):
    run = run_recon(client)
    out = client.get(f"/values/{figure(run, 'recon.bank.out')['id']}/evidence").json()
    assert {line["narration"] for line in out["lines"]} >= {"Rent, April", "Insurance premium"}
    line = client.get(f"/values/{out['next'][0]}/evidence").json()
    assert line["status"] == "not matched" and line["ledger"] == [] and line["link"] is None
    assert client.get(f"/values/{run['id']}~recon.nothing/evidence").status_code == 404


def test_a_bank_file_in_another_layout_is_refused_at_upload_with_the_reason(client):
    case_id = client.post("/cases", json=CASE).json()["id"]
    sent = [("files", ("bank.csv", b"Date,Amount\n01-04-2025,10\n", "text/csv"))]
    refused = client.post(f"/cases/{case_id}/documents", files=sent)
    assert refused.status_code == 422
    assert "missing columns: value_date, narration, reference, currency, debit, credit, balance" in refused.json()["detail"]


def test_a_statement_kept_in_excel_uploads_and_runs_like_its_csv(client):
    from_csv = run_recon(client)
    from_book = run_recon(client, bank_samples.WORKBOOK, case_ref="SYN-RECON-005", name="bank.xlsx")
    assert from_book["counts"] == from_csv["counts"]
    shown = [[(item["field"], item["amount"], item["entries"]) for item in run["figures"]] for run in (from_book, from_csv)]
    assert shown[0] == shown[1]
    first = client.get(f"/values/{figure(from_book, 'recon.withdrawal.matched')['id']}/evidence").json()
    (bank,) = client.get(f"/values/{first['next'][0]}/evidence").json()["bank"]
    assert (bank["place"]["file"], bank["place"]["page"], bank["place"]["row"]) == ("bank.xlsx", None, 7)
    assert bank["place"]["cells"]["credit"] == "5000"  # as the cell holds it; the CSV writes 5000.00


def test_a_workbook_the_service_cannot_read_is_refused_at_upload_with_what_to_do(client):
    case_id = client.post("/cases", json=CASE).json()["id"]
    book = Workbook()
    book.active.append(bank_samples.HEADER.split(","))
    book.create_sheet("Notes").append(["kept by the CA"])
    buffer = io.BytesIO()
    book.save(buffer)
    no_workbook = xls_writer.workbook([["a"]]).replace("Workbook".encode("utf-16-le"), "Contents".encode("utf-16-le"))
    for blob, said in [
        (buffer.getvalue(), "2 sheets hold cells"),
        (no_workbook, "such as an .xlsx workbook locked with a password"),  # what a locked .xlsx is: an OLE file
        (xls_writer.workbook([["a"]], password=True), "locked with a password: ArthTrace does not unlock workbooks"),
        (bytes.fromhex("d0cf11e0a1b11ae1") + bytes(512), "the file is damaged, or is not an Excel 97-2003 workbook"),
    ]:
        refused = client.post(f"/cases/{case_id}/documents", files=[("files", ("bank.xlsx", blob, XLSX))])
        assert refused.status_code == 422 and said in refused.json()["detail"], refused.json()
    assert client.get(f"/cases/{case_id}").json()["documents"] == []


def test_the_evidence_pack_carries_the_reconciliation(client):
    run = run_recon(client)
    names = zipfile.ZipFile(io.BytesIO(client.post(f"/runs/{run['id']}/export").content)).namelist()
    assert {"working_paper.xlsx", "manifest.json", "recon.json"} <= set(names)


def test_the_holder_check_says_whether_both_statements_are_one_persons(client):
    same = run_recon(client, bank_samples.NAMED, case_ref="SYN-RECON-003")
    assert (same["holders"]["verdict"], same["holders"]["linked_by"]) == ("same", ["name"])
    other = run_recon(client, bank_samples.OTHER, case_ref="SYN-RECON-004")
    assert other["holders"]["verdict"] == "different"
    (e17,) = [item for item in client.get(f"/runs/{other['id']}/exceptions").json()["exceptions"] if item["code"] == "E17"]
    assert e17["severity"] == "high" and e17["status"] == "open"
    assert {line["role"] for line in e17["detail"]["lines"]} == {"Client Name", "account_holder"}
    noted = {"decision": "noted", "note": "the client's joint account", "reviewer_ref": "CA-01"}
    decided = client.post(f"/runs/{other['id']}/exceptions/{e17['id']}/decisions", json=noted)
    assert decided.status_code == 200, decided.text
    amounts = [[(item["field"], item["amount"]) for item in run["figures"]] for run in (decided.json()["run"], other)]
    assert amounts[0] == amounts[1]  # a new run, and no figure moves


def test_no_holders_detail_reaches_what_the_service_keeps_for_a_run(client, tmp_path):
    run = run_recon(client, bank_samples.NAMED, case_ref="SYN-RECON-005")
    pack = client.post(f"/runs/{run['id']}/export")
    assert pack.status_code == 200
    kept = [path.read_bytes() for path in (tmp_path / "data" / "runs").rglob("*") if path.is_file()]
    with zipfile.ZipFile(io.BytesIO(pack.content)) as files:
        kept += [files.read(name) for name in files.namelist()]
    for blob in list(kept):
        if blob[:2] == b"PK":  # the working paper: look inside it too
            with zipfile.ZipFile(io.BytesIO(blob)) as inner:
                kept += [inner.read(name) for name in inner.namelist()]
    everything = b"\n".join(kept)
    for value in (b"ABCDE1234F", b"SAMPLE0000000001", b"Sample Client", b"XXXXXXXX4321"):
        assert value not in everything, value
