"""working_paper.xlsx for tax deducted at source against the bank: every line of Form 26AS, every deductor, and where
each interest and dividend payment reached the bank.

The TDS tab lists every line of tax deducted: its deductor, TAN, section, kind, date, status of booking and amounts,
its net as a formula, what the bank showed, and the bank credit it was found as, as a formula over Bank. The Deductors
tab adds up each deductor's lines by TAN, every figure a formula over TDS. The Bank tab lists every bank line, with the
line each credit was found as and that line's net as a formula over TDS. The Summary tab adds up the tax by status of
booking and by kind, and the interest and dividends by what the bank showed, every figure a formula over the other
tabs. Every line names its file and its row, so a CA can follow any figure to both files without ArthTrace.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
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

from ..banking.model import BankLine
from ..tds.model import TdsLine
from .tds_bank import DAYS
from .tds_totals import TdsBankTotals, kind_of, status_group

TDS_COLUMNS = (
    ("No.", 6), ("Record", 16), ("Deductor", 30), ("TAN", 13), ("Section", 10), ("Kind", 10), ("Paid on", 13),
    ("Status of booking", 9), ("Credit", 11), ("Amount paid", 15), ("Tax deducted", 14), ("TDS deposited", 14),
    ("Not deposited", 13), ("Net", 15), ("Bank", 15), ("Found as", 16), ("Bank credit", 15), ("Source file", 26),
    ("Source row", 8),
)  # fmt: skip
DEDUCTOR_COLUMNS = (
    ("TAN", 13), ("Deductor", 34), ("Lines", 8), ("Amount paid", 16), ("Tax deducted", 15), ("TDS deposited", 15),
    ("Deposited, marked final", 16),
)  # fmt: skip
BANK_COLUMNS = (
    ("No.", 6), ("Record", 16), ("Posted", 13), ("Narration", 40), ("Reference", 16), ("Debit", 14), ("Credit", 14),
    ("Balance", 15), ("Status", 13), ("Found as", 16), ("Net in Form 26AS", 15), ("Source file", 26), ("Source row", 8),
)  # fmt: skip
CREDIT_WORDS = {
    "final": "marked final (F)", "not final": "not marked final: unmatched, provisional or overbooked (E35)",
    "not given": "with no status of booking, as the AIS's lines come",
}  # fmt: skip
KIND_WORDS = {"interest": "Interest", "dividend": "Dividends", "other": "Other sections, not compared with the bank"}
BANK_WORDS = {
    "found": "found in the bank", "no bank credit": "with no bank credit of their net (E36)",
    "ambiguous": "that could pair more than one way (E16)",
}  # fmt: skip
CREDITED_WORDS = {"found": "paired with a line of Form 26AS", "ambiguous": "that could pair more than one way (E16)",
                  "not matched": "not paired: most of a statement"}  # fmt: skip


def _columns(columns: tuple[tuple[str, int], ...]) -> dict[str, int]:
    return {get_column_letter(index): width for index, (_, width) in enumerate(columns, 1)}


def write(result: RunResult, case: CaseInput, path: Path) -> list[Checkpoint]:
    recon: TdsBankTotals = result.computed
    matched = recon.matched
    totals = recon.totals["tds"]
    checkpoints: list[Checkpoint] = []
    names = {document.sha256: document.name for document in result.documents}

    workbook = new_workbook()
    cover = Sheet(workbook, "Cover", {"A": 26, "B": 90})
    summary = Sheet(workbook, "Summary", {"A": 64, "B": 10, "C": 16, "D": 16, "E": 16})
    tds = Sheet(workbook, "TDS", _columns(TDS_COLUMNS))
    by_tan = Sheet(workbook, "Deductors", _columns(DEDUCTOR_COLUMNS))
    bank = Sheet(workbook, "Bank", _columns(BANK_COLUMNS))
    exceptions = Sheet(workbook, "Exceptions", {"A": 7, "B": 9, "C": 70, "D": 60, "E": 30, "F": 10})
    sources = Sheet(workbook, "Sources", {"A": 26, "B": 70, "C": 26, "D": 34})

    def span(sheet: str, column: str, rows: tuple[int, int]) -> str:
        return f"{sheet}!${column}${rows[0]}:${column}${rows[1]}"

    tds_rows = (2, max(len(matched.lines) + 1, 2))
    bank_rows = (2, max(len(matched.bank) + 1, 2))
    t = {name: span("TDS", column, tds_rows) for name, column in (
        ("record", "B"), ("tan", "D"), ("kind", "F"), ("status", "H"), ("credit", "I"), ("paid", "J"), ("deducted", "K"),
        ("deposited", "L"), ("short", "M"), ("net", "N"), ("bank", "O"))}  # fmt: skip
    b = {name: span("Bank", column, bank_rows) for name, column in (
        ("record", "B"), ("credit", "G"), ("status", "I"))}  # fmt: skip

    # TDS: every line, with its net, and the bank credit it was found as, as formulas.
    tds.row([title for title, _ in TDS_COLUMNS], header=True)
    for number, line in enumerate(matched.lines, start=1):
        r = tds.ws.max_row + 1
        partner = matched.partner_of(line.id)
        deposited = line.tds_deposited.amount if line.tds_deposited is not None else None
        tds.row(
            [number, short(line.id), line.deductor, line.tan, line.section, kind_of(line), date.fromisoformat(line.paid_on),
             line.status or None, status_group(line), line.amount_paid.amount, line.tax_deducted.amount, deposited,
             f'=IF(ISBLANK(L{r}),0,MAX(K{r}-L{r},0))', f"=J{r}-K{r}", matched.status(line.id),
             short(partner.id) if isinstance(partner, BankLine) else None,
             f"=SUMIFS({b['credit']},{b['record']},P{r})", names.get(line.source.document_sha256, ""), line.source.row],
            formats={7: DAY, 10: MONEY, 11: MONEY, 12: MONEY, 13: MONEY, 14: MONEY, 17: MONEY},
        )  # fmt: skip
        checkpoints.append(("TDS", f"N{r}", line.net))
        checkpoints.append(("TDS", f"Q{r}", partner.credit.amount if isinstance(partner, BankLine) else Decimal("0.00")))

    # Deductors: each deductor's lines added up by TAN, as formulas over TDS.
    by_tan.row([title for title, _ in DEDUCTOR_COLUMNS], header=True)
    for deductor in totals["deductors"]:
        r = by_tan.ws.max_row + 1
        by_tan.row(
            [deductor["tan"], deductor["deductor"], f"=COUNTIFS({t['tan']},A{r})", f"=SUMIFS({t['paid']},{t['tan']},A{r})",
             f"=SUMIFS({t['deducted']},{t['tan']},A{r})", f"=SUMIFS({t['deposited']},{t['tan']},A{r})",
             f'=SUMIFS({t["deposited"]},{t["tan"]},A{r},{t["status"]},"F")'],
            formats={4: MONEY, 5: MONEY, 6: MONEY, 7: MONEY},
        )  # fmt: skip
        for column, key in (("D", "amount_paid"), ("E", "tax_deducted"), ("F", "tds_deposited"), ("G", "final_deposited")):
            checkpoints.append(("Deductors", f"{column}{r}", deductor[key]))
    last = by_tan.ws.max_row
    r = by_tan.row(["Total", "", f"=SUM(C2:C{last})", f"=SUM(D2:D{last})", f"=SUM(E2:E{last})", f"=SUM(F2:F{last})",
                    f"=SUM(G2:G{last})"], bold=True, formats={4: MONEY, 5: MONEY, 6: MONEY, 7: MONEY})  # fmt: skip
    checkpoints.append(("Deductors", f"E{r}", totals["lines"]["tax_deducted"]))

    # Bank: every bank line, with the line each credit was found as and its net, as a formula over TDS.
    bank.row([title for title, _ in BANK_COLUMNS], header=True)
    for number, line in enumerate(matched.bank, start=1):
        r = bank.ws.max_row + 1
        partner = matched.partner_of(line.id)
        bank.row(
            [number, short(line.id), date.fromisoformat(line.posted), line.narration, line.reference or None,
             line.debit.amount or None, line.credit.amount or None, line.balance.amount, matched.status(line.id),
             short(partner.id) if isinstance(partner, TdsLine) else None,
             f"=SUMIFS({t['net']},{t['record']},J{r})", names.get(line.source.document_sha256, ""), line.source.row],
            formats={3: DAY, 6: MONEY, 7: MONEY, 8: MONEY, 11: MONEY},
        )  # fmt: skip
        checkpoints.append(("Bank", f"K{r}", partner.net if isinstance(partner, TdsLine) else Decimal("0.00")))

    # Summary: the tax by status of booking and by kind, then the interest and dividends in the bank, as formulas.
    summary.row(["Tax deducted, as Form 26AS gives it", "Lines", "Amount paid", "Tax deducted", "TDS deposited"],
                header=True)  # fmt: skip
    money_columns = {3: MONEY, 4: MONEY, 5: MONEY}
    r = summary.row(["Every line", f"=COUNTA({t['record']})", f"=SUM({t['paid']})", f"=SUM({t['deducted']})",
                     f"=SUM({t['deposited']})"], bold=True, formats=money_columns)  # fmt: skip
    checkpoints.extend([("Summary", f"D{r}", totals["lines"]["tax_deducted"]),
                        ("Summary", f"E{r}", totals["lines"]["tds_deposited"])])  # fmt: skip
    for group, words in CREDIT_WORDS.items():
        r = summary.row([f"  {words}", f'=COUNTIFS({t["credit"]},"{group}")', f'=SUMIFS({t["paid"]},{t["credit"]},"{group}")',
                         f'=SUMIFS({t["deducted"]},{t["credit"]},"{group}")',
                         f'=SUMIFS({t["deposited"]},{t["credit"]},"{group}")'], formats=money_columns)  # fmt: skip
        checkpoints.extend([("Summary", f"D{r}", totals["status"][group]["tax_deducted"]),
                            ("Summary", f"E{r}", totals["status"][group]["tds_deposited"])])  # fmt: skip
    r = summary.row(["Tax deducted that Form 26AS does not show as deposited: the return's credit is restricted to what "
                     "Form 26AS reflects", f'=COUNTIFS({t["short"]},">0")', "", f"=SUM({t['short']})", ""],
                    formats=money_columns)  # fmt: skip
    checkpoints.append(("Summary", f"D{r}", totals["short"]["difference"]))
    summary.blank()

    summary.row(["By kind of income", "Lines", "Amount paid", "Tax deducted", ""], header=True)
    for kind, words in KIND_WORDS.items():
        r = summary.row([words, f'=COUNTIFS({t["kind"]},"{kind}")', f'=SUMIFS({t["paid"]},{t["kind"]},"{kind}")',
                         f'=SUMIFS({t["deducted"]},{t["kind"]},"{kind}")', ""], formats=money_columns)  # fmt: skip
        checkpoints.extend([("Summary", f"C{r}", totals["kinds"][kind]["amount_paid"]),
                            ("Summary", f"D{r}", totals["kinds"][kind]["tax_deducted"])])  # fmt: skip
    summary.blank()

    summary.row(["Interest and dividends in the bank, at their net", "Lines", "Net", "", ""], header=True)
    for state, words in BANK_WORDS.items():
        r = summary.row([f"  {words}", f'=COUNTIFS({t["bank"]},"{state}")', f'=SUMIFS({t["net"]},{t["bank"]},"{state}")',
                         "", ""], formats=money_columns)  # fmt: skip
        checkpoints.append(("Summary", f"C{r}", totals["bank"][state]["net"]))
    summary.blank()

    summary.row(["The bank's credits", "Lines", "Amount", "", ""], header=True)
    r = summary.row(["Credits in the bank statements", f'=COUNTIFS({b["credit"]},">0")', f"=SUM({b['credit']})", "", ""],
                    bold=True, formats=money_columns)  # fmt: skip
    checkpoints.append(("Summary", f"C{r}", totals["credits"]["amount"]))
    for state, words in CREDITED_WORDS.items():
        r = summary.row([f"  {words}", f'=COUNTIFS({b["status"]},"{state}",{b["credit"]},">0")',
                         f'=SUMIFS({b["credit"]},{b["status"]},"{state}")', "", ""], formats=money_columns)  # fmt: skip
        checkpoints.append(("Summary", f"C{r}", totals["credits"][state]["amount"]))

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
    period = totals["period"]
    cover.row(["ArthTrace working paper: tax deducted at source, against the bank"], bold=True)
    cover.blank()
    for label, value in (
        ("Firm", case.firm_ref),
        ("Client reference", case.case_ref),
        ("Tax year", case.tax_year),
        ("Workflow", f"{result.manifest['pack']['id']} {result.manifest['pack']['version']}"),
        ("Engine", f"ArthTrace engine {ENGINE_VERSION} (code {short(CODE_DIGEST)})"),
        ("Manifest hash", result.manifest_sha256),
        ("Status", status),
        ("Files", f"Form 26AS's lines run from {period['first']} to {period['last']}, by {len(totals['deductors'])} "
                  "deductor(s)."),
        ("Credit", "The return's credit for tax deducted is restricted to what Form 26AS reflects, so Summary adds up "
                   "the tax by its status of booking: final (F), not final (U, P or O, raised as E35), and lines with no "
                   "status, as the AIS's lines come; and the tax Form 26AS does not show as deposited."),
        ("How it pairs", f"Interest and dividends reach the bank net of the tax, so each such line pairs with the one "
                         f"bank credit of its amount paid less its tax deducted within {DAYS} days of its date of "
                         "payment or credit; a pairing the engine cannot choose is listed as ambiguous."),
        ("Not compared", "Lines of other sections, such as salary, reach the bank net of other deductions too, so they "
                         "are listed and added up, and not compared with the bank."),
        ("Deductors", "Each deductor by TAN, with what it paid, deducted and deposited, for the return's schedules of "
                      "tax deducted; the CA decides what the return claims."),
        ("Holder", holders.summary_text(result.holders)),
        ("How to check", "Each figure on Summary and Deductors is a formula over TDS and Bank. Every line names its file "
                         "and row."),
    ):  # fmt: skip
        cover.row([label, value])
        cover.ws.cell(cover.ws.max_row, 1).font = Font(name=FONT, size=10, bold=True)
        cover.ws.cell(cover.ws.max_row, 2).alignment = Alignment(wrap_text=True, vertical="top")

    save(workbook, path)
    return checkpoints
