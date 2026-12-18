"""A CA's decision changes what counts: rejecting an exception reverses what its check set aside.

Accepted and noted leave the check's treatment as it is, and the last decision on an exception is
the one that counts. Every decision is an input, so any decision gives a new run hash. The files are
made up: the seeded F&O case of make_pack.py, and the dividends of fsi_samples.py and pdf_samples.py.
"""
from __future__ import annotations

import json
from pathlib import Path

from openpyxl import load_workbook

from arth_engine import cli
from arth_engine.local import load_case, local_ports
from arth_engine.outputs import write_all
from arth_engine.packs import FSI_DIVIDENDS, ITR3_FNO
from arth_engine.runner import run

import fsi_samples  # testpack is on the path (conftest.py)
import make_pack
import pdf_samples

HEADER, *LINES = fsi_samples.DIVIDENDS.decode("utf-8").splitlines(keepends=True)
TWICE = (HEADER + LINES[0] + "".join(LINES)).encode("utf-8")  # the September dividend listed twice
BOTH = {"dividends.csv": fsi_samples.DIVIDENDS, "statement.pdf": pdf_samples.STATEMENT}


def decision(exception_id: str, verdict: str) -> dict:
    return {"exception_id": exception_id, "decision": verdict, "note": "reviewed", "reviewer_ref": "CA-1"}


def fsi_run(folder: Path, files: dict[str, bytes], decisions: list[dict] = ()):
    folder.mkdir(parents=True, exist_ok=True)
    for name, blob in files.items():
        (folder / name).write_bytes(blob)
    (folder / fsi_samples.RATES_FILE).write_bytes(fsi_samples.RATES)
    case = dict(fsi_samples.CASE, documents=list(files), decisions=list(decisions))
    (folder / "case.json").write_text(json.dumps(case), encoding="utf-8")
    return run(load_case(folder), FSI_DIVIDENDS, local_ports(folder))


def us(result) -> str:
    return str(result.manifest["computed"]["dividends"]["by_country"]["US"]["gross_inr"])


def september(result):
    return next(item for item in result.findings if item.code == "E4" and item.detail["pay_date"] == "2025-09-15")


def test_rejecting_a_duplicate_across_files_counts_every_copy(tmp_path):
    first = fsi_run(tmp_path / "case", BOTH)
    assert us(first) == "13261.18" and len(first.counted_records) == 3
    second = fsi_run(tmp_path / "case", BOTH, [decision(september(first).id, "rejected")])
    assert us(second) == "16461.18"  # the September dividend counted from both files: 3,200.00 more
    assert len(second.counted_records) == 4 and second.manifest_sha256 != first.manifest_sha256
    assert "1 rejected exception(s) reverse what their checks set aside" in dict(second.stages)["review"]


def test_accepting_or_noting_changes_no_figure_but_makes_a_new_run(tmp_path):
    first = fsi_run(tmp_path / "open", BOTH)
    for verdict in ("accepted", "noted"):
        decided = fsi_run(tmp_path / verdict, BOTH, [decision(september(first).id, verdict)])
        assert us(decided) == "13261.18" and len(decided.counted_records) == 3
        assert decided.manifest_sha256 != first.manifest_sha256


def test_rejecting_lines_repeated_in_one_file_counts_them_once(tmp_path):
    first = fsi_run(tmp_path / "case", {"dividends.csv": TWICE})
    (finding,) = first.findings
    assert us(first) == "16461.18" and finding.detail["excluded"] == []
    assert len(finding.detail["excluded_if_rejected"]) == 1
    second = fsi_run(tmp_path / "case", {"dividends.csv": TWICE}, [decision(finding.id, "rejected")])
    assert us(second) == "13261.18" and second.excluded_record_ids == frozenset(finding.detail["excluded_if_rejected"])


def test_the_last_decision_on_an_exception_counts(tmp_path):
    exception_id = september(fsi_run(tmp_path / "open", BOTH)).id
    accepted_last = [decision(exception_id, "rejected"), decision(exception_id, "accepted")]
    rejected_last = [decision(exception_id, "accepted"), decision(exception_id, "rejected")]
    assert us(fsi_run(tmp_path / "a", BOTH, accepted_last)) == "13261.18"
    assert us(fsi_run(tmp_path / "b", BOTH, rejected_last)) == "16461.18"


def test_a_decision_on_an_exception_the_run_does_not_have_changes_no_figure(tmp_path):
    result = fsi_run(tmp_path / "case", BOTH, [decision("0" * 64, "rejected")])
    assert us(result) == "13261.18" and len(result.manifest["decisions"]) == 1


def test_rejecting_a_duplicate_trade_counts_both_rows(tmp_path):
    make_pack.build(tmp_path / "pack")
    folder = tmp_path / "pack" / "seeded"
    first = run(load_case(folder), ITR3_FNO, local_ports(folder))
    (duplicate,) = [finding for finding in first.findings if finding.check_id == "R2"]
    assert (len(first.counted_records), len(first.records)) == (125, 126)
    case = json.loads((folder / "case.json").read_text(encoding="utf-8"))
    case["decisions"] = [decision(duplicate.id, "rejected")]
    (folder / "case.json").write_text(json.dumps(case), encoding="utf-8")
    second = run(load_case(folder), ITR3_FNO, local_ports(folder))
    assert len(second.counted_records) == 126 and second.excluded_record_ids == frozenset()
    # The duplicate is a second buy of 75 NIFTY puts: counted, it has no sale, so it stays open (E13).
    assert (len(first.computed.open_positions), len(second.computed.open_positions)) == (0, 1)
    assert sorted(finding.code for finding in second.findings) == ["E13", "E4"]


def test_the_working_paper_and_the_command_line_show_the_decision(tmp_path, capsys):
    first = fsi_run(tmp_path / "case", BOTH)
    folder = tmp_path / "case"
    result = fsi_run(folder, BOTH, [decision(september(first).id, "rejected")])
    write_all(result, load_case(folder), tmp_path / "out")
    paper = load_workbook(tmp_path / "out" / "working_paper.xlsx")
    rows = list(paper["Exceptions"].iter_rows(min_row=2, values_only=True))
    rejected = next(row for row in rows if row[5] == "rejected")
    assert rejected[3] == "dividends.csv row 2 (counted); statement.pdf page 1, line 7 (counted)"
    assert paper["Dividends"].max_row == 5  # the header and four dividends counted
    assert cli.main(["run", str(folder), "--pack", "fsi_dividends", "--out", str(tmp_path / "cli")]) == 0
    assert "USD 40.00, 2 copies, 0 set aside (CA: rejected)" in capsys.readouterr().out
