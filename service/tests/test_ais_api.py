"""The service checks the AIS's sales of securities against the client's tradebooks: each sale the department records
found among the delivery sales, by ISIN and quantity within five days, on made-up files (testpack/ais_samples.py,
on the seeded case's tradebooks). Two clicks lead from a figure to an AIS sale and the trades it was found as, each
at its place in its own file. The AIS's own download is read through a map a CA of the firm confirms once."""
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "testpack"))

import ais_samples  # noqa: E402
import make_pack  # noqa: E402

from arth_service import samples  # noqa: E402
from arth_service.main import create_app  # noqa: E402

CASE = {"firm_ref": "FIRM-DEMO", "case_ref": "SYN-AIS-001", "tax_year": "2025-26", "origin": "synthetic",
        "workflow": "ais_trades"}  # fmt: skip
CONSENT = {key: ais_samples.CASE["consent"][key] for key in ("notice_version", "purposes", "data_categories", "given_at",
                                                             "channel")}  # fmt: skip


@pytest.fixture(scope="module")
def seeded(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("pack")
    make_pack.build(out)
    return out / "seeded"


@pytest.fixture
def client(tmp_path) -> TestClient:
    return TestClient(create_app(tmp_path / "data"))


def run_ais(client, seeded: Path, sales: tuple[str, bytes] = (ais_samples.SALES_FILE, ais_samples.sales_file())) -> dict:
    case_id = client.post("/cases", json=CASE).json()["id"]
    assert client.post(f"/cases/{case_id}/consent", json=CONSENT).status_code == 200
    files = [("files", (name, (seeded / name).read_bytes(), "text/csv")) for name in ais_samples.TRADEBOOKS]
    files.append(("files", (sales[0], sales[1], "text/csv")))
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


def test_the_workflow_is_listed_with_both_files_and_its_map(client):
    listed = {item["id"]: item for item in client.get("/workflows").json()}
    assert listed["ais_trades"]["purpose"] == "tax_working_paper"
    assert listed["ais_trades"]["inputs"] == ["zerodha.tradebook", "ais.sale_of_securities"]
    assert listed["ais_trades"]["maps"] == ["ais.sale_of_securities"]


def test_the_run_counts_both_sides_and_gives_their_figures(client, seeded):
    run = run_ais(client, seeded)
    assert run["workflow"]["id"] == "ais_trades"
    assert run["counts"] == {"documents": 3, "ais_sales": 6, "delivery_sales": 5, "pairings": 4, "findings": 4,
                             "not_in_files": 2, "not_in_ais": 1, "ambiguous": 0, "fund_units": 1}  # fmt: skip
    assert run["exceptions_by_code"] == {"E33": 2, "E34": 1, "E4": 1}
    assert (figure(run, "ais.flow.stated")["amount"], figure(run, "ais.flow.not_in_files")["amount"]) == (
        "186056.85", "71479.00")  # fmt: skip
    assert (figure(run, "ais.trades.delivered")["amount"], figure(run, "ais.trades.not_in_ais")["amount"]) == (
        "115299.00", "1323.60")  # fmt: skip
    assert figure(run, "ais.found.difference")["amount"] == "602.45" and figure(run, "ais.found.difference")["entries"] == 4
    assert all(item["awaiting_ca_confirmation"] and item["rule"] == "AIS-TRADES-TOTALS" for item in run["figures"])


def test_two_clicks_lead_from_a_figure_to_an_ais_sale_and_the_trade_it_was_found_as(client, seeded):
    run = run_ais(client, seeded)
    found = evidence(client, figure(run, "ais.flow.found")["id"])
    assert [item["kind"] for item in found["lines"]][:1] == ["17 of INE062A01020 (STATE BANK OF INDIA)"]
    sale = evidence(client, found["next"][0])
    assert sale["status"] == "found" and sale["sides"] == {"left": "AIS", "right": "Tradebook"}
    assert sale["paired_by"] == "ISIN and quantity" and sale["link"]["difference"] == "0"
    assert "the AIS's value less the trades' is 26.35" in sale["said"]
    assert [(item["place"]["file"], item["place"]["row"]) for item in sale["report"]] == [(ais_samples.SALES_FILE, 2)]
    assert [(item["place"]["file"], item["posted"]) for item in sale["bank"]] == [("tradebook-EQ-2025-26.csv", "2025-08-20")]
    assert sale["bank"][0]["narration"].startswith("Sold 17 SBIN at 827.40, trade ") and sale["bank"][0]["amount"] == "14065.80"


def test_a_sale_not_in_the_files_and_one_the_ais_leaves_out(client, seeded):
    run = run_ais(client, seeded)
    missing = evidence(client, figure(run, "ais.flow.not_in_files")["id"])
    assert [item["kind"].split(" (")[0] for item in missing["lines"]] == ["15 of INE467B01029", "312.508 of INF999X01AB4"]
    tcs = evidence(client, missing["next"][0])
    assert tcs["status"] == "not in the files" and "(exception E33)" in tcs["said"] and tcs["bank"] == []
    left_out = evidence(client, figure(run, "ais.trades.not_in_ais")["id"])
    assert [item["kind"] for item in left_out["lines"]] == ["1 INFY delivered out of the account"]
    infy = evidence(client, left_out["next"][0])
    assert infy["status"] == "not in the AIS" and "(exception E34)" in infy["said"] and infy["report"] == []
    assert [item["place"]["row"] for item in infy["bank"]] == [41]


def test_the_ais_download_is_read_by_the_firms_map(client, seeded):
    draft = {key: value for key, value in ais_samples.AIS_MAP.items() if not key.startswith("confirmed")}
    response = client.post(f"/firms/{CASE['firm_ref']}/maps/check", data={"map": json.dumps(draft)},
                           files={"file": (ais_samples.EXPORT_FILE, ais_samples.ais_export(), "text/csv")})  # fmt: skip
    assert response.status_code == 200, response.text
    tried = response.json()
    assert (tried["fits"], tried["count"], tried["header_row"]) == (True, 6, 4)
    assert tried["fund_units"] == 1 and tried["summary"].startswith("6 sales of 5 securities from 2025-08-21")
    assert tried["lines"][2]["quantity"] == "312.508" and tried["lines"][2]["fund_units"] is True
    case_id = client.post("/cases", json=CASE).json()["id"]
    refused = client.post(f"/cases/{case_id}/documents",
                          files=[("files", (ais_samples.EXPORT_FILE, ais_samples.ais_export(), "text/csv"))])  # fmt: skip
    assert refused.status_code == 422  # no map recorded yet: the download is refused, never guessed
    recorded = client.post(f"/firms/{CASE['firm_ref']}/maps", json={"map": draft, "confirmed_by": "CA-01"})
    assert recorded.status_code == 200, recorded.text
    run = run_ais(client, seeded, (ais_samples.EXPORT_FILE, ais_samples.ais_export()))
    assert run["maps"][0]["id"] == "example-ais-sales"
    assert run["counts"]["pairings"] == 4 and run["exceptions_by_code"] == {"E33": 2, "E34": 1, "E4": 1}


def test_the_export_holds_ais_json(client, seeded):
    run = run_ais(client, seeded)
    response = client.post(f"/runs/{run['id']}/export")
    assert response.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
    assert any(name.endswith("ais.json") for name in names) and any(name.endswith("working_paper.xlsx") for name in names)


def test_the_ais_sample_opens_with_its_planted_problems(client):
    made = client.post("/samples/ais_trades").json()
    assert made["made"] and made["case"]["firm_ref"] == "SAMPLE" and made["case"]["workflow"] == "ais_trades"
    assert made["case"]["consent"]["data_categories"] == ["broker_statements", "tax_statements"]
    run = client.get(f"/runs/{made['run_id']}").json()
    assert run["exceptions_by_code"] == {"E33": 2, "E34": 1, "E4": 1}
    assert client.post("/samples/ais_trades").json()["made"] is False


def test_the_shipped_ais_sample_is_the_seeded_tradebooks_and_the_test_pack_sales(seeded):
    shipped = dict(samples.SAMPLES["ais_trades"].files())
    expected = {name: (seeded / name).read_bytes() for name in ais_samples.TRADEBOOKS}
    expected[ais_samples.SALES_FILE] = ais_samples.sales_file()
    assert shipped == expected, "copy testpack/out/ais's three files to arth_service/sample_files/ais_trades again"
