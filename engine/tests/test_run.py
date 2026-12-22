import json
import shutil
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import make_pack
import pytest

from arth_engine import cli
from arth_engine.errors import CaseFileError, ConsentMissing, DuplicateDocument, InvariantBroken, UnknownLayout
from arth_engine.local import load_case, local_ports
from arth_engine.packs import ITR3_FNO
from arth_engine.runner import run


def run_case(case_dir: Path):
    return run(load_case(case_dir), ITR3_FNO, local_ports(case_dir))


def copy_case(packs: Path, tmp_path: Path, name: str = "clean") -> Path:
    target = tmp_path / f"copy-of-{name}"
    shutil.copytree(packs / name, target)
    return target


def edit_case_json(case_dir: Path, change) -> None:
    path = case_dir / "case.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


# Week 1, done when: canonical trades, each with its source row, and two runs give the same hash.


def test_two_runs_give_the_same_hash(packs):
    assert run_case(packs / "clean").manifest_sha256 == run_case(packs / "clean").manifest_sha256


def test_hash_does_not_depend_on_folder_or_file_names(packs, tmp_path):
    copy = copy_case(packs, tmp_path)
    (copy / make_pack.EQ_FILE).rename(copy / "renamed-eq.csv")
    edit_case_json(copy, lambda data: data.update(documents=["renamed-eq.csv", make_pack.FO_FILE]))
    assert run_case(copy).manifest_sha256 == run_case(packs / "clean").manifest_sha256


def test_one_changed_price_changes_the_hash(packs, tmp_path):
    copy = copy_case(packs, tmp_path)
    path = copy / make_pack.EQ_FILE
    lines = path.read_bytes().decode("utf-8").split("\n")
    cells = lines[1].split(",")
    cells[9] = cells[9][:-1] + ("1" if cells[9][-1] != "1" else "2")
    lines[1] = ",".join(cells)
    path.write_bytes("\n".join(lines).encode("utf-8"))
    assert run_case(copy).manifest_sha256 != run_case(packs / "clean").manifest_sha256


def test_every_trade_walks_back_to_its_source_row(packs):
    result = run_case(packs / "clean")
    raw_by_id = {row.id: row for row in result.raw_rows}
    names = {document.sha256: document.name for document in result.documents}
    assert len(result.records) == len(result.raw_rows) > 100
    for trade in result.records:
        raw = raw_by_id[trade.raw_row_id]
        assert raw.source == trade.source
        assert trade.source.document_sha256 in names
        assert raw.cell("trade_id") == trade.trade_id
        assert Decimal(raw.cell("quantity")) == trade.quantity  # the file says 75.000000; the trade holds 75
        assert Decimal(raw.cell("price")) == trade.price


def test_trades_and_expiries_fall_on_trading_days(packs):
    from datetime import date

    result = run_case(packs / "clean")
    for trade in result.records:
        for text in filter(None, (trade.trade_date, trade.expiry_date)):
            day = date.fromisoformat(text)
            assert day.weekday() < 5 and day not in make_pack.HOLIDAYS, f"{text} is not a trading day"


def test_generator_is_byte_for_byte_repeatable(tmp_path):
    make_pack.build(tmp_path / "a")
    make_pack.build(tmp_path / "b")
    for name in ("clean", "seeded"):
        for file in sorted((tmp_path / "a" / name).iterdir()):
            assert file.read_bytes() == (tmp_path / "b" / name / file.name).read_bytes()


# Planted problems


def test_clean_pack_raises_nothing(packs):
    assert run_case(packs / "clean").findings == ()


def test_seeded_pack_raises_e4_for_the_planted_duplicate(packs):
    expected = json.loads((packs / "seeded" / "expected.json").read_text(encoding="utf-8"))
    planted = next(problem for problem in expected["planted"] if problem["must_raise"] == "E4")
    result = run_case(packs / "seeded")
    (finding,) = [finding for finding in result.findings if finding.code == "E4"]
    assert finding.detail["rows"] == planted["lines"]
    assert finding.detail["trade_id"] == planted["trade_id"]
    assert finding.severity == "medium"
    assert len(result.counted_records) == len(result.records) - 1


def test_seeded_pack_lists_all_six_planted_problems(packs):
    expected = json.loads((packs / "seeded" / "expected.json").read_text(encoding="utf-8"))
    assert [problem["must_raise"] for problem in expected["planted"]] == ["E1", "E4", "E5", "E11", "E9", "E14"]


# Week 2, done when (in part): P&L and turnover equal the values worked out without the engine.


def assert_pnl_matches_expected(case_dir: Path) -> None:
    expected = json.loads((case_dir / "expected.json").read_text(encoding="utf-8"))["pnl"]
    totals = run_case(case_dir).computed.totals
    assert set(totals) == set(expected)
    for bucket, figures in expected.items():
        for name, value in figures.items():
            assert Decimal(str(totals[bucket][name])) == Decimal(str(value)), f"{bucket} {name}"


def test_clean_pack_pnl_and_turnover_equal_the_generators_own_figures(packs):
    assert_pnl_matches_expected(packs / "clean")


def test_seeded_pack_counts_the_duplicate_row_once_in_pnl(packs):
    assert_pnl_matches_expected(packs / "seeded")
    assert run_case(packs / "seeded").computed.totals == run_case(packs / "clean").computed.totals


def test_clean_pack_leaves_nothing_open_and_no_sale_without_a_purchase(packs):
    pnl = run_case(packs / "clean").computed
    assert pnl.open_positions == () and pnl.unmatched_sales == ()
    assert {match.bucket for match in pnl.matches} == {"fo", "equity_intraday", "equity_delivery"}


def test_manifest_carries_the_rules_and_the_totals(packs):
    manifest = run_case(packs / "clean").manifest
    assert manifest["format"] == "arthtrace.manifest/0.7"
    assert manifest["references"] == []  # this workflow reads no reference data
    assert [rule["id"] for rule in manifest["rules"]] == ["PNL-FIFO", "TURNOVER-ICAI"]
    assert all(len(rule["params_sha256"]) == 64 and rule["ca_confirmed"] is False for rule in manifest["rules"])
    assert manifest["records"]["pnl_matches"]["count"] > 0
    assert set(manifest["computed"]) == {"fo", "equity_intraday", "equity_delivery"}


# The kernel runs only what the pack declares (shared-engine plan, step 2)


def test_a_pack_without_r2_runs_no_duplicate_check(packs):
    no_checks = replace(ITR3_FNO, checks=())
    result = run(load_case(packs / "seeded"), no_checks, local_ports(packs / "seeded"))
    assert result.manifest["checks"] == [{"id": "HOLDER-MATCH", "version": "0.1.0"}]  # the kernel's, on every workflow
    assert len(result.counted_records) == len(result.records)  # nothing set aside, so the copy counts twice
    # The extra copy is left open at year end, so E13 replaces the E4 that R2 would have raised.
    assert [finding.code for finding in result.findings] == ["E13"]
    assert len(result.computed.open_positions) == 1


def test_a_pack_cannot_reuse_a_kernel_record_group_name(packs):
    clashing = replace(ITR3_FNO, record_group="raw_rows")
    with pytest.raises(InvariantBroken):
        run(load_case(packs / "clean"), clashing, local_ports(packs / "clean"))


def test_a_computation_cannot_reuse_the_records_group_name(packs):
    def compute(trades, case, references):
        return replace(ITR3_FNO.compute(trades, case, references), groups={"trades": ()})

    with pytest.raises(InvariantBroken):
        run(load_case(packs / "clean"), replace(ITR3_FNO, compute=compute), local_ports(packs / "clean"))


# The run stops, and says why


def test_missing_consent_stops_the_run(packs, tmp_path):
    copy = copy_case(packs, tmp_path)
    edit_case_json(copy, lambda data: data.pop("consent"))
    with pytest.raises(ConsentMissing):
        run_case(copy)


def test_withdrawn_consent_stops_the_run(packs, tmp_path):
    copy = copy_case(packs, tmp_path)
    edit_case_json(copy, lambda data: data["consent"].update(withdrawn_at="2026-12-20T10:00:00+05:30"))
    with pytest.raises(ConsentMissing):
        run_case(copy)


def test_pan_as_case_reference_is_refused(packs, tmp_path):
    copy = copy_case(packs, tmp_path)
    edit_case_json(copy, lambda data: data.update(case_ref="ABCDE1234F"))
    with pytest.raises(CaseFileError):
        run_case(copy)


def test_folder_with_only_case_json_says_files_are_missing(packs, tmp_path):
    folder = tmp_path / "empty-case"
    folder.mkdir()
    shutil.copy(packs / "clean" / "case.json", folder / "case.json")
    edit_case_json(folder, lambda data: data.pop("documents"))
    with pytest.raises(CaseFileError) as error:
        run_case(folder)
    assert "no files to read yet" in str(error.value)


def test_unknown_file_is_refused_by_name(packs, tmp_path):
    copy = copy_case(packs, tmp_path)
    (copy / "notes.csv").write_bytes(b"date,amount\n2025-04-01,10\n")
    edit_case_json(copy, lambda data: data["documents"].append("notes.csv"))
    with pytest.raises(UnknownLayout) as error:
        run_case(copy)
    assert "notes.csv" in str(error.value)


def test_same_file_twice_is_refused(packs, tmp_path):
    copy = copy_case(packs, tmp_path)
    shutil.copy(copy / make_pack.EQ_FILE, copy / "again.csv")
    edit_case_json(copy, lambda data: data["documents"].append("again.csv"))
    with pytest.raises(DuplicateDocument):
        run_case(copy)


# The command line


def test_cli_run_then_verify_then_catch_tampering(packs, tmp_path, capsys):
    out = tmp_path / "out"
    assert cli.main(["run", str(packs / "clean"), "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "Profit and loss, before charges" in printed and "Open at the end: none" in printed
    assert "Working paper: working_paper.xlsx" in printed and (out / "working_paper.xlsx").is_file()
    pnl = json.loads((out / "pnl.json").read_text(encoding="utf-8"))
    assert len(pnl["matches"]) == run_case(packs / "clean").manifest["records"]["pnl_matches"]["count"]
    assert cli.main(["verify", str(packs / "clean"), str(out)]) == 0
    assert "reproduced" in capsys.readouterr().out

    stored = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    stored["manifest"]["case"]["case_ref"] = "SOMEONE-ELSE"
    (out / "manifest.json").write_text(json.dumps(stored), encoding="utf-8")
    assert cli.main(["verify", str(packs / "clean"), str(out)]) == 1
    assert "FAILED" in capsys.readouterr().out


def test_cli_show_walks_a_trade_back_to_its_file_and_row(packs, tmp_path, capsys):
    out = tmp_path / "out"
    cli.main(["run", str(packs / "clean"), "--out", str(out)])
    capsys.readouterr()
    first = json.loads((out / "trades.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert cli.main(["show", str(out), first["id"][:12]]) == 0
    shown = capsys.readouterr().out
    assert f"row {first['source']['row']}" in shown
    assert "tradebook-" in shown


def test_cli_verify_without_a_run_is_refused_not_crashed(packs, tmp_path, capsys):
    assert cli.main(["verify", str(packs / "clean"), str(tmp_path / "nothing-here")]) == 2
    assert "run `arth run`" in capsys.readouterr().err


def test_cli_refusal_exits_with_code_2(packs, tmp_path, capsys):
    copy = copy_case(packs, tmp_path)
    edit_case_json(copy, lambda data: data.pop("consent"))
    assert cli.main(["run", str(copy), "--out", str(tmp_path / "out")]) == 2
    assert "Refused" in capsys.readouterr().err
