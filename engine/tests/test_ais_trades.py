"""The AIS against the tradebooks: every sale the tax department records, found in the client's trades.

The tradebooks' delivery sales are found as PNL-FIFO finds them, per ISIN and day, and each AIS sale pairs with the
one of its ISIN and exact quantity within five days (MATCH-AIS-TRADES): E33 a sale the AIS records that no tradebook
shows, at medium severity for a mutual fund's units, E34 a delivery sale the AIS does not list, E16 a pairing that
could go more than one way. Values never decide a pairing. AIS-TRADES-TOTALS counts and adds up both sides. The
trades are the test pack's seeded case (make_pack.py) and the AIS's sales testpack/ais_samples.py's, made up.
"""
from __future__ import annotations

import json
import shutil
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import load_workbook

from arth_engine import cli
from arth_engine.errors import MissingInput, RowError
from arth_engine.export import formula_check
from arth_engine.kernel import maps
from arth_engine.local import load_case, local_ports
from arth_engine.outputs import write_all
from arth_engine.packs import AIS_TRADES, ITR3_FNO, PACKS
from arth_engine.packs.ais.adapters import sales_map
from arth_engine.packs.ais.adapters.sales import AisSalesTemplate
from arth_engine.packs.ais.model import isin_problem
from arth_engine.packs.capital_markets.model import Trade
from arth_engine.packs.reconciliation.ais_trades import delivery_sales
from arth_engine.runner import run

import ais_samples as samples  # testpack is on the path (conftest.py)

TRADEBOOKS = samples.TRADEBOOKS


def make_case(folder: Path, seeded: Path, sales: bytes | None = None, *, name: str = samples.SALES_FILE,
              trades: tuple[str, ...] = TRADEBOOKS, statement_map: dict | None = None) -> Path:  # fmt: skip
    folder.mkdir(parents=True, exist_ok=True)
    for tradebook in trades:
        shutil.copyfile(seeded / tradebook, folder / tradebook)
    documents = list(trades)
    if sales is not None:
        (folder / name).write_bytes(sales)
        documents.append(name)
    case = dict(samples.CASE, documents=documents)
    if statement_map is not None:
        (folder / samples.MAP_FILE).write_text(json.dumps(statement_map), encoding="utf-8")
        case["maps"] = [samples.MAP_FILE]
    (folder / "case.json").write_text(json.dumps(case), encoding="utf-8")
    return folder


def run_case(folder: Path, pack=AIS_TRADES):
    return run(load_case(folder), pack, local_ports(folder))


def sales_with(*changes: tuple[int, int, str]) -> bytes:
    """SALES with cells changed: (row, column, value), by index into samples.SALES and samples.HEADER."""
    rows = [list(row) for row in samples.SALES]
    for row, column, value in changes:
        rows[row][column] = value
    return samples.sales_file(tuple(tuple(row) for row in rows))


def statuses(result) -> dict[str, list[tuple[str, str]]]:
    matched = result.matched
    found: dict[str, list[tuple[str, str]]] = {"found": [], "not_in_files": [], "ambiguous": []}
    for sale in matched.ais:
        key = {"found": "found", "not in the files": "not_in_files", "ambiguous": "ambiguous"}[matched.status(sale.id)]
        found[key].append((sale.isin, sale.sold_on))
    return found


def codes(result) -> list[tuple[str, str]]:
    return sorted((finding.code, finding.severity) for finding in result.findings)


@pytest.fixture
def seeded(packs: Path) -> Path:
    return packs / "seeded"


def test_every_sale_the_ais_records_is_found_in_the_tradebooks_or_raised(tmp_path, seeded):
    result = run_case(make_case(tmp_path / "case", seeded, samples.sales_file()))
    got = statuses(result)
    assert got["found"] == samples.EXPECTED["found"]
    assert got["not_in_files"] == samples.EXPECTED["not_in_files"] and got["ambiguous"] == []
    missing = [(sale.isin, sale.sold_on) for sale in result.matched.sales if result.matched.status(sale.id) == "not in the AIS"]
    assert missing == samples.EXPECTED["not_in_ais"]
    # TCS through another broker (high), a fund's units (medium), INFY left out of the AIS, and the seeded duplicate row
    assert codes(result) == [("E33", "high"), ("E33", "medium"), ("E34", "low"), ("E4", "medium")]
    funds = next(f for f in result.findings if f.code == "E33" and f.severity == "medium")
    assert funds.detail["fund_units"] is True and "fund's statement of account" in funds.detail["what"]
    other = next(f for f in result.findings if f.code == "E33" and f.severity == "high")
    assert "another" not in other.detail["what"] and "ask the client for the broker or demat account" in other.detail["what"]
    assert other.detail["lines"] == [{"record": other.record_ids[0], "document_sha256": other.detail["lines"][0]["document_sha256"],
                                      "page": None, "row": 3, "role": "the sale in the AIS"}]  # fmt: skip
    left_out = next(f for f in result.findings if f.code == "E34")
    assert left_out.detail["value"] == "1323.60" and [line["row"] for line in left_out.detail["lines"]] == [41]


def test_delivery_sales_are_what_pnl_fifo_delivers_per_isin_and_day(tmp_path, seeded):
    folder = make_case(tmp_path / "case", seeded, samples.sales_file())
    result = run_case(folder)
    trades = tuple(record for record in result.records if isinstance(record, Trade))
    sales = delivery_sales(trades, "2025-26")
    assert [(s.sold_on, s.symbol, s.quantity) for s in sales] == [
        ("2025-08-20", "SBIN", 17), ("2026-01-07", "RELIANCE", 29), ("2026-01-07", "SBIN", 28), ("2026-02-25", "INFY", 1),
        ("2026-03-18", "HDFCBANK", 34),
    ]  # fmt: skip
    assert len(sales[2].trades) == 1  # one sale that day, closing two lots bought on different days
    # Same-day buys and sells never leave the account: RELIANCE on 16 April 2025 is bought and sold that day.
    assert not any(s.sold_on == "2025-04-16" for s in sales)
    # The delivery sales add up to the ITR-3 run's delivery sale value for the same tradebooks.
    itr3 = run_case(make_case(tmp_path / "itr3", seeded), ITR3_FNO)
    assert sum((s.value for s in sales), Decimal("0")) == itr3.computed.totals["equity_delivery"]["sale_value"]


def test_a_sale_pairs_within_five_days_of_its_trade_and_not_after(tmp_path, seeded):
    within = run_case(make_case(tmp_path / "within", seeded, sales_with((0, 0, "2025-08-25"))))
    assert ("INE062A01020", "2025-08-25") in statuses(within)["found"]
    beyond = run_case(make_case(tmp_path / "beyond", seeded, sales_with((0, 0, "2025-08-26"))))
    assert ("INE062A01020", "2025-08-26") in statuses(beyond)["not_in_files"]
    assert sorted(f.code for f in beyond.findings).count("E34") == 2  # SBIN of 20 August is now not in the AIS either


def test_quantities_must_be_equal_and_values_never_decide(tmp_path, seeded):
    short = run_case(make_case(tmp_path / "short", seeded, sales_with((0, 4, "16"))))
    assert ("INE062A01020", "2025-08-21") in statuses(short)["not_in_files"]
    priced = run_case(make_case(tmp_path / "priced", seeded, sales_with((0, 5, "99999.00"))))
    assert ("INE062A01020", "2025-08-21") in statuses(priced)["found"]
    sale = next(s for s in priced.matched.ais if s.isin == "INE062A01020" and s.sold_on == "2025-08-21")
    assert priced.matched.difference(sale) == Decimal("99999.00") - Decimal("14065.80")
    assert priced.computed.totals["ais"]["found"]["difference"] == Decimal("99999.00") - Decimal("14065.80") + (
        Decimal("43621.80") - Decimal("43442.00")) + (Decimal("28200.20") - Decimal("28193.20")) + (
        Decimal("28663.70") - Decimal("28274.40"))  # fmt: skip


def test_a_sale_that_could_pair_more_than_one_way_is_listed_never_picked(tmp_path, seeded):
    twice = samples.SALES[:1] + samples.SALES  # the SBIN sale of 21 August twice
    result = run_case(make_case(tmp_path / "case", seeded, samples.sales_file(twice)))
    assert statuses(result)["ambiguous"] == [("INE062A01020", "2025-08-21")] * 2
    finding = next(f for f in result.findings if f.code == "E16")
    assert finding.severity == "medium" and len(finding.record_ids) == 3  # both AIS rows and the one sale trade
    assert "the engine picks none" in finding.detail["what"]


def test_a_duplicate_row_is_set_aside_as_the_itr3_run_sets_it_aside(tmp_path, seeded):
    ais = run_case(make_case(tmp_path / "ais", seeded, samples.sales_file()))
    itr3 = run_case(make_case(tmp_path / "itr3", seeded), ITR3_FNO)
    assert [f.id for f in ais.findings if f.code == "E4"] == [f.id for f in itr3.findings if f.code == "E4"]


def test_the_workbook_and_the_map_read_the_same_sales(tmp_path, seeded):
    template = run_case(make_case(tmp_path / "csv", seeded, samples.sales_file()))
    book = run_case(make_case(tmp_path / "xlsx", seeded, samples.WORKBOOK, name="ais-sales.xlsx"))
    mapped = run_case(make_case(tmp_path / "map", seeded, samples.ais_export(), name=samples.EXPORT_FILE,
                                statement_map=samples.AIS_MAP))  # fmt: skip
    for other in (book, mapped):
        assert statuses(other) == statuses(template)
        assert other.computed.totals == template.computed.totals
        assert codes(other) == codes(template)
    assert [m.id for m in mapped.maps] == ["example-ais-sales"]
    assert book.documents[2].layout == "arthtrace.ais_sales_xlsx/v1"


def test_the_template_refuses_what_is_not_a_sale(tmp_path, seeded):
    for change, said in (
        ((0, 1, "INE062A01021"), "its last digit does not check"),
        ((0, 1, "SBIN"), "is not an ISIN"),
        ((0, 0, "21/08/2025"), "is not a YYYY-MM-DD date"),
        ((0, 0, "2025-02-30"), "is not a real date"),
        ((0, 4, "0"), "is not more than zero"),
        ((0, 5, "-14092.15"), "is below zero"),
        ((0, 5, ""), "every sale gives its value"),
        ((0, 4, "1,700"), "is not a plain decimal"),
    ):  # fmt: skip
        with pytest.raises(RowError, match=said):
            run_case(make_case(tmp_path / f"case-{change[0]}-{change[1]}-{len(said)}", seeded, sales_with(change)))
    lowered = run_case(make_case(tmp_path / "lower", seeded, sales_with((0, 1, "ine062a01020"), (0, 6, ""))))
    first = lowered.matched.ais[0]
    assert first.isin == "INE062A01020" and first.cost is None and lowered.matched.status(first.id) == "found"


def test_isin_check_digits():
    assert isin_problem("INE002A01018") == "" and isin_problem("US0378331005") == "" and isin_problem(samples.FUND_ISIN) == ""
    assert "last digit" in isin_problem("INE002A01019") and "is not an ISIN" in isin_problem("INE002A0101")


def test_a_case_needs_both_the_tradebooks_and_the_ais(tmp_path, seeded):
    with pytest.raises(MissingInput, match="ais.sale_of_securities"):
        run_case(make_case(tmp_path / "no-ais", seeded))
    with pytest.raises(MissingInput, match="zerodha.tradebook"):
        run_case(make_case(tmp_path / "no-trades", seeded, samples.sales_file(), trades=()))


def test_a_map_of_ais_sales_says_what_it_needs(tmp_path):
    def refused(**changes) -> str:
        raw = dict(samples.AIS_MAP, **changes)
        return sales_map.check(maps.parse(raw, "map"))

    assert refused() == ""
    columns = dict(samples.AIS_MAP["columns"])
    del columns["isin"]
    assert refused(columns=columns) == "the map names no column for isin"
    assert "has no field amount" in refused(columns=dict(samples.AIS_MAP["columns"], amount="Sr. No."))
    assert "gives INR as its currency, or none" in refused(currency="USD")
    assert refused(currency="") == ""
    assert "order is for a statement" in refused(order="oldest first")
    assert "types are for a column of markers" in refused(types={"LES": "share"})


def test_a_tried_map_says_what_it_read():
    statement_map = maps.parse(samples.AIS_MAP, "map")
    adapter = sales_map.MappedAisSales(statement_map)
    blob = samples.ais_export()
    layout = adapter.detect(blob)
    assert layout == statement_map.layout
    found = adapter.map(adapter.parse(blob, layout, "0" * 64, "download.csv"), layout, "download.csv")
    summary = sales_map.summary(found)
    assert summary.said == ("6 sales of 5 securities from 2025-08-21 to 2026-03-19, for 186056.85 in rupees as the AIS "
                            "values them; 1 of them sells a mutual fund's units")  # fmt: skip
    assert summary.facts == {"sales": 6, "securities": 5, "fund_units": 1, "first": "2025-08-21", "last": "2026-03-19",
                             "consideration": "186056.85"}  # fmt: skip
    assert summary.lines[2]["quantity"] == "312.508" and summary.lines[2]["fund_units"] is True
    assert AisSalesTemplate().detect(blob) is None and "differs" not in AisSalesTemplate().explain(samples.sales_file())


def test_the_same_files_give_the_same_run_and_a_decision_changes_no_figure(tmp_path, seeded):
    folder = make_case(tmp_path / "case", seeded, samples.sales_file())
    first, again = run_case(folder), run_case(folder)
    assert first.manifest_sha256 == again.manifest_sha256
    finding = next(f for f in first.findings if f.code == "E33" and f.severity == "high")
    case = json.loads((folder / "case.json").read_text(encoding="utf-8"))
    case["decisions"] = [{"exception_id": finding.id, "decision": "noted", "note": "sold through a second broker",
                          "reviewer_ref": "CA-01", "decided_at": "2026-12-25T10:00:00+05:30"}]  # fmt: skip
    (folder / "case.json").write_text(json.dumps(case), encoding="utf-8")
    decided = run_case(folder)
    assert decided.manifest_sha256 != first.manifest_sha256
    assert decided.computed.totals == first.computed.totals


def test_the_files_and_the_working_paper(tmp_path, seeded):
    folder = make_case(tmp_path / "case", seeded, samples.sales_file())
    case = load_case(folder)
    result = run(case, AIS_TRADES, local_ports(folder))
    out = tmp_path / "out"
    checked = write_all(result, case, out)
    stored = json.loads((out / "ais.json").read_text(encoding="utf-8"))
    assert [sale["status"] for sale in stored["ais"]] == ["found", "not in the files", "not in the files", "found", "found",
                                                          "found"]  # fmt: skip
    assert [sale["status"] for sale in stored["delivery_sales"]] == ["found", "found", "found", "not in the AIS", "found"]
    totals = stored["totals"]["ais"]
    assert totals["ais"]["sales"] == {"count": 6, "consideration": "186056.85"}
    assert totals["trades"]["delivery_sales"] == {"count": 5, "value": "115299.00"}
    assert totals["found"] == {"pairs": 4, "ais": "114577.85", "trades": "113975.40", "difference": "602.45"}
    assert len((out / "sale_records.jsonl").read_text(encoding="utf-8").splitlines()) == 6 + 43 + 83
    book = load_workbook(out / "working_paper.xlsx")
    assert book.sheetnames == ["Cover", "Summary", "AIS", "Trades", "Exceptions", "Sources"]
    assert book["AIS"]["O2"].value == "=SUMIFS(Trades!$G$2:$G$6,Trades!$B$2:$B$6,N2)"
    assert book["AIS"]["P2"].value == '=IF(M2="found",H2-O2,0)'
    assert book["Trades"]["K2"].value == "=SUMIFS(AIS!$H$2:$H$7,AIS!$N$2:$N$7,B2)"
    assert sorted(row[0] for row in book["Exceptions"].iter_rows(min_row=2, values_only=True)) == ["E33", "E33", "E34", "E4"]
    if formula_check.find_libreoffice() is None:
        assert checked.status == "skipped"
        pytest.skip("LibreOffice is not installed, so the formulas were not recalculated")
    assert (checked.status, checked.problems) == ("passed", [])


def test_the_command_line_prints_the_ais_against_the_trades(tmp_path, seeded, capsys):
    folder = make_case(tmp_path / "case", seeded, samples.sales_file())
    out = tmp_path / "out"
    assert cli.main(["run", str(folder), "--pack", "ais_trades", "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "The AIS's sales of securities against the tradebooks' delivery sales, within 5 days" in printed
    assert "6 for ₹1,86,056.85: 4 found; 2 not in the files (₹71,479.00); 1 of them a mutual fund's units" in printed
    assert "5 for ₹1,15,299.00: 4 found, 1 not in the AIS" in printed
    assert "E33 high" in printed and "ais-sales-2025-26.csv row 3 (the sale in the AIS)" in printed
    assert cli.main(["verify", str(folder), str(out)]) == 0


def test_the_workflow_is_listed_with_what_it_reads():
    pack = PACKS["ais_trades"]
    assert pack.purpose == "tax_working_paper" and pack.record_group == "sale_records"
    assert pack.inputs == pack.required == ("zerodha.tradebook", "ais.sale_of_securities")
    assert "sale_consideration" in pack.reads and [rule.id for rule in pack.rule_catalog] == [
        "MATCH-AIS-TRADES", "AIS-TRADES-TOTALS",
    ]  # fmt: skip
    assert [kind.kind for kind in pack.maps] == ["ais.sale_of_securities"]
    assert list(PACKS).index("ais_trades") == list(PACKS).index("ledger_bank") + 1
