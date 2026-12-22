"""working_paper.xlsx for a funds ledger: its balances and totals as formulas over every entry.

The Entries tab lists every entry oldest first, with the balance the statement prints after it, the
balance the entries give (the printed balance before it, plus its credit, less its debit) and the
difference, each a live formula. The Summary tab's figures are formulas over Entries: the opening
balance from the oldest entry, each kind's credits and debits as SUMIFS, the closing balance from the
newest entry, and the difference, zero when the statement adds up. Every entry names its file, page
and line, so a CA can follow any figure to the statement without ArthTrace. The writer is the
kernel's (export/xlsx.py), so the same run always gives the same bytes.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from arth_engine.export.xlsx import DAY, FONT, MONEY, Checkpoint, Sheet, holder_rows, new_workbook, place_text, save
from arth_engine.kernel import holders
from arth_engine.kernel.ids import short
from arth_engine.kernel.rules import confirmed_text
from arth_engine.model import CaseInput, RunResult
from arth_engine.version import CODE_DIGEST, ENGINE_VERSION

from .compute import LedgerTotals
from .model import DEPOSIT, OTHER, SETTLEMENT, WITHDRAWAL

ENTRY_COLUMNS = (
    ("No.", 6), ("Record", 16), ("Transaction date", 13), ("Settlement date", 13), ("Kind", 11),
    ("Segment type", 20), ("Transaction type", 11), ("Exchange", 9), ("Settlement number", 20),
    ("Reference", 30), ("Voucher", 28), ("Narration", 16), ("Credit", 13), ("Debit", 13),
    ("Closing balance (printed)", 15), ("Balance from entries", 15), ("Difference", 12), ("Source file", 26),
    ("Source page", 8), ("Source line", 8),
)  # fmt: skip
SUMMARY_LINES = (
    (DEPOSIT, "Deposits (money paid in)"),
    (WITHDRAWAL, "Withdrawals (money paid out)"),
    (SETTLEMENT, "Settlement bills (cash, not profit)"),
    (OTHER, "Other entries (for the CA to classify)"),
)


def write(result: RunResult, case: CaseInput, path: Path) -> list[Checkpoint]:
    ledger: LedgerTotals = result.computed
    totals = ledger.totals["ledger"]
    checkpoints: list[Checkpoint] = []
    names = {document.sha256: document.name for document in result.documents}

    workbook = new_workbook()
    cover = Sheet(workbook, "Cover", {"A": 26, "B": 90})
    summary = Sheet(workbook, "Summary", {"A": 44, "B": 10, "C": 15, "D": 15, "E": 15})
    entries = Sheet(workbook, "Entries", {get_column_letter(i): w for i, (_, w) in enumerate(ENTRY_COLUMNS, 1)})
    exceptions = Sheet(workbook, "Exceptions", {"A": 7, "B": 9, "C": 70, "D": 60, "E": 30, "F": 10})
    sources = Sheet(workbook, "Sources", {"A": 26, "B": 70, "C": 26, "D": 30})

    # Entries: oldest first; the balance from entries and the difference are formulas on each line.
    entries.row([title for title, _ in ENTRY_COLUMNS], header=True)
    first = 2
    for index, entry in enumerate(ledger.entries):
        r = first + index
        before = "Summary!$E$2" if index == 0 else f"O{r - 1}"
        entries.row(
            [
                entry.sequence,
                short(entry.id),
                date.fromisoformat(entry.traded),
                date.fromisoformat(entry.settled),
                entry.kind,
                entry.code,
                entry.entry_type,
                entry.exchange,
                entry.settlement_number,
                entry.reference,
                entry.voucher,
                entry.narration,
                entry.credit.amount,
                entry.debit.amount,
                entry.balance.amount,
                f"={before}+M{r}-N{r}",
                f"=O{r}-P{r}",
                names.get(entry.source.document_sha256, short(entry.source.document_sha256)),
                entry.source.page,
                entry.source.row,
            ],
            formats={3: DAY, 4: DAY, 13: MONEY, 14: MONEY, 15: MONEY, 16: MONEY, 17: MONEY},
        )
        checkpoints.append(("Entries", f"Q{r}", entry.balance.amount - ledger.expected_balance(index)))
    last = first + len(ledger.entries) - 1

    def span(column: str) -> str:
        return f"Entries!${column}${first}:${column}${last}"

    # Summary: the opening balance, each kind's figures, the closing balance and the difference.
    summary.row(["Line", "Entries", "Credits", "Debits", "Net"], header=True)
    opening = summary.row(
        ["Opening balance (before the oldest entry)", "", "", "", f"=Entries!O{first}-Entries!M{first}+Entries!N{first}"],
        formats={5: MONEY},
    )
    checkpoints.append(("Summary", f"E{opening}", totals["opening_balance"]))
    kinds = []
    for kind, label in SUMMARY_LINES:
        r = summary.ws.max_row + 1
        summary.row(
            [
                label,
                f'=COUNTIFS({span("E")},"{kind}")',
                f'=SUMIFS({span("M")},{span("E")},"{kind}")',
                f'=SUMIFS({span("N")},{span("E")},"{kind}")',
                f"=C{r}-D{r}",
            ],
            formats={3: MONEY, 4: MONEY, 5: MONEY},
        )
        figures = totals["by_kind"][kind]
        checkpoints += [("Summary", f"C{r}", figures["credits"]), ("Summary", f"D{r}", figures["debits"]),
                        ("Summary", f"E{r}", figures["net"])]  # fmt: skip
        kinds.append(r)
    closing = summary.row(["Closing balance (after the newest entry)", "", "", "", f"=Entries!O{last}"], formats={5: MONEY})
    checkpoints.append(("Summary", f"E{closing}", totals["closing_balance"]))
    moved = f"SUM(E{kinds[0]}:E{kinds[-1]})"
    difference = summary.row(
        ["Difference (zero when the statement adds up)", "", "", "", f"=E{closing}-E{opening}-{moved}"],
        bold=True,
        formats={5: MONEY},
    )
    checkpoints.append(("Summary", f"E{difference}", totals["difference"]))

    # Exceptions: every finding, open until the CA decides.
    decided = {decision.exception_id: decision.decision for decision in case.decisions}
    exceptions.row(["Code", "Severity", "What", "Where", "Record IDs", "Status"], header=True)
    for finding in result.findings:
        places = [place_text(line, names) for line in finding.detail.get("lines", [])]
        records = ", ".join(short(record) for record in finding.record_ids)
        exceptions.row([finding.code, finding.severity, finding.detail.get("what", ""), "; ".join(places), records,
                        decided.get(finding.id, "open")])  # fmt: skip
    if exceptions.ws.max_row == 1:
        exceptions.row(["", "", "No exceptions in this run.", "", "", ""])

    # Sources: the files, the rules and the engine.
    sources.row(["Source file", "SHA-256", "Kind", "Layout"], header=True)
    for document in result.documents:
        sources.row([document.name, document.sha256, document.kind, document.layout])
    sources.blank()
    holder_rows(sources, result.holders, names)
    sources.blank()
    sources.row(["Rule", "Parameters SHA-256", "Version", "CA confirmed"], header=True)
    for rule in ledger.rules:
        sources.row([rule["id"], rule["params_sha256"], rule["version"], confirmed_text(rule)])
    sources.blank()
    sources.row(["Engine", f"ArthTrace engine {ENGINE_VERSION}, code {CODE_DIGEST}"])
    sources.row(["Manifest hash", result.manifest_sha256])

    # Cover.
    awaiting = [rule["id"] for rule in ledger.rules if not rule["ca_confirmed"]]
    status = "Draft for CA review."
    if awaiting:
        status += f" Rules awaiting CA confirmation: {', '.join(awaiting)}."
    status += " Settlement bills are cash, not profit."
    if result.findings:
        status += f" {len(result.findings)} exception(s) to review on the Exceptions tab."
    if totals["other_codes"]:
        others = totals["by_kind"][OTHER]["count"]
        status += f" {others} entr{'y' if others == 1 else 'ies'} of a type ArthTrace does not know yet "
        status += f"({', '.join(totals['other_codes'])}) {'is' if others == 1 else 'are'} totalled as other."
    period = totals["period"]
    cover.row(["ArthTrace working paper: funds ledger"], bold=True)
    cover.blank()
    for label, value in (
        ("Firm", case.firm_ref),
        ("Client reference", case.case_ref),
        ("Tax year", case.tax_year),
        ("Statement period", f"{_day(period['from'])} to {_day(period['to'])}, as the statement's title gives it"),
        ("Workflow", f"{result.manifest['pack']['id']} {result.manifest['pack']['version']}"),
        ("Engine", f"ArthTrace engine {ENGINE_VERSION} (code {short(CODE_DIGEST)})"),
        ("Manifest hash", result.manifest_sha256),
        ("Status", status),
        ("Holder", holders.summary_text(result.holders)),
        ("How to check", "Each figure on Summary is a formula over Entries. Each entry shows the balance the statement "
                         "prints, the balance its entries give, and its file, page and line."),
    ):  # fmt: skip
        cover.row([label, value])
        cover.ws.cell(cover.ws.max_row, 1).font = Font(name=FONT, size=10, bold=True)
        cover.ws.cell(cover.ws.max_row, 2).alignment = Alignment(wrap_text=True, vertical="top")

    save(workbook, path)
    return checkpoints


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")  # not the locale's


def _day(iso: str) -> str:
    day = date.fromisoformat(iso)
    return f"{day.day:02d} {MONTHS[day.month - 1]} {day.year}"
