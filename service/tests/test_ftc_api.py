"""The foreign tax credit through the API: the CA gives the rate of Indian tax and each treaty rate as
CA inputs, a run records them, and two clicks lead from a country's credit to the statement row and the
rate row behind each dividend's tax (made-up files, testpack/fsi_samples.py)."""
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "testpack"))

import fsi_samples  # noqa: E402

from arth_service.main import create_app  # noqa: E402

CASE = {"firm_ref": "FIRM-DEMO", "case_ref": "SYN-FTC-001", "tax_year": "2025-26", "origin": "synthetic",
        "workflow": "fsi_dividends"}  # fmt: skip


@pytest.fixture
def client(tmp_path) -> TestClient:
    return TestClient(create_app(tmp_path / "data"))


def case_without_inputs(client) -> str:
    case_id = client.post("/cases", json=CASE).json()["id"]
    client.post(f"/cases/{case_id}/consent", json=fsi_samples.CONSENT)
    documents = [("files", (fsi_samples.DIVIDENDS_FILE, fsi_samples.DIVIDENDS, "text/csv"))]
    assert client.post(f"/cases/{case_id}/documents", files=documents).status_code == 200
    rates = {"file": (fsi_samples.RATES_FILE, fsi_samples.RATES, "text/csv")}
    assert client.put(f"/cases/{case_id}/references/{fsi_samples.RATES_KIND}", files=rates).status_code == 200
    return case_id


def put_inputs(client, case_id: str, inputs: dict):
    return client.put(f"/cases/{case_id}/ca_inputs", json={"ca_inputs": inputs})


def test_the_workflows_say_which_ca_inputs_they_take(client):
    listed = {item["id"]: item for item in client.get("/workflows").json()}
    assert [spec["name"] for spec in listed["fsi_dividends"]["ca_inputs"]] == ["indian_tax_rate", "treaty_rate.<country>"]
    assert all(spec["unit"] == "%" and spec["help"] for spec in listed["fsi_dividends"]["ca_inputs"])
    assert all(listed[other]["ca_inputs"] == [] for other in ("itr3_fno", "funds_ledger", "ledger_bank"))


def test_without_the_cas_inputs_the_credit_waits_and_the_exceptions_say_what_to_give(client):
    case_id = case_without_inputs(client)
    run = client.post(f"/cases/{case_id}/runs").json()
    assert (run["exceptions_by_code"], run["ca_inputs"]) == ({"E14": 2}, {})
    assert run["foreign_tax"]["waiting_for"] == ["indian_tax_rate", "treaty_rate.US"]
    figures = {figure["field"]: figure["amount"] for figure in run["figures"]}
    assert (figures["foreign_tax.country.US"], figures["foreign_tax.credit_inr"]) == (None, None)
    listed = client.get(f"/runs/{run['id']}/exceptions").json()["exceptions"]
    assert all(item["detail"]["lines"][0]["role"] == "tax withheld" for item in listed)

    assert put_inputs(client, case_id, fsi_samples.CA_INPUTS).json()["ca_inputs"] == fsi_samples.CA_INPUTS
    again = client.post(f"/cases/{case_id}/runs").json()
    assert again["id"] != run["id"] and again["exceptions_by_code"] == {}
    assert again["ca_inputs"] == {"indian_tax_rate": "31.2", "treaty_rate.US": "25"}
    credit = again["foreign_tax"]
    assert (credit["credit_inr"], credit["foreign_tax_inr"], credit["indian_tax_inr"]) == ("3315.09", "3315.09", "4137.49")
    assert credit["statement"]["form"] == "Form 67" and credit["statement"]["due"] == "2027-03-31"


def test_a_bad_ca_input_is_refused_and_the_case_keeps_what_it_had(client):
    case_id = case_without_inputs(client)
    assert put_inputs(client, case_id, fsi_samples.CA_INPUTS).status_code == 200
    refused = put_inputs(client, case_id, {"indian_tax_rate": "31.2%"})
    assert refused.status_code == 422 and "give a percentage such as 31.2" in refused.json()["detail"]
    unknown = put_inputs(client, case_id, {"surcharge": "10"})
    assert unknown.status_code == 422 and "(it takes indian_tax_rate, treaty_rate.<country>)" in unknown.json()["detail"]
    assert client.get(f"/cases/{case_id}").json()["ca_inputs"] == fsi_samples.CA_INPUTS
    assert put_inputs(client, case_id, {}).json()["ca_inputs"] == {}  # an empty set clears them


def test_a_workflow_that_takes_no_ca_inputs_refuses_them(client):
    case_id = client.post("/cases", json=dict(CASE, workflow="itr3_fno")).json()["id"]
    refused = put_inputs(client, case_id, {"indian_tax_rate": "31.2"})
    assert refused.status_code == 422
    assert "not a CA input the itr3_fno workflow takes (it takes none)" in refused.json()["detail"]


def test_two_clicks_from_a_countrys_credit_to_the_statement_row_and_the_rate_row(client):
    case_id = case_without_inputs(client)
    put_inputs(client, case_id, fsi_samples.CA_INPUTS)
    run = client.post(f"/cases/{case_id}/runs").json()
    us = next(figure for figure in run["figures"] if figure["field"] == "foreign_tax.country.US")
    first = client.get(f"/values/{us['id']}/evidence").json()
    assert [rule["id"] for rule in first["rules"]] == ["FTC"] and first["waiting_for"] == []
    assert first["figures"] == {
        "dividends": 2, "income_inr": "13261.18", "foreign_tax_inr": "3315.09", "creditable_inr": "3315.09",
        "above_treaty_inr": "0.00", "indian_tax_inr": "4137.49", "credit_inr": "3315.09", "treaty_rate": "25",
    }  # fmt: skip
    assert [(line["pay_date"], line["withheld"], line["allowed"]) for line in first["lines"]] == [
        ("2025-09-15", "10.00", "10.00"),
        ("2025-11-20", "30.86", "30.87"),
    ]
    september = client.get(f"/values/{first['next'][0]}/evidence").json()
    assert september["value"]["field"] == "tax_conversion" and september["value"]["amount"] == "800.00"
    assert (september["conversion"]["specified_date"], september["conversion"]["rate_date"]) == ("2025-08-31", "2025-08-29")
    assert september["rate"] == {"file": "sbi-tt-rates.csv", "row": 2, "date": "2025-08-29", "value": "80.0000"}
    treaty = {"treaty_rate": "25", "allowed": "10.00", "creditable": "10.00", "creditable_rupees": "800.00"}
    assert september["treaty"] == treaty
    source = september["dividend"]["source"]
    assert (source["file"], source["row"], source["cells"]["tax_withheld"]) == ("dividends.csv", 2, "10.00")
    total = client.get(f"/values/{run['id']}~foreign_tax.credit_inr/evidence").json()
    assert total["value"]["amount"] == "3315.09" and len(total["lines"]) == 2
    assert client.get(f"/values/{run['id']}~foreign_tax.country.GB/evidence").status_code == 404  # no tax withheld there
