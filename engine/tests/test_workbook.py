"""The working paper: live formulas over source-tagged rows, recalculated to the engine's figures."""

import pytest
from openpyxl import load_workbook

from arth_engine.export import formula_check
from arth_engine.kernel.ids import short
from arth_engine.local import load_case, local_ports
from arth_engine.packs import ITR3_FNO
from arth_engine.packs.capital_markets import workbook
from arth_engine.runner import run

needs_libreoffice = pytest.mark.skipif(formula_check.find_libreoffice() is None, reason="LibreOffice is not installed")


def build(case_dir, path):
    case = load_case(case_dir)
    result = run(case, ITR3_FNO, local_ports(case_dir))
    return result, workbook.write(result, case.firm_ref, case.case_ref, case.tax_year, path)


def test_the_same_run_writes_the_same_bytes(packs, tmp_path):
    build(packs / "clean", tmp_path / "a.xlsx")
    build(packs / "clean", tmp_path / "b.xlsx")
    assert (tmp_path / "a.xlsx").read_bytes() == (tmp_path / "b.xlsx").read_bytes()


def test_every_schedule_figure_is_a_formula(packs, tmp_path):
    _, checkpoints = build(packs / "seeded", tmp_path / "paper.xlsx")
    sheets = load_workbook(tmp_path / "paper.xlsx")
    assert len(checkpoints) == 12
    for sheet, cell, _ in checkpoints:
        formula = sheets[sheet][cell].value
        assert isinstance(formula, str) and formula.startswith("="), f"{sheet}!{cell} holds {formula!r}"
        assert all(name in ("ROUND", "SUMIFS", "SUM", "IF") for name in _functions(formula)), formula


def _functions(formula: str) -> list[str]:
    import re

    return re.findall(r"([A-Z]+)\(", formula)


def test_trades_tab_names_each_trades_file_and_row_and_marks_the_duplicate(packs, tmp_path):
    result, _ = build(packs / "seeded", tmp_path / "paper.xlsx")
    rows = list(load_workbook(tmp_path / "paper.xlsx")["Trades"].iter_rows(min_row=2, values_only=True))
    assert len(rows) == len(result.records)
    by_id = {row[0]: row for row in rows}
    for trade in result.records:
        row = by_id[short(trade.id)]
        assert row[1].startswith("tradebook-") and row[3] == trade.source.row and row[4] == trade.trade_id
    assert sum(1 for row in rows if row[15] == "set aside (E4)") == 1


@needs_libreoffice
def test_libreoffice_recalculates_the_working_paper_to_the_engines_figures(packs, tmp_path):
    _, checkpoints = build(packs / "clean", tmp_path / "paper.xlsx")
    checked = formula_check.check(tmp_path / "paper.xlsx", checkpoints)
    assert checked.status == "passed", checked.problems
    assert checked.checked == 12


@needs_libreoffice
def test_the_formula_check_fails_a_workbook_that_adds_up_the_wrong_rows(packs, tmp_path):
    result, checkpoints = build(packs / "clean", tmp_path / "paper.xlsx")
    sheets = load_workbook(tmp_path / "paper.xlsx")
    gross = next(cell for sheet, cell, value in checkpoints if sheet == "BP" and value == result.computed.totals["fo"]["realised_pnl"])
    sheets["BP"][gross] = sheets["BP"][gross].value.replace('"fo"', '"equity_intraday"')
    sheets.save(tmp_path / "tampered.xlsx")
    checked = formula_check.check(tmp_path / "tampered.xlsx", checkpoints)
    assert checked.status == "failed"
    assert any(f"BP!{gross}" in problem for problem in checked.problems)


def test_without_libreoffice_the_check_says_it_was_skipped(packs, tmp_path, monkeypatch):
    _, checkpoints = build(packs / "clean", tmp_path / "paper.xlsx")
    monkeypatch.setattr(formula_check, "find_libreoffice", lambda: None)
    assert formula_check.check(tmp_path / "paper.xlsx", checkpoints).status == "skipped"


def test_values_from_unconfirmed_rules_are_labelled_awaiting_ca_confirmation(packs, tmp_path):
    """Demo check 6: no CA has confirmed the P&L and turnover rules yet, and the paper says so."""
    build(packs / "clean", tmp_path / "paper.xlsx")
    sheets = load_workbook(tmp_path / "paper.xlsx")
    for name in ("BP", "CG"):
        assert sheets[name]["A2"].value.startswith("Awaiting CA confirmation")
