"""working_paper.xlsx for a gateway's settlements against the bank: every settlement, its lines, its bank line.

The Lines tab lists every line of the settlement report: its amount, fee, tax, debit and credit, the net it
gave its settlement (a formula), the net its amount, fee and tax give (a formula), and their difference,
which is not zero on a line that raised E20. The Settlements tab lists each settlement with its line count
and net as formulas over Lines, its status, how it was paired, and the bank line it paired with, signed as
money into the bank, with the difference as a formula. The Bank tab lists every bank line with its status.
The Summary tab shows how the money flowed, from what customers paid to the net the lines come to, and the
settlements and bank lines by status, every figure a formula over the other tabs. Every line names its file
and its row (a CSV or a workbook) or page and line (a PDF), so a CA can follow any figure to both files
without ArthTrace.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from arth_engine.export.xlsx import (
    DAY,
    FONT,
    MONEY,
    Checkpoint,
    Sheet,
    holder_rows,
    map_rows,
    new_workbook,
    place_text,
    save,
)
from arth_engine.kernel import holders
from arth_engine.kernel.ids import short
from arth_engine.kernel.rules import confirmed_text
from arth_engine.model import CaseInput, RunResult
from arth_engine.version import CODE_DIGEST, ENGINE_VERSION

from .settlement_bank import BANK_STATUSES, SETTLEMENT_STATUSES
from .settlement_totals import SettlementBankTotals

LINE_COLUMNS = (
    ("No.", 6), ("Record", 16), ("Type", 12), ("Entity", 22), ("Order", 18), ("Created", 13), ("Amount", 13),
    ("Fee", 11), ("Tax", 11), ("Debit", 13), ("Credit", 13), ("Net", 13), ("Net from amounts", 14), ("Difference", 12),
    ("Settlement", 20), ("UTR", 22), ("Settled on", 13), ("Status", 12), ("Source file", 26), ("Source row", 8),
)  # fmt: skip
SETTLEMENT_COLUMNS = (
    ("No.", 6), ("Record", 16), ("Settlement", 20), ("UTR", 22), ("Settled on", 13), ("Lines", 7), ("Net", 14),
    ("Status", 20), ("Paired by", 15), ("Bank date", 13), ("Bank amount", 14), ("Difference", 12), ("Bank line", 30),
    ("First line", 28),
)  # fmt: skip
BANK_COLUMNS = (
    ("No.", 6), ("Record", 16), ("Date", 13), ("Narration", 46), ("Reference", 20), ("Debit", 14), ("Credit", 14),
    ("Balance", 15), ("Status", 13), ("Settlement", 20), ("Paired by", 15), ("Source file", 26), ("Source page", 8),
    ("Source row", 8),
)  # fmt: skip


def _where(names: dict[str, str], source) -> str:
    place = f"row {source.row}" if source.page is None else f"page {source.page}, line {source.row}"
    return f"{names.get(source.document_sha256, short(source.document_sha256))} {place}"


def write(result: RunResult, case: CaseInput, path: Path) -> list[Checkpoint]:
    recon: SettlementBankTotals = result.computed
    matched = recon.matched
    totals = recon.totals["settlements"]
    checkpoints: list[Checkpoint] = []
    names = {document.sha256: document.name for document in result.documents}
    bank_by_id = {line.id: line for line in matched.bank}
    settlement_of = {}
    for settlement in matched.settlements:
        link = matched.link_of(settlement.id)
        for line_id in link.right if link else ():
            settlement_of[line_id] = settlement

    workbook = new_workbook()
    cover = Sheet(workbook, "Cover", {"A": 26, "B": 90})
    summary = Sheet(workbook, "Summary", {"A": 52, "B": 10, "C": 16})
    settled = Sheet(workbook, "Settlements", {get_column_letter(i): w for i, (_, w) in enumerate(SETTLEMENT_COLUMNS, 1)})
    lines_tab = Sheet(workbook, "Lines", {get_column_letter(i): w for i, (_, w) in enumerate(LINE_COLUMNS, 1)})
    bank = Sheet(workbook, "Bank", {get_column_letter(i): w for i, (_, w) in enumerate(BANK_COLUMNS, 1)})
    exceptions = Sheet(workbook, "Exceptions", {"A": 7, "B": 9, "C": 70, "D": 60, "E": 30, "F": 10})
    sources = Sheet(workbook, "Sources", {"A": 26, "B": 70, "C": 26, "D": 34})

    # Lines: every line of the report, with its nets as formulas.
    lines_tab.row([title for title, _ in LINE_COLUMNS], header=True)
    for line in recon.lines:
        r = lines_tab.ws.max_row + 1
        net_from = f'=IF(OR(C{r}="refund",C{r}="chargeback",AND(C{r}="adjustment",J{r}>0)),-(G{r}+H{r}+I{r}),G{r}-H{r}-I{r})'
        lines_tab.row(
            [line.sequence, short(line.id), line.type, line.entity_id, line.order_id or None,
             date.fromisoformat(line.created_on), line.amount.amount, line.fee.amount, line.tax.amount, line.debit.amount,
             line.credit.amount, f"=K{r}-J{r}", net_from, f"=L{r}-M{r}", line.settlement_id or None,
             line.settlement_utr or None, date.fromisoformat(line.settled_on) if line.settled_on else None,
             "settled" if line.settlement_id else "not settled", names.get(line.source.document_sha256, ""),
             line.source.row],
            formats={6: DAY, 7: MONEY, 8: MONEY, 9: MONEY, 10: MONEY, 11: MONEY, 12: MONEY, 13: MONEY, 14: MONEY, 17: DAY},
        )  # fmt: skip
        if line.net != line.expected:
            checkpoints.append(("Lines", f"N{r}", line.net - line.expected))
    line_rows = (2, max(lines_tab.ws.max_row, 2))

    def span(sheet: str, column: str, rows: tuple[int, int]) -> str:
        return f"{sheet}!${column}${rows[0]}:${column}${rows[1]}"

    # Settlements: each one, its count and net as formulas over Lines, and its bank line.
    settled.row([title for title, _ in SETTLEMENT_COLUMNS], header=True)
    for number, settlement in enumerate(matched.settlements, start=1):
        r = settled.ws.max_row + 1
        link = matched.link_of(settlement.id)
        line = bank_by_id[link.right[0]] if link else None
        signed = (line.credit.amount - line.debit.amount) if line else None
        ids = span("Lines", "O", line_rows)
        settled.row(
            [number, short(settlement.id), settlement.settlement_id, settlement.utr or None,
             date.fromisoformat(settlement.settled_on), f"=COUNTIFS({ids},C{r})",
             f"=SUMIFS({span('Lines', 'K', line_rows)},{ids},C{r})-SUMIFS({span('Lines', 'J', line_rows)},{ids},C{r})",
             matched.status(settlement.id), matched.paired_by(settlement.id) or None,
             date.fromisoformat(line.posted) if line else None, signed, f'=IF(K{r}="","",K{r}-G{r})' if line else None,
             _where(names, line.source) if line else None, _where(names, settlement.source)],
            formats={5: DAY, 7: MONEY, 10: DAY, 11: MONEY, 12: MONEY},
        )  # fmt: skip
        checkpoints.append(("Settlements", f"G{r}", settlement.net))
        if line is not None:
            checkpoints.append(("Settlements", f"L{r}", matched.difference(settlement)))
    if settled.ws.max_row == 1:
        settled.row(["", "", "No settlements in this report: no line is settled yet."])
    settlement_rows = (2, max(settled.ws.max_row, 2))

    # Bank: every line, with its status and the settlement it paired with.
    bank.row([title for title, _ in BANK_COLUMNS], header=True)
    for line in matched.bank:
        paired = settlement_of.get(line.id)
        bank.row(
            [line.sequence, short(line.id), date.fromisoformat(line.posted), line.narration, line.reference or None,
             line.debit.amount, line.credit.amount, line.balance.amount, matched.status(line.id),
             paired.settlement_id if paired else None, matched.paired_by(line.id) or None,
             names.get(line.source.document_sha256, ""), line.source.page, line.source.row],
            formats={3: DAY, 6: MONEY, 7: MONEY, 8: MONEY},
        )  # fmt: skip
    bank_rows = (2, max(bank.ws.max_row, 2))

    # Summary: how the money flowed, then the settlements and the bank lines by status, as formulas.
    kinds, amounts = span("Lines", "C", line_rows), span("Lines", "G", line_rows)
    debits = span("Lines", "J", line_rows)
    flow = totals["flow"]
    summary.row(["How the money flowed", "Count", "Amount"], header=True)
    first = summary.ws.max_row + 1
    for label, count, amount, expected in (
        ("Payments", f'=COUNTIFS({kinds},"payment")', f'=SUMIFS({amounts},{kinds},"payment")', flow["payments"]),
        ("  less the gateway's fees", "", f"=-SUM({span('Lines', 'H', line_rows)})", -flow["fees"]),
        ("  less the tax on its fees", "", f"=-SUM({span('Lines', 'I', line_rows)})", -flow["tax"]),
        ("  less refunds", f'=COUNTIFS({kinds},"refund")', f'=-SUMIFS({amounts},{kinds},"refund")', -flow["refunds"]),
        ("  less chargebacks", f'=COUNTIFS({kinds},"chargeback")', f'=-SUMIFS({amounts},{kinds},"chargeback")',
         -flow["chargebacks"]),
        ("  plus adjustments in", f'=COUNTIFS({kinds},"adjustment",{debits},0)',
         f'=SUMIFS({amounts},{kinds},"adjustment",{debits},0)', flow["adjustments_in"]),
        ("  less adjustments out", f'=COUNTIFS({kinds},"adjustment",{debits},">0")',
         f'=-SUMIFS({amounts},{kinds},"adjustment",{debits},">0")', -flow["adjustments_out"]),
    ):  # fmt: skip
        r = summary.row([label, count, amount], formats={3: MONEY})
        checkpoints.append(("Summary", f"C{r}", expected))
    last = summary.ws.max_row
    from_amounts = summary.row(["Net the amounts, fees and tax give", "", f"=SUM(C{first}:C{last})"], bold=True,
                               formats={3: MONEY})  # fmt: skip
    checkpoints.append(("Summary", f"C{from_amounts}", flow["from_amounts"]))
    reported = summary.row(["Net the report gives, credit less debit", f"=COUNTA({span('Lines', 'B', line_rows)})",
                            f"=SUM({span('Lines', 'L', line_rows)})"], bold=True, formats={3: MONEY})  # fmt: skip
    checkpoints.append(("Summary", f"C{reported}", flow["reported"]))
    r = summary.row(["  difference, on the lines that raised E20", f'=COUNTIFS({span("Lines", "N", line_rows)},"<>0")',
                     f"=C{reported}-C{from_amounts}"], formats={3: MONEY})  # fmt: skip
    checkpoints.append(("Summary", f"C{r}", flow["difference"]))
    states, nets = span("Lines", "R", line_rows), span("Lines", "L", line_rows)
    for status, words in (("settled", "  of which settled"), ("not settled", "  of which not settled yet")):
        r = summary.row([words, f'=COUNTIFS({states},"{status}")', f'=SUMIFS({nets},{states},"{status}")'],
                        formats={3: MONEY})  # fmt: skip
        expected = totals["not_settled"]["net"] if status == "not settled" else flow["reported"] - totals["not_settled"]["net"]
        checkpoints.append(("Summary", f"C{r}", expected))
    summary.blank()

    summary.row(["Settlements", "Count", "Net"], header=True)
    s_states, s_nets = span("Settlements", "H", settlement_rows), span("Settlements", "G", settlement_rows)
    r = summary.row(["Settlements in the report", f"=COUNTA({span('Settlements', 'C', settlement_rows)})",
                     f"=SUM({s_nets})"], bold=True, formats={3: MONEY})  # fmt: skip
    checkpoints.append(("Summary", f"C{r}", totals["settlements"]["net"]))
    words_for = {
        "matched": "matched to their bank line", "credited short": "credited short by the bank (E22)",
        "credited over": "credited over by the bank (E22)", "ambiguous": "that could pair more than one way (E16)",
        "missing from the bank": "with no bank line (E15)", "lines disagree": "whose lines disagree (E21)",
        "nothing to pay": "whose lines net to nothing",
    }  # fmt: skip
    for status in SETTLEMENT_STATUSES:
        r = summary.row([f"  {words_for[status]}", f'=COUNTIFS({s_states},"{status}")',
                         f'=SUMIFS({s_nets},{s_states},"{status}")'], formats={3: MONEY})  # fmt: skip
        checkpoints.append(("Summary", f"C{r}", totals["settlements"][status]["net"]))
    r = summary.row(["  bank less settlement, on those credited short or over", "",
                     f"=SUM({span('Settlements', 'L', settlement_rows)})"], formats={3: MONEY})  # fmt: skip
    checkpoints.append(("Summary", f"C{r}", totals["settlements"]["difference"]))
    summary.blank()

    summary.row(["Bank lines", "Count", "Amount"], header=True)
    b_states, b_debits, b_credits = (span("Bank", column, bank_rows) for column in ("I", "F", "G"))
    summary.row(["Bank lines", f"=COUNTA({span('Bank', 'B', bank_rows)})", ""], bold=True)
    for status, words in (("matched", "paired with a settlement"), ("ambiguous", "that could pair more than one way"),
                          ("not matched", "not paired with a settlement")):  # fmt: skip
        figures = totals["bank"][status]
        r = summary.row([f"  {words}: money in", f'=COUNTIFS({b_states},"{status}",{b_credits},">0")',
                         f'=SUMIFS({b_credits},{b_states},"{status}")'], formats={3: MONEY})  # fmt: skip
        checkpoints.append(("Summary", f"C{r}", figures["credits"]))
        r = summary.row([f"  {words}: money out", f'=COUNTIFS({b_states},"{status}",{b_debits},">0")',
                         f'=SUMIFS({b_debits},{b_states},"{status}")'], formats={3: MONEY})  # fmt: skip
        checkpoints.append(("Summary", f"C{r}", figures["debits"]))
    assert set(BANK_STATUSES) == {"matched", "ambiguous", "not matched"}

    # Exceptions: every finding, open until the CA decides.
    decided = {decision.exception_id: decision.decision for decision in case.decisions}
    exceptions.row(["Code", "Severity", "What", "Where", "Record IDs", "Status"], header=True)
    for finding in result.findings:
        places = [place_text(item, names) for item in finding.detail.get("lines", [])]
        record_ids = ", ".join(short(record) for record in finding.record_ids)
        exceptions.row([finding.code, finding.severity, finding.detail.get("what", ""), "; ".join(places), record_ids,
                        decided.get(finding.id, "open")])  # fmt: skip
    if exceptions.ws.max_row == 1:
        exceptions.row(["", "", "No exceptions in this run.", "", "", ""])

    # Sources: the files, the rules and the engine.
    sources.row(["Source file", "SHA-256", "Kind", "Layout"], header=True)
    for document in result.documents:
        sources.row([document.name, document.sha256, document.kind, document.layout])
    sources.blank()
    map_rows(sources, result.maps)
    holder_rows(sources, result.holders, names)
    sources.blank()
    sources.row(["Rule", "Parameters SHA-256", "Version", "CA confirmed"], header=True)
    for rule in recon.rules:
        sources.row([rule["id"], rule["params_sha256"], rule["version"], confirmed_text(rule)])
    sources.blank()
    sources.row(["Engine", f"ArthTrace engine {ENGINE_VERSION}, code {CODE_DIGEST}"])
    sources.row(["Manifest hash", result.manifest_sha256])

    # Cover.
    awaiting = [rule["id"] for rule in recon.rules if not rule["ca_confirmed"]]
    status = "Draft for CA review."
    if awaiting:
        status += f" Rules awaiting CA confirmation: {', '.join(awaiting)}."
    if result.findings:
        status += f" {len(result.findings)} exception(s) to review on the Exceptions tab."
    period = totals["report_period"]
    cover.row(["ArthTrace working paper: gateway settlements against the bank statement"], bold=True)
    cover.blank()
    for label, value in (
        ("Firm", case.firm_ref),
        ("Client reference", case.case_ref),
        ("Tax year", case.tax_year),
        ("Workflow", f"{result.manifest['pack']['id']} {result.manifest['pack']['version']}"),
        ("Engine", f"ArthTrace engine {ENGINE_VERSION} (code {short(CODE_DIGEST)})"),
        ("Manifest hash", result.manifest_sha256),
        ("Status", status),
        ("Report", f"Lines created from {period['first']}; the report runs to {period['last']}."),
        ("How it pairs", "A settlement pairs with the bank line that prints its UTR, whatever the amounts, or else with "
                         f"the one bank line of its exact net within {totals['days']} days of the day it was settled; a "
                         "pairing the engine cannot choose is listed as ambiguous."),
        ("Holder", holders.summary_text(result.holders)),
        ("How to check", "Each figure on Summary is a formula over Lines, Settlements and Bank, and each settlement's net "
                         "a formula over its lines. Every settlement names its bank line, and every line its file and "
                         "row."),
    ):  # fmt: skip
        cover.row([label, value])
        cover.ws.cell(cover.ws.max_row, 1).font = Font(name=FONT, size=10, bold=True)
        cover.ws.cell(cover.ws.max_row, 2).alignment = Alignment(wrap_text=True, vertical="top")

    save(workbook, path)
    return checkpoints
