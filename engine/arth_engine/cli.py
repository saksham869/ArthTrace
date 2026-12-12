"""arth: the engine from the command line.

    arth run CASE_DIR [--out OUT_DIR]   run a case; write its records, findings, P&L and manifest
    arth verify CASE_DIR OUT_DIR        recompute a stored manifest's hash, then re-run and compare
    arth show OUT_DIR ID                walk a trade (or raw row) back to its source file and row
"""
from __future__ import annotations

import argparse
import json
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from .errors import ArthError
from .export import formula_check, workbook
from .kernel.canonical import canonical_bytes
from .kernel.ids import short
from .local import load_case, local_ports
from .manifest import differences, integrity_holds
from .model import RunResult
from .packs import ITR3_FNO
from .runner import run
from .version import CODE_DIGEST, ENGINE_VERSION


def _write_json(path: Path, value: Any) -> None:
    plain = json.loads(canonical_bytes(value))  # decimals become strings exactly as hashed
    path.write_bytes((json.dumps(plain, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8"))


def _write_jsonl(path: Path, values: list[Any]) -> None:
    path.write_bytes(b"".join(canonical_bytes(value) + b"\n" for value in values))


def _need(path: Path) -> Path:
    if not path.is_file():
        raise ArthError(f"{path} is missing; run `arth run` on the case first")
    return path


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in _need(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def _rows_phrase(rows: list[int]) -> str:
    if len(rows) == 1:
        return f"row {rows[0]}"
    return "rows " + ", ".join(str(row) for row in rows[:-1]) + f" and {rows[-1]}"


def _rupees(value: Decimal) -> str:
    """For people: paise, Indian digit grouping. The files and the manifest keep the exact value."""
    text = f"{abs(value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)):.2f}"
    whole, paise = text.split(".")
    if len(whole) > 3:
        head, groups = whole[:-3], [whole[-3:]]
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        whole = ",".join(([head] if head else []) + groups)
    return f"{'-' if value < 0 else ''}₹{whole}.{paise}"


def _print_pnl(result: RunResult) -> None:
    pnl = result.pnl
    if pnl is None:
        return
    totals = pnl.totals
    awaiting = any(not rule.get("ca_confirmed") for rule in pnl.rules)
    print("Profit and loss, before charges" + (" (rules awaiting CA confirmation)" if awaiting else ""))
    for bucket, label in (("fo", "F&O (non-speculative business)"), ("equity_intraday", "Same-day equity (speculative)")):
        part = totals[bucket]
        print(
            f"  {label:<31} realised {_rupees(part['realised_pnl'])}; turnover {_rupees(part['turnover_trade_basis'])}"
            f" (trade basis), {_rupees(part['turnover_contract_basis'])} (contract basis)"
        )
    delivery = totals["equity_delivery"]
    print(
        f"  {'Delivery equity (capital gains)':<31} short-term {_rupees(delivery['short_term_gain'])},"
        f" long-term {_rupees(delivery['long_term_gain'])}, on sales of {_rupees(delivery['sale_value'])}"
    )
    print(f"  Open at the end: {len(pnl.open_positions) or 'none'}")
    if pnl.unmatched_sales:
        print(f"  Sales with no purchase in these files: {len(pnl.unmatched_sales)}; their cost is needed")


def _print_result(result: RunResult, case_ref: str, tax_year: str, out: Path) -> None:
    print(f"ArthTrace engine {ENGINE_VERSION} (code {short(CODE_DIGEST)})")
    pack = result.manifest["pack"]
    print(f"Case {case_ref}, tax year {tax_year}, workflow {pack['id']} {pack['version']}")
    print("Documents")
    rows_per_document: dict[str, int] = {}
    for row in result.raw_rows:
        rows_per_document[row.source.document_sha256] = rows_per_document.get(row.source.document_sha256, 0) + 1
    width = max(len(document.name) for document in result.documents)
    for document in result.documents:
        rows = rows_per_document.get(document.sha256, 0)
        print(f"  {document.name:<{width}}  {document.layout}  {rows:>4} rows  sha256 {short(document.sha256)}")
    print(f"Trades: {len(result.trades)}, each tied to its source row")
    print(f"Findings: {len(result.findings)}")
    for finding in result.findings:
        detail = finding.detail
        rows = detail.get("rows", [])
        line = f"  {finding.code} {finding.severity}  {detail.get('what', '')}"
        if "trade_id" in detail:
            line += f": trade {detail['trade_id']} on {detail['trade_date']}, {_rows_phrase(rows)}; row {rows[0]} counted"
        elif "instrument_key" in detail:
            line += f": {detail['instrument_key']}, {detail['side']} {detail['quantity']}"
        print(line)
    _print_pnl(result)
    print(f"Manifest hash: {result.manifest_sha256}")
    print(f"Outputs in {out}")


def _command_run(args: argparse.Namespace) -> int:
    case = load_case(args.case_dir)
    ports = local_ports(args.case_dir)
    started = ports.clock.now()
    result = run(case, ITR3_FNO, ports)
    finished = ports.clock.now()

    out: Path = args.out or Path("runs") / case.case_ref
    out.mkdir(parents=True, exist_ok=True)
    _write_json(out / "manifest.json", {"manifest": result.manifest, "manifest_sha256": result.manifest_sha256})
    _write_jsonl(out / "trades.jsonl", [trade.to_canonical() for trade in sorted(result.trades, key=lambda t: t.id)])
    _write_jsonl(out / "raw_rows.jsonl", [row.to_canonical() for row in sorted(result.raw_rows, key=lambda r: r.id)])
    _write_json(out / "findings.json", [finding.to_canonical() for finding in result.findings])
    if result.pnl is not None:
        _write_json(
            out / "pnl.json",
            {
                "note": "Realised P&L first in, first out, and ICAI turnover, before charges. Exact values.",
                "rules": list(result.pnl.rules),
                "totals": result.pnl.totals,
                "matches": [match.to_canonical() for match in result.pnl.matches],
                "open_positions": [position.to_canonical() for position in result.pnl.open_positions],
                "unmatched_sales": [sale.to_canonical() for sale in result.pnl.unmatched_sales],
            },
        )
    _write_json(
        out / "documents.json",
        [
            {"name": d.name, "sha256": d.sha256, "size": d.size, "kind": d.kind, "layout": d.layout}
            for d in result.documents
        ],
    )
    _write_json(
        out / "run.json",
        {
            "note": "Times and stage notes for people. None of this enters the manifest hash.",
            "started_at": started,
            "finished_at": finished,
            "stages": [{"stage": stage, "result": note} for stage, note in result.stages],
            "manifest_sha256": result.manifest_sha256,
        },
    )
    _write_jsonl(out / "events.jsonl", ports.events.events)  # type: ignore[attr-defined]
    _print_result(result, case.case_ref, case.tax_year, out)

    paper = out / "working_paper.xlsx"
    checkpoints = workbook.write(result, case.firm_ref, case.case_ref, case.tax_year, paper)
    checked = formula_check.check(paper, checkpoints)
    print(f"Working paper: {paper.name}")
    if checked.status == "passed":
        print(f"  Formula check passed: {checked.checked} figures, recalculated in LibreOffice, equal the engine's to the paisa")
    elif checked.status == "skipped":
        print("  Formula check skipped: LibreOffice is not installed, so the formulas were not recalculated")
    else:
        print("  Formula check FAILED: the workbook does not recalculate to the engine's figures")
        for problem in checked.problems[:20]:
            print(f"    {problem}")
        return 1
    return 0


def _command_verify(args: argparse.Namespace) -> int:
    stored = json.loads(_need(args.out_dir / "manifest.json").read_text(encoding="utf-8"))
    intact, recomputed = integrity_holds(stored)
    claimed = stored.get("manifest_sha256")
    if intact:
        print(f"Manifest integrity: OK, its contents hash to {claimed}")
    else:
        print("Manifest integrity: FAILED, the contents were changed after the run")
        print(f"  stored hash    {claimed}")
        print(f"  contents hash  {recomputed}")

    case = load_case(args.case_dir)
    result = run(case, ITR3_FNO, local_ports(args.case_dir))
    reproduced = result.manifest_sha256 == claimed
    if reproduced:
        print(f"Re-run: reproduced, same hash {claimed}")
    else:
        print("Re-run: DIFFERENT hash")
        print(f"  stored  {claimed}")
        print(f"  re-run  {result.manifest_sha256}")
        for section in differences(stored.get("manifest") or {}, result.manifest):
            print(f"  differs in: {section}")
    return 0 if intact and reproduced else 1


def _command_show(args: argparse.Namespace) -> int:
    prefix = args.id.strip().lower()
    if len(prefix) < 6:
        print("Give at least the first 6 characters of the ID.", file=sys.stderr)
        return 1
    trades = _read_jsonl(args.out_dir / "trades.jsonl")
    raw_rows = {row["id"]: row for row in _read_jsonl(args.out_dir / "raw_rows.jsonl")}
    documents = json.loads(_need(args.out_dir / "documents.json").read_text(encoding="utf-8"))
    names = {document["sha256"]: document["name"] for document in documents}

    matches = [trade for trade in trades if trade["id"].startswith(prefix)]
    raw_matches = [row for row_id, row in raw_rows.items() if row_id.startswith(prefix)]
    if len(matches) + len(raw_matches) != 1:
        found = len(matches) + len(raw_matches)
        print(f"{found} records start with {prefix}; give more characters." if found else f"No record starts with {prefix}.")
        return 1

    if matches:
        trade = matches[0]
        print(f"Trade {short(trade['id'])}")
        print(f"  {trade['instrument_key']}")
        print(f"  {trade['side']} {trade['quantity']} at {trade['price']} on {trade['trade_date']} ({trade['trade_time']})")
        print(f"  trade ID {trade['trade_id']}, order ID {trade['order_id']}")
        raw = raw_rows[trade["raw_row_id"]]
    else:
        raw = raw_matches[0]

    source = raw["source"]
    name = names.get(source["document_sha256"], "unknown file")
    page = f", page {source['page']}" if source["page"] is not None else ""
    print(f"Source: {name}{page}, row {source['row']} (file sha256 {short(source['document_sha256'])})")
    width = max(len(column) for column in raw["cells"])
    for column, text in sorted(raw["cells"].items()):
        print(f"  {column:<{width}}  {text}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="arth", description="ArthTrace engine")
    commands = parser.add_subparsers(dest="command", required=True)

    run_parser = commands.add_parser("run", help="run a case and write its outputs and manifest")
    run_parser.add_argument("case_dir", type=Path, help="folder holding case.json and the files")
    run_parser.add_argument("--out", type=Path, default=None, help="output folder (default: runs/<case_ref>)")

    verify_parser = commands.add_parser("verify", help="check a manifest, then re-run and compare hashes")
    verify_parser.add_argument("case_dir", type=Path)
    verify_parser.add_argument("out_dir", type=Path)

    show_parser = commands.add_parser("show", help="walk a record back to its source row")
    show_parser.add_argument("out_dir", type=Path)
    show_parser.add_argument("id", help="the first 6 or more characters of a trade or raw-row ID")

    args = parser.parse_args(argv)
    handlers = {"run": _command_run, "verify": _command_verify, "show": _command_show}
    try:
        return handlers[args.command](args)
    except ArthError as exc:
        print(f"Refused: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
