"""The foreign tax credit on dividends from abroad (FTC: rule 128 to 2025-26, rule 76 from 2026-27),
and the CA's inputs it needs: the rate of Indian tax and each country's treaty rate.

The sample case (testpack/fsi_samples.py) gives both, as a CA would: 31.2% and the US treaty's 25%.
"""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import load_workbook

from arth_engine import cli
from arth_engine.errors import CaseFileError
from arth_engine.export import formula_check
from arth_engine.local import load_case, local_ports
from arth_engine.model import CaseInput
from arth_engine.outputs import write_all
from arth_engine.packs import FSI_DIVIDENDS
from arth_engine.runner import run
from arth_engine.workflow import check_ca_inputs

import fsi_samples  # testpack is on the path (conftest.py)
from fsi_samples import CASE, DIVIDENDS, RATES

HEADER = DIVIDENDS.split(b"\n", 1)[0] + b"\n"


def make_case(folder: Path, *, dividends: bytes = DIVIDENDS, rates: bytes = RATES, **changes) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "dividends.csv").write_bytes(dividends)
    (folder / "sbi-tt-rates.csv").write_bytes(rates)
    (folder / "case.json").write_text(json.dumps({**CASE, **changes}), encoding="utf-8")
    return folder


def run_fsi(folder: Path):
    return run(load_case(folder), FSI_DIVIDENDS, local_ports(folder))


def credit_of(result) -> dict:
    return result.manifest["computed"]["foreign_tax"]


def test_the_credit_is_the_lower_of_the_foreign_tax_and_the_indian_tax(tmp_path):
    result = run_fsi(make_case(tmp_path / "case"))
    assert result.findings == ()
    credit = credit_of(result)
    assert credit["by_country"] == {
        "US": {
            "dividends": 2,
            "income_inr": Decimal("13261.18"),
            "foreign_tax_inr": Decimal("3315.09"),  # 10.00 x 80.0000 + 30.86 x 81.5000
            "treaty_rate": Decimal("25"),
            "creditable_inr": Decimal("3315.09"),  # both within 25%: 10.00 and 30.87, rounded up to the cent
            "above_treaty_inr": Decimal("0.00"),
            "indian_tax_inr": Decimal("4137.49"),  # 31.2% of 13,261.18 = 4,137.48816
            "credit_inr": Decimal("3315.09"),
        }
    }  # the UK withheld no tax, so it has no credit
    assert (credit["credit_inr"], credit["waiting_for"]) == (Decimal("3315.09"), [])
    assert credit["statement"] == {
        "form": "Form 67",
        "law": "rule 128, Income-tax Rules 1962",
        "due": "2027-03-31",
        "accountant_threshold": None,
        "accountant_needed_for_these": None,
    }
    lines = {line.dividend.pay_date: line for line in result.computed.credit.lines}
    weekend = lines["2025-09-15"].conversion  # tax withheld in September: the rate for 31 August, a Sunday
    assert (weekend.specified_date, weekend.rate_date, weekend.rule_id) == ("2025-08-31", "2025-08-29", "FTC")
    assert weekend.basis == "rule 128, Income-tax Rules 1962" and "last published rate" in weekend.note
    assert lines["2025-11-20"].allowed == Decimal("30.87") and lines["2025-11-20"].creditable == Decimal("30.86")
    assert result.manifest["records"]["tax_conversions"]["count"] == 2


def test_at_a_lower_rate_of_indian_tax_the_credit_is_the_indian_tax(tmp_path):
    inputs = dict(fsi_samples.CA_INPUTS, indian_tax_rate="20.8")
    credit = credit_of(run_fsi(make_case(tmp_path / "case", ca_inputs=inputs)))
    us = credit["by_country"]["US"]
    assert (us["indian_tax_inr"], us["credit_inr"]) == (Decimal("2758.33"), Decimal("2758.33"))  # 2,758.32544


def test_tax_above_the_treaty_rate_gets_no_credit_and_raises_e14(tmp_path):
    over = DIVIDENDS.replace(b"USD,40.00,10.00", b"USD,40.00,12.00")  # 30%, as without a W-8BEN
    folder = make_case(tmp_path / "case", dividends=over)
    result = run_fsi(folder)
    (finding,) = result.findings
    assert (finding.code, finding.severity, finding.check_id) == ("E14", "medium", "FTC-TREATY-LIMIT")
    assert "12.00 USD is 30.00% of the gross 40.00" in finding.detail["what"]
    assert (finding.detail["withheld"], finding.detail["allowed"]) == (Decimal("12.00"), Decimal("10.00"))
    assert [line["row"] for line in finding.detail["lines"]] == [2]
    us = credit_of(result)["by_country"]["US"]
    assert us["foreign_tax_inr"] == Decimal("3475.09")  # 12.00 x 80 = 960.00, plus 2,515.09
    assert (us["creditable_inr"], us["above_treaty_inr"]) == (Decimal("3315.09"), Decimal("160.00"))
    assert us["credit_inr"] == Decimal("3315.09")

    checked = write_all(result, load_case(folder), tmp_path / "out")
    assert checked.status == ("passed" if formula_check.find_libreoffice() else "skipped"), checked.problems
    paper = load_workbook(tmp_path / "out" / "working_paper.xlsx")
    exceptions = [[cell.value for cell in row] for row in paper["Exceptions"].iter_rows(min_row=2)]
    assert exceptions[0][:2] == ["E14", "medium"] and exceptions[0][3] == "dividends.csv row 2 (tax withheld)"
    assert paper["Withheld"]["J2"].value == "=ROUNDUP(F2*I2/100,2)" and paper["Withheld"]["K2"].value == "=MIN(G2,J2)"


def test_without_the_cas_inputs_the_credit_waits_and_says_what_to_give(tmp_path):
    folder = make_case(tmp_path / "case", ca_inputs=None)
    result = run_fsi(folder)
    by_check = {finding.check_id: finding for finding in result.findings}
    assert sorted(by_check) == ["FTC-INDIAN-RATE", "FTC-TREATY-RATE"]
    assert by_check["FTC-INDIAN-RATE"].id != by_check["FTC-TREATY-RATE"].id  # the same two dividends, two findings
    indian = by_check["FTC-INDIAN-RATE"].detail["what"]
    assert "give the rate of Indian tax on this income as the CA input indian_tax_rate" in indian
    assert "as the CA input treaty_rate.US" in by_check["FTC-TREATY-RATE"].detail["what"]
    assert all(len(finding.record_ids) == 2 for finding in result.findings)
    credit = credit_of(result)
    assert credit["waiting_for"] == ["indian_tax_rate", "treaty_rate.US"]
    assert (credit["foreign_tax_inr"], credit["creditable_inr"], credit["credit_inr"]) == (Decimal("3315.09"), None, None)
    assert result.manifest["ca_inputs"] == {}

    checked = write_all(result, load_case(folder), tmp_path / "out")
    if formula_check.find_libreoffice():
        assert (checked.status, checked.checked) == ("passed", 14), checked.problems  # no credit formulas yet
    paper = load_workbook(tmp_path / "out" / "working_paper.xlsx")
    assert paper["Credit"]["C1"].value == "waits for the CA input indian_tax_rate"
    assert paper["Credit"]["I6"].value is None
    assert paper["Cover"]["B10"].value.startswith("Waits for the CA's inputs (indian_tax_rate, treaty_rate.US)")


def test_the_cas_inputs_enter_the_manifest_and_a_changed_one_makes_a_new_run(tmp_path):
    first = run_fsi(make_case(tmp_path / "one"))
    assert first.manifest["ca_inputs"] == {"indian_tax_rate": "31.2", "treaty_rate.US": "25"}
    assert any("2 CA inputs recorded" in note for stage, note in first.stages if stage == "intake")
    other = run_fsi(make_case(tmp_path / "two", ca_inputs=dict(fsi_samples.CA_INPUTS, indian_tax_rate="31.20")))
    assert other.manifest_sha256 != first.manifest_sha256  # the CA wrote it differently: recorded as written
    assert credit_of(other)["credit_inr"] == credit_of(first)["credit_inr"]


@pytest.mark.parametrize(
    ("inputs", "refused"),
    [
        ({"indian_tax_rate": "31.2%"}, "give a percentage such as 31.2"),
        ({"indian_tax_rate": "101"}, "a percentage cannot be more than 100"),
        ({"treaty_rate.US": "0.12345"}, "with at most four decimals"),
        ({"treaty_rate.usa": "25"}, "'treaty_rate.usa' is not a CA input the fsi_dividends workflow takes"),
        ({"dtaa": "25"}, "(it takes indian_tax_rate, treaty_rate.<country>)"),
    ],
)
def test_a_ca_input_is_checked_before_anything_runs(tmp_path, inputs, refused):
    with pytest.raises(CaseFileError, match=refused.replace("(", r"\(").replace(")", r"\)").replace(".", r"\.")):
        run_fsi(make_case(tmp_path / "case", ca_inputs=inputs))


def test_case_json_gives_each_ca_input_as_a_string(tmp_path):
    with pytest.raises(CaseFileError, match="ca_inputs must map each name to its value in a string"):
        load_case(make_case(tmp_path / "case", ca_inputs={"indian_tax_rate": 31.2}))


def test_the_same_ca_input_twice_is_refused():
    case = CaseInput(firm_ref="F", case_ref="C", tax_year="2025-26", consent=None, documents=())
    given = (("indian_tax_rate", "30"), ("indian_tax_rate", "31.2"))
    with pytest.raises(CaseFileError, match="the CA input indian_tax_rate is given twice"):
        check_ca_inputs(FSI_DIVIDENDS, given, f"case {case.case_ref}")


def test_from_2026_27_the_credit_follows_rule_76_and_form_44(tmp_path):
    dividends = HEADER + (
        b"2026-07-15,Example Software Inc,US0000000001,US,USD,1000.00,250.00\n"
        b"2026-08-20,Example Software Inc,US0000000001,US,USD,4000.00,1000.00\n"
    )
    rates = b"date,currency,rate\n2026-06-30,USD,85.0000\n2026-07-31,USD,86.0000\n"
    result = run_fsi(make_case(tmp_path / "case", dividends=dividends, rates=rates, tax_year="2026-27"))
    credit = credit_of(result)
    assert (credit["foreign_tax_inr"], credit["income_inr"]) == (Decimal("107250.00"), Decimal("429000.00"))
    assert (credit["indian_tax_inr"], credit["credit_inr"]) == (Decimal("133848.00"), Decimal("107250.00"))
    assert credit["statement"] == {
        "form": "Form 44",
        "law": "rule 76, Income-tax Rules 2026",
        "due": "2028-03-31",
        "accountant_threshold": Decimal("100000.00"),
        "accountant_needed_for_these": True,  # Rs 1,07,250 of foreign tax: at least Rs 1,00,000
    }
    bases = {rule["id"]: rule["basis"] for rule in result.manifest["rules"]}
    assert bases == {
        "FSI-DIVIDENDS": "Schedule FSI of the income-tax return: income from outside India, by source country",
        "FTC": "rule 76, Income-tax Rules 2026",
        "FX-SBI-TT": "rule 206, Income-tax Rules 2026",
    }


def test_with_no_tax_withheld_there_is_nothing_to_credit_and_nothing_to_give(tmp_path):
    only_uk = HEADER + DIVIDENDS.splitlines(keepends=True)[3]
    folder = make_case(tmp_path / "case", dividends=only_uk, ca_inputs=None)
    result = run_fsi(folder)
    credit = credit_of(result)
    assert result.findings == () and credit["waiting_for"] == []
    assert (credit["dividends"], credit["credit_inr"], credit["by_country"]) == (0, Decimal("0.00"), {})
    write_all(result, load_case(folder), tmp_path / "out")
    paper = load_workbook(tmp_path / "out" / "working_paper.xlsx")
    assert paper["Credit"]["A6"].value == "No foreign tax to credit."
    assert paper["Cover"]["B10"].value == "No tax was withheld abroad on these dividends, so there is no credit to claim."


def test_the_command_line_shows_the_inputs_and_the_credit(tmp_path, capsys):
    folder, out = make_case(tmp_path / "case"), tmp_path / "out"
    assert cli.main(["run", str(folder), "--out", str(out), "--pack", "fsi_dividends"]) == 0
    printed = capsys.readouterr().out
    assert "CA inputs: indian_tax_rate 31.2, treaty_rate.US 25" in printed
    assert "Foreign tax credit under rule 128, Income-tax Rules 1962, claimed in Form 67" in printed
    assert "Indian tax at 31.2%: ₹4,137.49; credit ₹3,315.09" in printed
    assert "Credit: ₹3,315.09; Form 67 is due by 2027-03-31 if the return is filed on time" in printed
    stored = json.loads((out / "dividends.json").read_text(encoding="utf-8"))
    assert stored["foreign_tax"]["lines"][0]["creditable_rupees"] == "800.00"
