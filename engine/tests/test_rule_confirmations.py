"""A CA's sign-off on a rule version: it covers that version only, it is an input that makes a new run,
and it reaches the manifest, the pack's files and the working paper. Every rule a pack applies is in its
catalogue, so a CA can review and sign off everything the engine uses."""
from __future__ import annotations

import json
import shutil
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest

from arth_engine.errors import CaseFileError, InvariantBroken
from arth_engine.kernel.rules import confirm, confirmed_text
from arth_engine.local import load_case, local_ports, parse_rule_confirmations
from arth_engine.model import RuleConfirmation
from arth_engine.outputs import write_all
from arth_engine.packs import FSI_DIVIDENDS, FUNDS_LEDGER, ITR3_FNO, LEDGER_BANK
from arth_engine.packs.capital_markets.compute import fifo, turnover
from arth_engine.packs.foreign_income import compute as dividends
from arth_engine.packs.funds import compute as ledger_totals
from arth_engine.packs.india_tax import ftc, fx
from arth_engine.packs.reconciliation import compute as recon_totals
from arth_engine.packs.reconciliation import ledger_bank
from arth_engine.runner import _with_rules, run

FIFO = fifo.rule()


def sign_off(rule: dict, by: str = "CA-01", on: str = "2026-12-22", **changes) -> RuleConfirmation:
    found = RuleConfirmation(rule["id"], rule["version"], rule["params_sha256"], by, on)
    return replace(found, **changes)


def test_a_sign_off_covers_exactly_one_rule_version():
    (marked,) = confirm([FIFO], [sign_off(FIFO)])
    assert marked == dict(FIFO, ca_confirmed=True, confirmed_by="CA-01", confirmed_on="2026-12-22")
    assert confirm([FIFO], [sign_off(FIFO, params_sha256="0" * 64)]) == (FIFO,)  # changed parameters: not covered
    assert confirm([FIFO], [sign_off(FIFO, version="0.2.0")]) == (FIFO,)  # another version: not covered
    assert confirm([FIFO], [sign_off(FIFO, rule_id="TURNOVER-ICAI")]) == (FIFO,)


def test_the_earliest_sign_off_counts_and_others_are_left_alone():
    later, earlier = sign_off(FIFO, by="CA-02", on="2026-12-23"), sign_off(FIFO, by="CA-01", on="2026-12-01")
    first, second = confirm([FIFO, turnover.rule()], [later, earlier])
    assert (first["confirmed_by"], first["confirmed_on"]) == ("CA-01", "2026-12-01")
    assert second == turnover.rule() and second["ca_confirmed"] is False


def test_a_working_paper_says_who_confirmed_a_rule_and_when():
    assert confirmed_text(FIFO) == "not yet"
    assert confirmed_text(confirm([FIFO], [sign_off(FIFO)])[0]) == "yes, by CA-01 on 2026-12-22"
    assert confirmed_text(dict(FIFO, ca_confirmed=True)) == "yes"


def test_sign_offs_in_a_case_file_are_checked():
    good = {"rule_id": "PNL-FIFO", "version": "0.1.0", "params_sha256": FIFO["params_sha256"],
            "confirmed_by": "123456", "confirmed_on": "2026-12-22", "note": " reviewed with the client's CA "}  # fmt: skip
    (parsed,) = parse_rule_confirmations([good], "case.json")
    assert parsed == RuleConfirmation("PNL-FIFO", "0.1.0", FIFO["params_sha256"], "123456", "2026-12-22",
                                      "reviewed with the client's CA")  # fmt: skip
    assert parse_rule_confirmations(None, "case.json") == ()
    refusals = {
        "never a name": dict(good, confirmed_by="Asha Verma"),
        "parameter hash": dict(good, params_sha256="abc"),
        "YYYY-MM-DD": dict(good, confirmed_on="22/12/2026"),
        "version": dict(good, version="latest"),
        "rule's id": dict(good, rule_id="pnl fifo"),
        "500 characters": dict(good, note="x" * 501),
    }
    for words, item in refusals.items():
        with pytest.raises(CaseFileError, match=words):
            parse_rule_confirmations([item], "case.json")
    with pytest.raises(CaseFileError, match="must be a list"):
        parse_rule_confirmations({"PNL-FIFO": "yes"}, "case.json")


def confirmed_case(packs: Path, tmp_path: Path, confirmations: list[dict]) -> Path:
    folder = tmp_path / "case"
    shutil.copytree(packs / "clean", folder)
    data = json.loads((folder / "case.json").read_text())
    data["rule_confirmations"] = confirmations
    (folder / "case.json").write_text(json.dumps(data))
    return folder


def test_a_sign_off_is_an_input_that_reaches_the_manifest_the_files_and_the_paper(packs, tmp_path):
    plain_case = load_case(packs / "clean")
    plain = run(plain_case, ITR3_FNO, local_ports(packs / "clean"))
    entry = {"rule_id": "PNL-FIFO", "version": "0.1.0", "params_sha256": FIFO["params_sha256"],
             "confirmed_by": "CA-01", "confirmed_on": "2026-12-22"}  # fmt: skip
    folder = confirmed_case(packs, tmp_path, [entry])
    case = load_case(folder)
    result = run(case, ITR3_FNO, local_ports(folder))

    assert result.manifest_sha256 != plain.manifest_sha256  # a new input, a new run
    rules = {rule["id"]: rule for rule in result.manifest["rules"]}
    assert rules["PNL-FIFO"]["ca_confirmed"] is True and rules["PNL-FIFO"]["confirmed_by"] == "CA-01"
    assert rules["TURNOVER-ICAI"]["ca_confirmed"] is False  # nobody signed it off
    assert result.manifest["computed"] == plain.manifest["computed"]  # the figures do not change
    assert [rule["ca_confirmed"] for rule in result.computed.rules] == [True, False]  # the pack's own result

    out = tmp_path / "out"
    write_all(result, case, out)
    pnl = json.loads((out / "pnl.json").read_text())
    assert {rule["id"]: rule["ca_confirmed"] for rule in pnl["rules"]} == {"PNL-FIFO": True, "TURNOVER-ICAI": False}
    with zipfile.ZipFile(out / "working_paper.xlsx") as paper:
        text = "".join(paper.read(name).decode("utf-8") for name in paper.namelist() if name.startswith("xl/worksheets/"))
    assert "yes, by CA-01 on 2026-12-22" in text
    assert "Awaiting CA confirmation: rules TURNOVER-ICAI have not been confirmed by a CA." in text


def test_a_sign_off_for_other_parameters_changes_nothing(packs, tmp_path):
    plain = run(load_case(packs / "clean"), ITR3_FNO, local_ports(packs / "clean"))
    stale = {"rule_id": "PNL-FIFO", "version": "0.1.0", "params_sha256": "0" * 64,
             "confirmed_by": "CA-01", "confirmed_on": "2026-01-01"}  # fmt: skip
    folder = confirmed_case(packs, tmp_path, [stale])
    result = run(load_case(folder), ITR3_FNO, local_ports(folder))
    assert result.manifest_sha256 == plain.manifest_sha256


def test_a_pack_result_must_carry_its_rules():
    with pytest.raises(InvariantBroken, match="carries no rules"):
        _with_rules(object(), (FIFO,), ITR3_FNO)


@pytest.mark.parametrize("year", ["2025-26", "2026-27"])
def test_every_rule_a_pack_applies_is_in_its_catalogue(year):
    applied = {
        ITR3_FNO: [fifo.rule(), turnover.rule()],
        FSI_DIVIDENDS: [fx.rule(year), dividends.rule(year), ftc.rule(year)],
        FUNDS_LEDGER: [ledger_totals.rule()],
        LEDGER_BANK: [ledger_bank.rule(), recon_totals.rule()],
    }
    for pack, rules in applied.items():
        listed = {(info.id, info.version, info.params_sha256) for info in pack.rule_catalog}
        for rule in rules:
            assert (rule["id"], rule["version"], rule["params_sha256"]) in listed, (pack.id, rule["id"])
        for info in pack.rule_catalog:
            assert info.basis and info.params, (pack.id, info.id)
