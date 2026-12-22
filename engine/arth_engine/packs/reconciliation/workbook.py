"""working_paper.xlsx for a funds ledger against the bank: every pairing, both lines, and the totals.

The Ledger tab lists the ledger's deposits and withdrawals, oldest first, each with its status
(matched, missing from the bank, ambiguous), its pairing and the bank lines it paired with. The Bank
tab lists every bank line with its status. The Matches tab shows each pairing with both sides'
dates and amounts and their difference, a formula. The Summary tab's counts and amounts are
COUNTIFS and SUMIFS over Ledger and Bank by status. Every line names its file and its page and line
(a PDF) or row (a CSV), so a CA can follow any figure to both statements without ArthTrace.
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

from ..funds.model import DEPOSIT, WITHDRAWAL
from .compute import LedgerBankTotals
from .ledger_bank import amount, day

LEDGER_COLUMNS = (
    ("No.", 6), ("Record", 16), ("Date", 13), ("Kind", 11), ("Amount", 14), ("Status", 20), ("Pairing", 16),
    ("Bank lines", 40), ("Days apart", 9), ("Source file", 26), ("Source page", 8), ("Source line", 8),
)  # fmt: skip
BANK_COLUMNS = (
    ("No.", 6), ("Record", 16), ("Date", 13), ("Narration", 46), ("Reference", 18), ("Debit", 14), ("Credit", 14),
    ("Balance", 15), ("Status", 14), ("Pairing", 16), ("Source file", 26), ("Source page", 8), ("Source row", 8),
)  # fmt: skip
MATCH_COLUMNS = (
    ("Pairing", 16), ("Kind", 12), ("Ledger date", 13), ("Ledger amount", 14), ("Bank dates", 24), ("Bank amount", 14),
    ("Difference", 12), ("Ledger line", 34), ("Bank lines", 40),
)  # fmt: skip


def _where(names: dict[str, str], record) -> str:
    source = record.source
    place = f"row {source.row}" if source.page is None else f"page {source.page}, line {source.row}"
    return f"{names.get(source.document_sha256, short(source.document_sha256))} {place}"


def write(result: RunResult, case: CaseInput, path: Path) -> list[Checkpoint]:
    recon: LedgerBankTotals = result.computed
    matched = recon.matched
    totals = recon.totals["recon"]
    checkpoints: list[Checkpoint] = []
    names = {document.sha256: document.name for document in result.documents}
    records = {record.id: record for record in matched.movements + matched.bank}

    workbook = new_workbook()
    cover = Sheet(workbook, "Cover", {"A": 26, "B": 90})
    summary = Sheet(workbook, "Summary", {"A": 52, "B": 10, "C": 16})
    ledger = Sheet(workbook, "Ledger", {get_column_letter(i): w for i, (_, w) in enumerate(LEDGER_COLUMNS, 1)})
    bank = Sheet(workbook, "Bank", {get_column_letter(i): w for i, (_, w) in enumerate(BANK_COLUMNS, 1)})
    matches = Sheet(workbook, "Matches", {get_column_letter(i): w for i, (_, w) in enumerate(MATCH_COLUMNS, 1)})
    exceptions = Sheet(workbook, "Exceptions", {"A": 7, "B": 9, "C": 70, "D": 60, "E": 30, "F": 10})
    sources = Sheet(workbook, "Sources", {"A": 26, "B": 70, "C": 26, "D": 34})

    # Ledger: the deposits and withdrawals, each with its status and the bank lines it paired with.
    ledger.row([title for title, _ in LEDGER_COLUMNS], header=True)
    for entry in matched.movements:
        link = matched.link_of(entry.id)
        paired = [records[record_id] for record_id in link.right] if link else []
        gap = max(abs((day(line) - day(entry)).days) for line in paired) if paired else None
        ledger.row(
            [entry.sequence, short(entry.id), date.fromisoformat(entry.traded), entry.kind, amount(entry),
             matched.status(entry.id), short(link.id) if link else "", "; ".join(_where(names, line) for line in paired),
             gap, names.get(entry.source.document_sha256, ""), entry.source.page, entry.source.row],
            formats={3: DAY, 5: MONEY},
        )  # fmt: skip
    ledger_rows = (2, max(ledger.ws.max_row, 2))

    # Bank: every line, with its status.
    bank.row([title for title, _ in BANK_COLUMNS], header=True)
    for line in matched.bank:
        link = matched.link_of(line.id)
        bank.row(
            [line.sequence, short(line.id), date.fromisoformat(line.posted), line.narration, line.reference,
             line.debit.amount, line.credit.amount, line.balance.amount, matched.status(line.id),
             short(link.id) if link else "", names.get(line.source.document_sha256, ""), line.source.page, line.source.row],
            formats={3: DAY, 6: MONEY, 7: MONEY, 8: MONEY},
        )  # fmt: skip
    bank_rows = (2, max(bank.ws.max_row, 2))

    # Matches: each pairing, both sides, and their difference as a formula.
    matches.row([title for title, _ in MATCH_COLUMNS], header=True)
    for link in matched.result.links:
        lefts = [records[record_id] for record_id in link.left]
        rights = [records[record_id] for record_id in link.right]
        r = matches.ws.max_row + 1
        matches.row(
            [short(link.id), link.kind.replace("_", " "), date.fromisoformat(lefts[0].traded) if len(lefts) == 1 else "",
             link.left_total, ", ".join(line.posted for line in rights), link.right_total, f"=F{r}-D{r}",
             "; ".join(_where(names, entry) for entry in lefts), "; ".join(_where(names, line) for line in rights)],
            formats={3: DAY, 4: MONEY, 6: MONEY, 7: MONEY},
        )  # fmt: skip
        checkpoints.append(("Matches", f"G{r}", link.difference))
    if matches.ws.max_row == 1:
        matches.row(["", "", "", "", "No pairings in this run.", "", "", "", ""])

    # Summary: counts and amounts by status, as formulas over Ledger and Bank.
    def span(sheet: str, column: str, rows: tuple[int, int]) -> str:
        return f"{sheet}!${column}${rows[0]}:${column}${rows[1]}"

    summary.row(["Line", "Count", "Amount"], header=True)
    for kind, label in ((DEPOSIT, "Deposits"), (WITHDRAWAL, "Withdrawals")):
        figures = totals["deposits" if kind == DEPOSIT else "withdrawals"]
        kinds, amounts, states = (span("Ledger", column, ledger_rows) for column in ("D", "E", "F"))
        r = summary.row([f"{label} in the ledger", f'=COUNTIFS({kinds},"{kind}")', f'=SUMIFS({amounts},{kinds},"{kind}")'],
                        bold=True, formats={3: MONEY})  # fmt: skip
        checkpoints.append(("Summary", f"C{r}", figures["amount"]))
        for status, words in (("matched", "matched to the bank"), ("missing from the bank", "with no bank line (E15)"),
                              ("ambiguous", "that could pair more than one way (E16)")):  # fmt: skip
            r = summary.row([f"  {label.lower()} {words}", f'=COUNTIFS({kinds},"{kind}",{states},"{status}")',
                             f'=SUMIFS({amounts},{kinds},"{kind}",{states},"{status}")'], formats={3: MONEY})  # fmt: skip
            checkpoints.append(("Summary", f"C{r}", figures[status]["amount"]))
        summary.blank()
    states, debits, credits = span("Bank", "I", bank_rows), span("Bank", "F", bank_rows), span("Bank", "G", bank_rows)
    summary.row(["Bank lines", f"=COUNTA({span('Bank', 'B', bank_rows)})", ""], bold=True)
    for status, words in (("matched", "paired with the ledger"), ("ambiguous", "that could pair more than one way"),
                          ("not matched", "not about the broker, or missing from the ledger")):  # fmt: skip
        figures = totals["bank"][status]
        r = summary.row([f"  {words}: money out", f'=COUNTIFS({states},"{status}",{debits},">0")',
                         f'=SUMIFS({debits},{states},"{status}")'], formats={3: MONEY})  # fmt: skip
        checkpoints.append(("Summary", f"C{r}", figures["debits"]))
        r = summary.row([f"  {words}: money in", f'=COUNTIFS({states},"{status}",{credits},">0")',
                         f'=SUMIFS({credits},{states},"{status}")'], formats={3: MONEY})  # fmt: skip
        checkpoints.append(("Summary", f"C{r}", figures["credits"]))

    # Exceptions: every finding, open until the CA decides.
    decided = {decision.exception_id: decision.decision for decision in case.decisions}
    exceptions.row(["Code", "Severity", "What", "Where", "Record IDs", "Status"], header=True)
    for finding in result.findings:
        places = [place_text(line, names) for line in finding.detail.get("lines", [])]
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
    cover.row(["ArthTrace working paper: funds ledger against the bank statement"], bold=True)
    cover.blank()
    for label, value in (
        ("Firm", case.firm_ref),
        ("Client reference", case.case_ref),
        ("Tax year", case.tax_year),
        ("Workflow", f"{result.manifest['pack']['id']} {result.manifest['pack']['version']}"),
        ("Engine", f"ArthTrace engine {ENGINE_VERSION} (code {short(CODE_DIGEST)})"),
        ("Manifest hash", result.manifest_sha256),
        ("Status", status),
        ("How it pairs", f"A ledger deposit with a bank debit and a withdrawal with a bank credit, of the same amount, "
                         f"within {totals['days']} days; a pairing the engine cannot choose is listed as ambiguous."),
        ("Holder", holders.summary_text(result.holders)),
        ("How to check", "Each figure on Summary is a formula over Ledger and Bank. Each pairing on Matches names both "
                         "lines, and every line its file and its page and line or row."),
    ):  # fmt: skip
        cover.row([label, value])
        cover.ws.cell(cover.ws.max_row, 1).font = Font(name=FONT, size=10, bold=True)
        cover.ws.cell(cover.ws.max_row, 2).alignment = Alignment(wrap_text=True, vertical="top")

    save(workbook, path)
    return checkpoints
