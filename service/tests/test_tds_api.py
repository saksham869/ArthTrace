"""The service checks Form 26AS's tax deducted against the client's bank: each line's status of booking, and each payment
of interest or a dividend found in the bank by its net within three days, on made-up files (testpack/tds_samples.py).
Two clicks lead from a figure to a line of Form 26AS and the bank credit it was found as, each at its place in its own
file. Form 26AS as TRACES gives it, the Text download or the saved HTML view, is read as downloaded; a download in
another layout is read through a map a CA of the firm confirms once."""
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "testpack"))

import tds_samples  # noqa: E402

from arth_service import samples  # noqa: E402
from arth_service.main import create_app  # noqa: E402

CASE = {"firm_ref": "FIRM-DEMO", "case_ref": "SYN-TDS-001", "tax_year": "2025-26", "origin": "synthetic",
        "workflow": "tds_bank"}  # fmt: skip
CONSENT = {key: tds_samples.CASE["consent"][key] for key in ("notice_version", "purposes", "data_categories", "given_at",
                                                             "channel")}  # fmt: skip


@pytest.fixture
def client(tmp_path) -> TestClient:
    return TestClient(create_app(tmp_path / "data"))


def run_tds(client, lines: tuple[str, bytes] = (tds_samples.LINES_FILE, tds_samples.lines_file())) -> dict:
    case_id = client.post("/cases", json=CASE).json()["id"]
    assert client.post(f"/cases/{case_id}/consent", json=CONSENT).status_code == 200
    files = [("files", (lines[0], lines[1], "text/csv")),
             ("files", (tds_samples.BANK_FILE, tds_samples.bank_file(), "text/csv"))]  # fmt: skip
    response = client.post(f"/cases/{case_id}/documents", files=files)
    assert response.status_code == 200, response.text
    response = client.post(f"/cases/{case_id}/runs")
    assert response.status_code == 200, response.text
    return response.json()


def figure(run: dict, field: str) -> dict:
    return next(item for item in run["figures"] if item["field"] == field)


def evidence(client, value_id: str) -> dict:
    response = client.get(f"/values/{value_id}/evidence")
    assert response.status_code == 200, response.text
    return response.json()


def test_the_workflow_is_listed_with_both_files_and_its_maps(client):
    listed = {item["id"]: item for item in client.get("/workflows").json()}
    assert listed["tds_bank"]["purpose"] == "tax_working_paper"
    assert listed["tds_bank"]["inputs"] == ["tax.tds_lines", "bank.statement"]
    assert listed["tds_bank"]["maps"] == ["tax.tds_lines", "bank.statement"]


def test_the_run_counts_the_lines_and_gives_their_figures(client):
    run = run_tds(client)
    assert run["workflow"]["id"] == "tds_bank"
    assert run["counts"] == {"documents": 2, "tds_lines": 15, "deductors": 8, "compared": 11, "pairings": 8, "findings": 5,
                             "not_final": 3, "no_bank_credit": 1, "ambiguous": 1}  # fmt: skip
    assert run["exceptions_by_code"] == {"E16": 1, "E35": 3, "E36": 1}
    assert (figure(run, "tds.tax.deducted")["amount"], figure(run, "tds.tax.deposited")["amount"]) == (
        "46265.00", "45065.00")  # fmt: skip
    assert (figure(run, "tds.tax.final")["amount"], figure(run, "tds.tax.not_final")["amount"]) == ("42465.00", "3800.00")
    assert figure(run, "tds.tax.not_deposited")["amount"] == "1200.00" and figure(run, "tds.tax.not_deposited")["entries"] == 1
    assert (figure(run, "tds.income.interest")["amount"], figure(run, "tds.income.other")["entries"]) == ("84400.00", 4)
    assert (figure(run, "tds.bank.found")["amount"], figure(run, "tds.bank.no_credit")["amount"]) == ("82125.00", "7560.00")
    assert figure(run, "tds.bank.ambiguous")["entries"] == 2
    assert all(item["rule"] == "TDS-BANK-TOTALS" and item["awaiting_ca_confirmation"] for item in run["figures"])


def test_a_figure_leads_to_a_line_and_the_bank_credit_it_was_found_as(client):
    run = run_tds(client)
    found = evidence(client, figure(run, "tds.bank.found")["id"])
    assert len(found["lines"]) == 8 and found["rule"]["id"] == "MATCH-TDS-BANK"
    first = found["lines"][0]
    assert first["kind"] == "12500.00 interest from Example Bank Ltd (made up), less 1250.00 tax (section 194A)"
    assert (first["amount"], first["traded"], first["status"]) == ("11250.00", "2025-06-30", "found")
    line = evidence(client, found["next"][0])
    assert line["status"] == "found" and line["sides"] == {"left": "Form 26AS", "right": "Bank"}
    assert line["paired_by"] == "net amount and date" and line["value"]["amount"] == "12500.00"
    assert "the bank credited its net, 11250.00, on 2025-06-30, within 3 days" in line["said"]
    assert [(item["place"]["file"], item["place"]["row"]) for item in line["report"]] == [(tds_samples.LINES_FILE, 6)]
    assert [(item["place"]["file"], item["narration"]) for item in line["bank"]] == [
        (tds_samples.BANK_FILE, "INT.PD FD 50001234 EXAMPLE BANK")]  # fmt: skip
    again = evidence(client, f"{run['id']}~{line['bank'][0]['id']}")
    assert again["report"][0]["id"] == line["report"][0]["id"]
    power = evidence(client, next(f"{run['id']}~{item['id']}" for item in found["lines"]
                                  if "Example Power" in item["kind"]))  # fmt: skip
    assert "Form 26AS marks its tax unmatched (U), exception E35" in power["said"]
    missing = evidence(client, figure(run, "tds.bank.no_credit")["id"])
    cumulative = evidence(client, missing["next"][0])
    assert cumulative["status"] == "no bank credit" and "(exception E36)" in cumulative["said"] and cumulative["bank"] == []
    salary = evidence(client, evidence(client, figure(run, "tds.income.other")["id"])["next"][0])
    assert salary["status"] == "not compared" and "section 192 is not interest or a dividend" in salary["said"]


def test_a_pairing_that_could_go_two_ways_shows_both_lines_and_both_credits(client):
    run = run_tds(client)
    held = evidence(client, figure(run, "tds.bank.ambiguous")["id"])
    both = evidence(client, held["next"][0])
    assert both["status"] == "ambiguous" and "(exception E16)" in both["said"]
    assert [item["traded"] for item in both["report"]] == ["2026-01-20", "2026-01-21"]
    assert [item["credit"] for item in both["bank"]] == ["1350.00", "1350.00"]


def test_a_download_of_form_26as_is_read_by_the_firms_map(client):
    draft = {key: value for key, value in tds_samples.LINES_MAP.items() if not key.startswith("confirmed")}
    response = client.post(f"/firms/{CASE['firm_ref']}/maps/check", data={"map": json.dumps(draft)},
                           files={"file": (tds_samples.DOWNLOAD_FILE, tds_samples.download(), "text/csv")})  # fmt: skip
    assert response.status_code == 200, response.text
    tried = response.json()
    assert (tried["fits"], tried["count"], tried["header_row"]) == (True, 15, 4)
    assert (tried["deductors"], tried["not_final"]) == (8, 3) and tried["summary"].startswith("15 lines of tax deducted")
    assert tried["lines"][10]["booking_status"] == "U" and tried["lines"][10]["transaction_date"] == "2025-09-19"
    case_id = client.post("/cases", json=CASE).json()["id"]
    refused = client.post(f"/cases/{case_id}/documents",
                          files=[("files", (tds_samples.DOWNLOAD_FILE, tds_samples.download(), "text/csv"))])  # fmt: skip
    assert refused.status_code == 422  # no map recorded yet: the download is refused, never guessed
    recorded = client.post(f"/firms/{CASE['firm_ref']}/maps", json={"map": draft, "confirmed_by": "CA-01"})
    assert recorded.status_code == 200, recorded.text
    run = run_tds(client, (tds_samples.DOWNLOAD_FILE, tds_samples.download()))
    assert run["maps"][0]["id"] == "example-form-26as"
    assert run["counts"]["pairings"] == 8 and run["exceptions_by_code"] == {"E16": 1, "E35": 3, "E36": 1}


@pytest.mark.parametrize("name", [tds_samples.TEXT_FILE, tds_samples.PAGE_FILE])
def test_form_26as_as_traces_gives_it_is_read_as_downloaded_with_no_map(client, name):
    blob = tds_samples.text_download() if name == tds_samples.TEXT_FILE else tds_samples.page()
    run = run_tds(client, (name, blob))
    assert run["maps"] == []
    assert run["counts"] == {"documents": 2, "tds_lines": 15, "deductors": 8, "compared": 11, "pairings": 8,
                             "findings": 5, "not_final": 3, "no_bank_credit": 1, "ambiguous": 1}  # fmt: skip
    found = evidence(client, figure(run, "tds.bank.found")["id"])
    line = evidence(client, found["next"][0])
    assert [(item["place"]["file"], item["place"]["row"]) for item in line["report"]] == [(name, 16)]


def test_the_export_holds_tds_json(client):
    run = run_tds(client)
    response = client.post(f"/runs/{run['id']}/export")
    assert response.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
    assert any(name.endswith("tds.json") for name in names) and any(name.endswith("working_paper.xlsx") for name in names)


def test_the_tax_deducted_sample_opens_with_its_planted_problems(client):
    made = client.post("/samples/tds_bank").json()
    assert made["made"] and made["case"]["firm_ref"] == "SAMPLE" and made["case"]["workflow"] == "tds_bank"
    assert made["case"]["consent"]["data_categories"] == ["tax_statements", "bank_statements"]
    run = client.get(f"/runs/{made['run_id']}").json()
    assert run["exceptions_by_code"] == {"E16": 1, "E35": 3, "E36": 1}
    assert client.post("/samples/tds_bank").json()["made"] is False


def test_the_shipped_sample_is_the_test_pack_lines_and_bank_statement():
    shipped = dict(samples.SAMPLES["tds_bank"].files())
    expected = {tds_samples.LINES_FILE: tds_samples.lines_file(), tds_samples.BANK_FILE: tds_samples.bank_file()}
    assert shipped == expected, "copy testpack/out/tds's two files to arth_service/sample_files/tds_bank again"
