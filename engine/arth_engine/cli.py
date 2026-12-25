"""arth: the engine from the command line.

    arth run CASE_DIR [--out OUT_DIR] [--pack ID]
                                        run a case; write its records, findings, figures and manifest
    arth verify CASE_DIR OUT_DIR        recompute a stored manifest's hash, then re-run and compare
    arth show OUT_DIR ID                walk a record (or raw row) back to its file and row, or PDF page and line
    arth unlock LOCKED.pdf COPY.pdf     write an unlocked copy of a password-protected PDF; the password is
                                        typed at a prompt, used once and kept nowhere
    arth map check FILE MAP.json        the lines a CA's map of a layout reads from a file, and what they
                                        come to (a statement's balances, a dividend list's totals); or why
                                        the map does not fit it
    arth layout FILE_OR_FOLDER          a file's shape, or each file's in a folder: its titles and the kind
                                        of each value, never a value, a name or the file's name, for a
                                        layout ArthTrace does not read yet; a locked PDF or zip asks for its
                                        password at a prompt
"""
from __future__ import annotations

import argparse
import json
import getpass
import sys
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from .errors import ArthError
from .outputs import write_all, write_json, write_jsonl
from .kernel import holders, layout, maps, pdf, scans
from .kernel.ids import document_id, short
from .model import latest_decisions, set_aside
from .local import load_case, local_ports
from .manifest import differences, integrity_holds
from .model import RunResult
from .packs import ITR3_FNO, PACKS
from .runner import run
from .version import CODE_DIGEST, ENGINE_VERSION


_write_json = write_json
_write_jsonl = write_jsonl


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
    pnl = result.computed  # the ITR-3 F&O pack's PnlResult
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


def _print_dividends(result: RunResult) -> None:
    totals = result.computed.totals["dividends"]
    awaiting = any(not rule.get("ca_confirmed") for rule in result.computed.rules)
    print("Dividends from abroad, at SBI TT buying rates" + (" (rules awaiting CA confirmation)" if awaiting else ""))
    for country, figures in totals["by_country"].items():
        print(f"  {country}: {figures['count']} dividends, {_rupees(figures['gross_inr'])}")
    print(f"  Total: {totals['count']} dividends, {_rupees(totals['gross_inr'])}")
    if totals["rates_from_an_earlier_date"]:
        print(f"  {totals['rates_from_an_earlier_date']} used the last SBI rate before their date (none published for it)")
    credit = result.computed.totals["foreign_tax"]
    statement = credit["statement"]
    print(f"Foreign tax credit under {statement['law']}, claimed in {statement['form']}")
    if not credit["dividends"]:
        print("  No tax was withheld abroad on these dividends")
        return
    for country, figures in credit["by_country"].items():
        line = (
            f"  {country}: tax withheld on {figures['dividends']} dividend{'s' if figures['dividends'] != 1 else ''}, "
            f"{_rupees(figures['foreign_tax_inr'])} on income of {_rupees(figures['income_inr'])}"
        )
        if figures["creditable_inr"] is not None:
            line += f"; within the treaty's {figures['treaty_rate']}%: {_rupees(figures['creditable_inr'])}"
        if figures["indian_tax_inr"] is not None:
            line += f"; Indian tax at {credit['indian_tax_rate']}%: {_rupees(figures['indian_tax_inr'])}"
        if figures["credit_inr"] is not None:
            line += f"; credit {_rupees(figures['credit_inr'])}"
        print(line)
    if credit["waiting_for"]:
        print(f"  The credit waits for the CA's inputs: {', '.join(credit['waiting_for'])} (ca_inputs in case.json)")
    else:
        due = f"{statement['form']} is due by {statement['due']} if the return is filed on time"
        print(f"  Credit: {_rupees(credit['credit_inr'])}; {due}")


def _print_ledger(result: RunResult) -> None:
    totals = result.computed.totals["ledger"]
    awaiting = any(not rule.get("ca_confirmed") for rule in result.computed.rules)
    period = totals["period"]
    print(f"Funds ledger for {period['from']} to {period['to']}" + (" (rules awaiting CA confirmation)" if awaiting else ""))
    kinds = totals["by_kind"]

    def entries(kind: str) -> str:
        count = kinds[kind]["count"]
        return f"{count:>3} {'entry' if count == 1 else 'entries'}"

    print(f"  {'Opening balance':<18} {_rupees(totals['opening_balance'])}, before the oldest entry")
    print(f"  {'Deposits':<18} {entries('deposit')}, {_rupees(kinds['deposit']['net'])} in")
    print(f"  {'Withdrawals':<18} {entries('withdrawal')}, {_rupees(-kinds['withdrawal']['net'])} out")
    settled = _rupees(kinds["settlement"]["net"])
    print(f"  {'Settlement bills':<18} {entries('settlement')}, {settled} net (cash, not profit)")
    if kinds["other"]["count"]:
        codes = ", ".join(totals["other_codes"])
        print(f"  {'Other':<18} {entries('other')}, {_rupees(kinds['other']['net'])} net ({codes}: for the CA to classify)")
    print(f"  {'Closing balance':<18} {_rupees(totals['closing_balance'])}, after the newest entry")
    if totals["difference"] == 0:
        print("  The balances add up: opening, plus every credit, less every debit, gives the closing balance")
    else:
        print(f"  The balances do NOT add up: they differ by {_rupees(totals['difference'])}; the E3 findings show where")


def _print_recon(result: RunResult) -> None:
    totals = result.computed.totals["recon"]
    awaiting = any(not rule.get("ca_confirmed") for rule in result.computed.rules)
    awaiting_note = " (rules awaiting CA confirmation)" if awaiting else ""
    print(f"Funds ledger against the bank, within {totals['days']} days{awaiting_note}")
    for side, label in (("deposits", "Deposits"), ("withdrawals", "Withdrawals")):
        figures = totals[side]
        parts = [f"{figures['matched']['count']} matched"]
        missing = figures["missing from the bank"]
        if missing["count"]:
            parts.append(f"{missing['count']} with no bank line ({_rupees(missing['amount'])})")
        if figures["ambiguous"]["count"]:
            parts.append(f"{figures['ambiguous']['count']} ambiguous ({_rupees(figures['ambiguous']['amount'])})")
        print(f"  {label:<12} {figures['count']:>3} for {_rupees(figures['amount'])}: {', '.join(parts)}")
    bank = totals["bank"]
    print(f"  {'Bank lines':<12} {bank['lines']:>3}: {bank['matched']['count']} paired with the ledger, "
          f"{bank['ambiguous']['count']} ambiguous, {bank['not matched']['count']} not about the broker "
          "or missing from the ledger")


def _print_settlements(result: RunResult) -> None:
    totals = result.computed.totals["settlements"]
    awaiting = any(not rule.get("ca_confirmed") for rule in result.computed.rules)
    awaiting_note = " (rules awaiting CA confirmation)" if awaiting else ""
    print(f"Gateway settlements against the bank, within {totals['days']} days{awaiting_note}")
    lines, flow = totals["lines"], totals["flow"]
    kinds = [f"{lines[kind]['count']} {kind}{'' if lines[kind]['count'] == 1 else 's'} ({_rupees(lines[kind]['amount'])})"
             for kind in ("payment", "refund", "chargeback", "adjustment") if lines[kind]["count"]]  # fmt: skip
    print(f"  {'Lines':<12} {lines['count']:>3}: {', '.join(kinds)}; fees {_rupees(flow['fees'])}, "
          f"tax on fees {_rupees(flow['tax'])}; {totals['not_settled']['count']} not settled yet")
    found = totals["settlements"]
    paired = found["by UTR"] + found["by amount and date"]
    said = f"{paired} paired with their bank line ({found['by UTR']} by UTR, {found['by amount and date']} by amount and date)"
    off = [f"{found[status]['count']} {status} ({_rupees(found[status]['net'])})"
           for status in ("credited short", "credited over") if found[status]["count"]]  # fmt: skip
    if off:
        said += ", of which " + " and ".join(off)
    rest = [f"{found[status]['count']} {words} ({_rupees(found[status]['net'])})"
            for status, words in (("missing from the bank", "with no bank line"), ("ambiguous", "ambiguous"),
                                  ("lines disagree", "whose lines disagree")) if found[status]["count"]]  # fmt: skip
    print(f"  {'Settlements':<12} {found['count']:>3} for {_rupees(found['net'])}: {'; '.join([said, *rest])}")
    bank = totals["bank"]
    print(f"  {'Bank lines':<12} {bank['lines']:>3}: {bank['matched']['count']} paired with a settlement, "
          f"{bank['ambiguous']['count']} ambiguous, {bank['not matched']['count']} not paired with a settlement")


def _money(value: Decimal, currency: str) -> str:
    """Rupees for INR, as for every other workflow; another currency by its code, in plain thousands."""
    return _rupees(value) if currency == "INR" else f"{'-' if value < 0 else ''}{currency} {abs(value):,.2f}"


def _print_payments(result: RunResult) -> None:
    totals = result.computed.totals["payments"]
    awaiting = any(not rule.get("ca_confirmed") for rule in result.computed.rules)
    awaiting_note = " (rules awaiting CA confirmation)" if awaiting else ""
    currency, approved, lines = totals["currency"], totals["approved"], totals["lines"]
    print(f"Approved payments against the bank's payment report, which runs to {totals['runs_to']}{awaiting_note}")
    by_id, by_account = approved["payment id"], approved["account and amount"]
    said = f"{by_id + by_account} paid ({by_id} by payment id, {by_account} by account and amount)"
    off = [f"{approved[status]['count']} {words}" for status, words in (("paid with differences", "with a difference"),
           ("paid more than once", "paid more than once")) if approved[status]["count"]]  # fmt: skip
    if off:
        said += ", of which " + " and ".join(off)
    rest = [f"{approved[status]['count']} {status} ({_money(approved[status]['amount'], currency)})"
            for status in ("not paid", "not due yet", "ambiguous") if approved[status]["count"]]  # fmt: skip
    print(f"  {'Approved':<12} {approved['count']:>3} for {_money(approved['amount'], currency)}: {'; '.join([said, *rest])}")
    parts = [f"{lines['matched']['count']} paid as approved or with a difference", f"{lines['not approved']['count']} paid "
             f"with no approval ({_money(lines['not approved']['amount'], currency)})"]  # fmt: skip
    parts += [f"{lines[status]['count']} {status}" for status in ("ambiguous", "rejected", "returned") if lines[status]["count"]]
    print(f"  {'Bank lines':<12} {lines['count']:>3}: {', '.join(parts)}; {_money(lines['paid']['amount'], currency)} paid in all")


def _print_ais(result: RunResult) -> None:
    totals = result.computed.totals["ais"]
    awaiting = any(not rule.get("ca_confirmed") for rule in result.computed.rules)
    awaiting_note = " (rules awaiting CA confirmation)" if awaiting else ""
    ais, trades, found = totals["ais"], totals["trades"], totals["found"]
    print(f"The AIS's sales of securities against the tradebooks' delivery sales, within {totals['days']} days{awaiting_note}")
    rest = [f"{ais[status]['count']} {status} ({_money(ais[status]['consideration'], 'INR')})"
            for status in ("not in the files", "ambiguous") if ais[status]["count"]]  # fmt: skip
    units = f"; {ais['fund_units']['count']} of them a mutual fund's units" if ais["fund_units"]["count"] else ""
    said = "; ".join([f"{ais['found']['count']} found", *rest])
    print(f"  {'AIS sales':<15} {ais['sales']['count']:>3} for {_money(ais['sales']['consideration'], 'INR')}: {said}{units}")
    parts = [f"{trades[status]['count']} {status}" for status in ("found", "not in the AIS", "ambiguous", "no ISIN")
             if trades[status]["count"]]  # fmt: skip
    print(f"  {'Delivery sales':<15} {trades['delivery_sales']['count']:>3} for "
          f"{_money(trades['delivery_sales']['value'], 'INR')}: {', '.join(parts) or 'none'}")
    print(f"  Found on both sides: the AIS gives {_money(found['ais'], 'INR')}, the trades sold for "
          f"{_money(found['trades'], 'INR')}; difference {_money(found['difference'], 'INR')}, often the AIS's estimate")


def _print_tds(result: RunResult) -> None:
    totals = result.computed.totals["tds"]
    awaiting = any(not rule.get("ca_confirmed") for rule in result.computed.rules)
    awaiting_note = " (rules awaiting CA confirmation)" if awaiting else ""
    lines, status, bank = totals["lines"], totals["status"], totals["bank"]
    print(f"Tax deducted at source as Form 26AS gives it, and its interest and dividends against the bank, within "
          f"{totals['days']} days{awaiting_note}")  # fmt: skip
    print(f"  {'Lines':<15} {lines['count']:>3} by {len(totals['deductors'])} deductors: {_money(lines['amount_paid'], 'INR')} "
          f"paid or credited, {_money(lines['tax_deducted'], 'INR')} deducted, {_money(lines['tds_deposited'], 'INR')} "
          "deposited")  # fmt: skip
    parts = [f"{status[group]['count']} {group} ({_money(status[group]['tax_deducted'], 'INR')})"
             for group in ("final", "not final", "not given") if status[group]["count"]]  # fmt: skip
    print(f"  {'Status':<15} {', '.join(parts)}")
    kinds = totals["kinds"]
    print(f"  {'By kind':<15} " + ", ".join(f"{kinds[kind]['count']} {kind} ({_money(kinds[kind]['amount_paid'], 'INR')})"
                                         for kind in ("interest", "dividend", "other")))  # fmt: skip
    found = [f"{bank[state]['count']} {state} ({_money(bank[state]['net'], 'INR')})"
             for state in ("found", "no bank credit", "ambiguous") if bank[state]["count"]]  # fmt: skip
    print(f"  {'In the bank':<15} {', '.join(found) or 'nothing to compare'}; {bank['not compared']['count']} "
          "lines of other sections not compared")  # fmt: skip
    if totals["short"]["count"]:
        print(f"  {totals['short']['count']} line(s) show {_money(totals['short']['difference'], 'INR')} less deposited "
              "than deducted")  # fmt: skip


def _singular(group: str) -> str:
    """A record group's name for one record: ledger_entries gives "Ledger entry"."""
    words = group.replace("_", " ")
    return (words[:-3] + "y" if words.endswith("ies") else words.removesuffix("s")).capitalize()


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
    for file in result.references:
        print(f"  {file.name}  reference data: {file.kind}  sha256 {short(file.sha256)}")
    for used in result.maps:
        print(f"  map {used.id} v{used.version}: {used.definition['title']}, sha256 {short(used.sha256)}, "
              f"confirmed by {used.confirmed_by} on {used.confirmed_on}")  # fmt: skip
    given = result.manifest.get("ca_inputs", {})
    if given:
        print("CA inputs: " + ", ".join(f"{name} {value}" for name, value in sorted(given.items())))
    print(f"{result.pack.record_group.replace('_', ' ').capitalize()}: {len(result.records)}, each tied to its source row")
    print(f"Findings: {len(result.findings)}")
    latest = latest_decisions(result.decisions)
    for finding in result.findings:
        detail = finding.detail
        decision = latest.get(finding.id)
        aside = set_aside(detail, decision)
        rows = detail.get("rows", [])
        line = f"  {finding.code} {finding.severity}  {detail.get('what', '')}"
        if "trade_id" in detail:
            counted = f"row {rows[0]} counted" if aside else "every row counted"
            line += f": trade {detail['trade_id']} on {detail['trade_date']}, {_rows_phrase(rows)}; {counted}"
        elif "instrument_key" in detail:
            line += f": {detail['instrument_key']}, {detail['side']} {detail['quantity']}"
        elif "pay_date" in detail:
            line += f": {detail['isin']} on {detail['pay_date']}, {detail['currency']} {detail['gross']}"
            line += f", {len(detail['copies'])} copies, {len(aside)} set aside"
        elif "reading" in detail:  # E19: a scan read through its reading
            names = {document.sha256: document.name for document in result.documents}
            low = detail["low_confidence"]
            line += (f": {names.get(detail['document'], '')}, read by {detail['engine'].get('ocr', 'OCR')}: "
                     f"{detail['words']} words, {low['lines']} line(s) with a word read with confidence under "
                     f"{low['under']}, {len(detail['corrections']) + detail['dropped']} correction(s)")  # fmt: skip
            if aside:
                line += f"; its {len(aside)} records set aside"
        elif "lines" in detail:
            names = {document.sha256: document.name for document in result.documents}
            line += ": " + "; ".join(
                f"{names.get(item['document_sha256'], '')} "
                + (f"row {item['row']}" if item["page"] is None else f"page {item['page']}, line {item['row']}")
                + f" ({item['role']})"
                for item in detail["lines"]
            )
        if decision:
            line += f" (CA: {decision})"
        print(line)
    print(f"Holder: {holders.summary_text(result.holders)}")
    if result.pack is ITR3_FNO:
        _print_pnl(result)
    elif result.pack.id == "fsi_dividends":
        _print_dividends(result)
    elif result.pack.id == "funds_ledger":
        _print_ledger(result)
    elif result.pack.id == "ledger_bank":
        _print_recon(result)
    elif result.pack.id == "settlement_bank":
        _print_settlements(result)
    elif result.pack.id == "payment_execution":
        _print_payments(result)
    elif result.pack.id == "ais_trades":
        _print_ais(result)
    elif result.pack.id == "tds_bank":
        _print_tds(result)
    print(f"Manifest hash: {result.manifest_sha256}")
    print(f"Outputs in {out}")


def _command_run(args: argparse.Namespace) -> int:
    case = load_case(args.case_dir)
    ports = local_ports(args.case_dir)
    started = ports.clock.now()
    result = run(case, PACKS[args.pack], ports)
    finished = ports.clock.now()

    out: Path = args.out or Path("runs") / case.case_ref
    checked = write_all(result, case, out)
    _write_json(
        out / "run.json",
        {
            "note": "Times and stage notes for people. None of this enters the manifest hash.",
            "started_at": started,
            "finished_at": finished,
            "stages": [{"stage": stage, "result": note} for stage, note in result.stages],
            "manifest_sha256": result.manifest_sha256,
            "formula_check": {"status": checked.status, "checked": checked.checked, "problems": checked.problems},
        },
    )
    _write_jsonl(out / "events.jsonl", ports.events.events)  # type: ignore[attr-defined]
    _print_result(result, case.case_ref, case.tax_year, out)
    print("Working paper: working_paper.xlsx")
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


def _stored_pack(stored: dict):
    """The workflow a stored manifest names, so verify and show re-use the same one."""
    pack_id = ((stored.get("manifest") or {}).get("pack") or {}).get("id")
    if pack_id not in PACKS:
        raise ArthError(f"the stored manifest names the workflow {pack_id!r}, which this engine does not have")
    return PACKS[pack_id]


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
    pack = _stored_pack(stored)
    result = run(case, pack, local_ports(args.case_dir))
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
    pack = _stored_pack(json.loads(_need(args.out_dir / "manifest.json").read_text(encoding="utf-8")))
    trades = _read_jsonl(args.out_dir / f"{pack.record_group}.jsonl")
    raw_rows = {row["id"]: row for row in _read_jsonl(args.out_dir / "raw_rows.jsonl")}
    documents = json.loads(_need(args.out_dir / "documents.json").read_text(encoding="utf-8"))
    names = {document["sha256"]: document["name"] for document in documents}

    matches = [trade for trade in trades if trade["id"].startswith(prefix)]
    raw_matches = [row for row_id, row in raw_rows.items() if row_id.startswith(prefix)]
    if len(matches) + len(raw_matches) != 1:
        found = len(matches) + len(raw_matches)
        print(f"{found} records start with {prefix}; give more characters." if found else f"No record starts with {prefix}.")
        return 1

    if matches and pack is not ITR3_FNO:
        record = matches[0]
        print(f"{_singular(pack.record_group)} {short(record['id'])}")
        for key, value in record.items():
            if key not in ("id", "raw_row_id", "source"):
                if isinstance(value, dict) and "currency" in value:
                    value = f"{value['amount']} {value['currency']}"
                print(f"  {key}: {value}")
        raw = raw_rows[record["raw_row_id"]]
    elif matches:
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
    where = f"row {source['row']}" if source["page"] is None else f"page {source['page']}, line {source['row']}"
    print(f"Source: {name}, {where} (file sha256 {short(source['document_sha256'])})")
    width = max(len(column) for column in raw["cells"])
    for column, text in sorted(raw["cells"].items()):
        lines = text.split("\n")  # a value the PDF wrapped onto the next line keeps its line break
        print(f"  {column:<{width}}  {lines[0]}")
        for more in lines[1:]:
            print(f"  {'':<{width}}  {more}")
    return 0


def _command_unlock(args: argparse.Namespace) -> int:
    """An unlocked copy of a locked PDF, for a case folder. The password is typed at a prompt, not
    given as an argument, so it stays out of the shell's history; it is used once and kept nowhere."""
    if args.copy.exists():
        raise ArthError(f"{args.copy} already exists; give the copy a new name. Nothing was written")
    blob = args.locked.read_bytes()
    if not pdf.is_locked(blob):
        raise ArthError(f"{args.locked} needs no password; use it as it is")
    copy = pdf.unlock(blob, getpass.getpass(f"Password for {args.locked.name}: "))
    args.copy.write_bytes(copy)
    print(f"Wrote {args.copy}, an unlocked copy of {args.locked} (sha256 {short(document_id(blob))})")
    print(f"  The copy's sha256 is {short(document_id(copy))}; the password was not kept.")
    return 0


def _command_ocr(args: argparse.Namespace) -> int:
    """arth ocr: a scanned PDF read once by Tesseract, its reading written beside it for the case to keep."""
    out = args.out or args.scan.with_name(args.scan.stem + ".reading.json")
    if out.exists():
        raise ArthError(f"{out} already exists: give the reading another name with --out. Nothing was written")
    raw = scans.read(args.scan.read_bytes())
    reading = scans.parse(raw, str(out))  # checked as a case will check it
    out.write_text(scans.dumps(raw), encoding="utf-8")
    words = [word for page in reading.pages for word in page.words]
    low = sum(1 for word in words if word[5] < scans.LOW)
    print(f"Read {args.scan.name} (sha256 {short(reading.document)}) with {reading.engine['ocr']}: "
          f"{len(reading.pages)} page(s), {len(words)} words, {low} with confidence under {scans.LOW}")  # fmt: skip
    print(f"Wrote {out} (sha256 {short(reading.sha256)}). List it under readings in case.json: a run that reads")
    print("  the scan raises E19, for a CA to check its figures against the scan. Correct a misread word under")
    print("  corrections, naming the page, the words by their places on it (from 0), the text and the CA.")
    return 0


def _scan_texts(reading_path: Path | None, blob: bytes) -> dict[str, pdf.PdfText]:
    """A scan's text from its reading, for arth map check --reading; none without one."""
    if reading_path is None:
        return {}
    try:
        raw = json.loads(reading_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ArthError(f"{reading_path}: not a reading file ({exc})") from exc
    reading = scans.parse(raw, str(reading_path))
    if reading.document != document_id(blob):
        raise ArthError(f"{reading_path} is the reading of another file (sha256 {short(reading.document)})")
    return {reading.document: scans.text(reading)}


def _command_map(args: argparse.Namespace) -> int:
    """arth map check: a map tried on one file, as a run would read it. Nothing is written or kept."""
    blob = args.file.read_bytes()
    with pdf.scans(_scan_texts(args.reading, blob)):
        return _check_map(args, blob)


def _check_map(args: argparse.Namespace, blob: bytes) -> int:
    try:
        raw = json.loads(args.map.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ArthError(f"{args.map}: not a map file ({exc})") from exc
    draft = isinstance(raw, dict) and not ({"confirmed_by", "confirmed_on"} <= set(raw))
    if draft:  # a map being written: it can be tried before a CA confirms it, but no run reads it until then
        raw = {"confirmed_by": "draft", "confirmed_on": date.today().isoformat(), **raw}
    statement_map = maps.parse(raw, str(args.map))
    specs = {spec.kind: spec for pack in PACKS.values() for spec in pack.maps}
    spec = specs.get(statement_map.kind)
    if spec is None:
        kinds = ", ".join(sorted(specs))
        raise ArthError(f"{args.map}: no workflow reads a map of kind {statement_map.kind}; kinds: {kinds}")
    refused = spec.check(statement_map)
    if refused:
        raise ArthError(f"{args.map}: {refused}")
    adapter = spec.adapter(statement_map)
    name = args.file.name
    print(f"Map {statement_map.id} v{statement_map.version}: {statement_map.definition['title']} "
          f"(sha256 {short(statement_map.sha256)})")  # fmt: skip
    if draft:
        print("  Not confirmed yet: a run reads it once it names the CA who confirmed it (confirmed_by, confirmed_on)")
    if adapter.detect(blob) is None:
        print(f"{name} does not fit: {adapter.explain(blob)}")
        return 1
    table = maps.locate(blob, statement_map)
    records = adapter.map(adapter.parse(blob, statement_map.layout, document_id(blob), name), statement_map.layout, name)
    (first_page, first, _), (last_page, last, _) = table.rows[0], table.rows[-1]
    ends = f"; the table ends at {maps.place(table.end_page, table.end_row)}" if table.end_row else ""
    span = f"rows {first} to {last}"
    if first_page is not None:  # a PDF's lines are numbered on each page
        span = f"from {maps.place(first_page, first)} to {maps.place(last_page, last)}"
    print(f"{name}: header at {maps.place(table.header_page, table.header_row)}; {len(records)} lines, {span}{ends}")
    if table.skipped:  # passed over by the map's skip texts, such as a page footer
        shown = "; ".join(f"{maps.place(page, row)} ({text[:40]})" for page, row, text in table.skipped[:4])
        more = f", and {len(table.skipped) - 4} more" if len(table.skipped) > 4 else ""
        print(f"  Passed over by the map's skip texts: {shown}{more}")
    summary = spec.summary(records)  # what the kind says about them, such as a statement's balances
    for text in summary.text[:3] + (summary.text[-3:] if len(summary.text) > 6 else summary.text[3:]):
        print(f"  {text}")
    print(summary.said[:1].upper() + summary.said[1:])
    return 0


MAX_FILES = 30  # files arth layout checks in one folder
LAYOUT_HEAD = "ArthTrace layout check: titles, and the kind of each value. No value, no name and no file name shows."
LAYOUT_FOOT = (
    "Before you send this, read it: it must hold no name, no PAN and no amount. A value shows only as its\n"
    "kind, such as [number, 2 decimals]. A cell shown as [other words] has a word ArthTrace does not list;\n"
    "if it is a column's title, you may type that title yourself."
)


def _command_layout(args: argparse.Namespace) -> int:
    """arth layout: the shape of a file, or of each file in a folder, for a person to read and then send to
    ArthTrace's maintainers: titles, and the kind of each value, never a value (kernel/layout.py). Neither
    the path nor a file's name is printed; a file's name shows only as its listed words."""
    target: Path = args.path
    if target.is_dir():
        files = sorted(path for path in target.iterdir() if path.is_file() and not path.name.startswith("."))
        if not files:
            raise ArthError("the folder holds no files: put the downloads in it, then run the check again")
        if len(files) > MAX_FILES:
            raise ArthError(f"the folder holds {len(files)} files, and the check reads at most {MAX_FILES} at a time")
    elif target.is_file():
        files = [target]
    else:
        raise ArthError("there is no file or folder at that path")
    print(LAYOUT_HEAD)
    print(f"ArthTrace engine {ENGINE_VERSION}")
    for number, path in enumerate(files, start=1):
        print()
        print(f"File {number} of {len(files)}, named like {layout.masked_name(path.name)}")
        try:
            parts = layout.describe(path.read_bytes(), _layout_password(number))
        except ArthError as exc:
            print(f"  Not read: {layout.clean(str(exc))}")
            continue
        except Exception as exc:  # a reader's own failure: its text could quote the file, so only its kind is told
            print(f"  Not read: the file could not be read ({type(exc).__name__})")
            continue
        for part in parts:
            print(f"  {part.said[:1].upper()}{part.said[1:]}")
            for row in part.rows:
                print(f"    {row}")
            if part.unlisted:
                print(f"    {part.unlisted} title cell{'s' if part.unlisted != 1 else ''} showed as [other words]")
    print()
    print(LAYOUT_FOOT)
    return 0


def _layout_password(number: int):
    """The password of a locked file, typed at a prompt: never an argument, so it stays out of the shell's
    history, and never printed. It opens the file in memory once and is kept nowhere."""

    def ask(what: str) -> str:
        if not sys.stdin.isatty():
            raise layout.LayoutRefused("it is locked: run the check in Terminal, where you can type its password")
        try:
            return getpass.getpass(f"Password for file {number}, {what} (not shown, not kept): ")
        except (EOFError, KeyboardInterrupt):
            print()
            raise layout.LayoutRefused("no password was typed, so it was not opened") from None

    return ask


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="arth", description="ArthTrace engine")
    commands = parser.add_subparsers(dest="command", required=True)

    run_parser = commands.add_parser("run", help="run a case and write its outputs and manifest")
    run_parser.add_argument("case_dir", type=Path, help="folder holding case.json and the files")
    run_parser.add_argument("--out", type=Path, default=None, help="output folder (default: runs/<case_ref>)")
    run_parser.add_argument("--pack", choices=sorted(PACKS), default=ITR3_FNO.id, help="workflow (default: itr3_fno)")

    verify_parser = commands.add_parser("verify", help="check a manifest, then re-run and compare hashes")
    verify_parser.add_argument("case_dir", type=Path)
    verify_parser.add_argument("out_dir", type=Path)

    show_parser = commands.add_parser("show", help="walk a record back to its source row")
    show_parser.add_argument("out_dir", type=Path)
    show_parser.add_argument("id", help="the first 6 or more characters of a record or raw-row ID")

    unlock_parser = commands.add_parser("unlock", help="write an unlocked copy of a password-protected PDF")
    unlock_parser.add_argument("locked", type=Path, help="the password-protected PDF")
    unlock_parser.add_argument("copy", type=Path, help="where to write the unlocked copy (a new file)")

    map_parser = commands.add_parser("map", help="try a CA's map of a layout on a file")
    map_commands = map_parser.add_subparsers(dest="map_command", required=True)
    check_parser = map_commands.add_parser("check", help="the lines a map reads from a file, or why it does not fit")
    check_parser.add_argument("file", type=Path, help="the statement: a CSV file, an Excel workbook or a PDF")
    check_parser.add_argument("map", type=Path, help="the map, a JSON file")
    check_parser.add_argument("--reading", type=Path, default=None, help="a scanned PDF's reading (arth ocr)")

    ocr_parser = commands.add_parser("ocr", help="read a scanned PDF once with Tesseract and write its reading")
    ocr_parser.add_argument("scan", type=Path, help="the scanned PDF, unlocked")
    ocr_parser.add_argument("--out", type=Path, default=None, help="the reading to write (<scan>.reading.json)")

    layout_parser = commands.add_parser(
        "layout", help="a file's titles and the kind of each value, never a value, to show a new layout safely"
    )
    layout_parser.add_argument("path", type=Path, help="a file, or a folder whose files are checked one by one")

    args = parser.parse_args(argv)
    handlers = {"run": _command_run, "verify": _command_verify, "show": _command_show, "unlock": _command_unlock,
                "map": _command_map, "ocr": _command_ocr, "layout": _command_layout}  # fmt: skip
    try:
        return handlers[args.command](args)
    except ArthError as exc:
        print(f"Refused: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
