"""working_paper.xlsx for approved payments against the bank's payment report: every approval and what the bank did.

The Bank tab lists every line of the bank's report: what the bank did (paid, rejected, returned), the account
and bank code it paid, its amount, how it paired and the approved payment it paired with. The Payments tab
lists every approved payment with its status, and its paid lines, the amount paid, the difference from the
approved amount and the amount paid again as formulas over Bank. The Summary tab shows how the approved total
became what the bank paid, then the approvals and the bank's lines by status, every figure a formula over the
other tabs. Every line names its file and its row, so a CA can follow any figure to both files without
ArthTrace.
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

from .payment_execution import BY_ACCOUNT, BY_ID, PAYMENT_STATUSES
from .payment_totals import PaymentExecutionTotals

PAYMENT_COLUMNS = (
    ("No.", 6), ("Record", 16), ("Payment id", 18), ("Batch", 14), ("Beneficiary", 26), ("Account", 20),
    ("Bank code", 14), ("From account", 20), ("Amount", 14), ("Pay from", 12), ("Pay until", 12), ("Prepared by", 14),
    ("Approved by", 14), ("Approved on", 13), ("Status", 20), ("Paired by", 18), ("Paid lines", 9), ("Paid", 14),
    ("Difference", 13), ("Paid again", 13), ("Source file", 26), ("Source row", 8),
)  # fmt: skip
BANK_COLUMNS = (
    ("No.", 6), ("Record", 16), ("Payment id", 18), ("Bank reference", 22), ("Executed on", 13), ("From account", 20),
    ("Beneficiary", 26), ("Account", 20), ("Bank code", 14), ("Amount", 14), ("Bank status", 12), ("Reason", 28),
    ("Status", 14), ("Approved payment", 18), ("Payment record", 16), ("Paired by", 18), ("Source file", 26),
    ("Source row", 8),
)  # fmt: skip
PAYMENT_WORDS = {
    "paid as approved": "paid as approved", "paid with differences": "paid, with a difference from the approval",
    "paid more than once": "paid more than once (E28)", "not paid": "not paid once their window closed (E29)",
    "not due yet": "not due yet: their window is still open", "ambiguous": "that could pair more than one way (E16)",
}  # fmt: skip


def _columns(columns: tuple[tuple[str, int], ...]) -> dict[str, int]:
    return {get_column_letter(index): width for index, (_, width) in enumerate(columns, 1)}


def write(result: RunResult, case: CaseInput, path: Path) -> list[Checkpoint]:
    recon: PaymentExecutionTotals = result.computed
    matched = recon.matched
    totals = recon.totals["payments"]
    flow = totals["flow"]
    checkpoints: list[Checkpoint] = []
    names = {document.sha256: document.name for document in result.documents}

    workbook = new_workbook()
    cover = Sheet(workbook, "Cover", {"A": 26, "B": 90})
    summary = Sheet(workbook, "Summary", {"A": 60, "B": 10, "C": 16})
    approved = Sheet(workbook, "Payments", _columns(PAYMENT_COLUMNS))
    bank = Sheet(workbook, "Bank", _columns(BANK_COLUMNS))
    exceptions = Sheet(workbook, "Exceptions", {"A": 7, "B": 9, "C": 70, "D": 60, "E": 30, "F": 10})
    sources = Sheet(workbook, "Sources", {"A": 26, "B": 70, "C": 26, "D": 34})

    def span(sheet: str, column: str, rows: tuple[int, int]) -> str:
        return f"{sheet}!${column}${rows[0]}:${column}${rows[1]}"

    # Bank: every line of the bank's report, with how it paired.
    bank.row([title for title, _ in BANK_COLUMNS], header=True)
    for number, line in enumerate(matched.lines, start=1):
        payment = matched.payment_of(line)
        bank.row(
            [number, short(line.id), line.payment_id or None, line.bank_reference or None,
             date.fromisoformat(line.executed_on), line.debit_account, line.beneficiary or None, line.account,
             line.bank_code, line.amount.amount, line.status, line.reason or None, matched.status(line.id),
             payment.payment_id if payment else None, short(payment.id) if payment else None,
             matched.paired_by(line.id) or None, names.get(line.source.document_sha256, ""), line.source.row],
            formats={5: DAY, 10: MONEY},
        )  # fmt: skip
    bank_rows = (2, max(bank.ws.max_row, 2))
    records, amounts, bank_status, line_status = (span("Bank", column, bank_rows) for column in ("O", "J", "K", "M"))

    # Payments: every approved payment, its paid lines and amounts as formulas over Bank.
    approved.row([title for title, _ in PAYMENT_COLUMNS], header=True)
    for number, payment in enumerate(matched.payments, start=1):
        r = approved.ws.max_row + 1
        approved.row(
            [number, short(payment.id), payment.payment_id, payment.batch_id or None, payment.beneficiary, payment.account,
             payment.bank_code, payment.source_account, payment.amount.amount, date.fromisoformat(payment.pay_from),
             date.fromisoformat(payment.pay_until), payment.prepared_by, payment.approved_by,
             date.fromisoformat(payment.approved_on), matched.status(payment.id), matched.paired_by(payment.id) or None,
             f'=COUNTIFS({records},B{r},{bank_status},"paid")', f'=SUMIFS({amounts},{records},B{r},{bank_status},"paid")',
             f"=R{r}-Q{r}*I{r}", f"=IF(Q{r}>1,(Q{r}-1)*I{r},0)", names.get(payment.source.document_sha256, ""),
             payment.source.row],
            formats={9: MONEY, 10: DAY, 11: DAY, 14: DAY, 18: MONEY, 19: MONEY, 20: MONEY},
        )  # fmt: skip
        checkpoints.append(("Payments", f"R{r}", matched.paid(payment)))
        checkpoints.append(("Payments", f"S{r}", matched.difference(payment)))
        checkpoints.append(("Payments", f"T{r}", matched.paid_again(payment)))
    payment_rows = (2, max(approved.ws.max_row, 2))
    states, approved_amounts = span("Payments", "O", payment_rows), span("Payments", "I", payment_rows)

    # Summary: from the approved total to what the bank paid, then the approvals and the lines by status.
    summary.row(["From what was approved to what the bank paid", "Count", "Amount"], header=True)
    first = summary.ws.max_row + 1
    for label, count, amount, expected in (
        ("Approved payments", f"=COUNTA({span('Payments', 'B', payment_rows)})", f"=SUM({approved_amounts})",
         flow["approved"]),
        ("  less those not paid once their window closed (E29)", f'=COUNTIFS({states},"not paid")',
         f'=-SUMIFS({approved_amounts},{states},"not paid")', -flow["not_paid"]),
        ("  less those not due yet", f'=COUNTIFS({states},"not due yet")',
         f'=-SUMIFS({approved_amounts},{states},"not due yet")', -flow["not_due"]),
        ("  less those held as ambiguous (E16)", f'=COUNTIFS({states},"ambiguous")',
         f'=-SUMIFS({approved_amounts},{states},"ambiguous")', -flow["held"]),
        ("  plus the approved amount again, for payments paid more than once (E28)",
         f'=COUNTIFS({span("Payments", "Q", payment_rows)},">1")', f"=SUM({span('Payments', 'T', payment_rows)})",
         flow["paid_again"]),
        ("  plus what paid lines differ from their approved amounts (E27)",
         f'=COUNTIFS({span("Payments", "S", payment_rows)},"<>0")', f"=SUM({span('Payments', 'S', payment_rows)})",
         flow["differences"]),
        ("  plus paid lines no approval covers (E25)", f'=COUNTIFS({line_status},"not approved")',
         f'=SUMIFS({amounts},{line_status},"not approved")', flow["not_approved"]),
        ("  plus paid lines held as ambiguous (E16)", f'=COUNTIFS({line_status},"ambiguous")',
         f'=SUMIFS({amounts},{line_status},"ambiguous")', flow["held_lines"]),
    ):  # fmt: skip
        r = summary.row([label, count, amount], formats={3: MONEY})
        checkpoints.append(("Summary", f"C{r}", expected))
    last = summary.ws.max_row
    accounted = summary.row(["What the approvals and the exceptions account for", "", f"=SUM(C{first}:C{last})"],
                            bold=True, formats={3: MONEY})  # fmt: skip
    checkpoints.append(("Summary", f"C{accounted}", flow["from_approvals"]))
    paid = summary.row(["What the bank paid, as its report gives it", f'=COUNTIFS({bank_status},"paid")',
                        f'=SUMIFS({amounts},{bank_status},"paid")'], bold=True, formats={3: MONEY})  # fmt: skip
    checkpoints.append(("Summary", f"C{paid}", flow["paid"]))
    r = summary.row(["  difference: zero, since every amount paid is accounted for", "", f"=C{paid}-C{accounted}"],
                    formats={3: MONEY})  # fmt: skip
    checkpoints.append(("Summary", f"C{r}", flow["paid"] - flow["from_approvals"]))
    summary.blank()

    summary.row(["Approved payments", "Count", "Approved"], header=True)
    r = summary.row(["Approved payments", f"=COUNTA({span('Payments', 'B', payment_rows)})", f"=SUM({approved_amounts})"],
                    bold=True, formats={3: MONEY})  # fmt: skip
    checkpoints.append(("Summary", f"C{r}", totals["approved"]["amount"]))
    for status in PAYMENT_STATUSES:
        r = summary.row([f"  {PAYMENT_WORDS[status]}", f'=COUNTIFS({states},"{status}")',
                         f'=SUMIFS({approved_amounts},{states},"{status}")'], formats={3: MONEY})  # fmt: skip
        checkpoints.append(("Summary", f"C{r}", totals["approved"][status]["amount"]))
    paired_by = span("Payments", "P", payment_rows)
    for how in (BY_ID, BY_ACCOUNT):
        summary.row([f"  paid lines paired by {how}", f'=COUNTIFS({paired_by},"{how}")', ""])
    summary.blank()

    summary.row(["The bank's lines", "Count", "Amount"], header=True)
    summary.row(["Lines in the bank's report", f"=COUNTA({span('Bank', 'B', bank_rows)})", ""], bold=True)
    for status, words in (("matched", "paid, and paired with an approved payment"),
                          ("not approved", "paid, with no approval (E25)"),
                          ("ambiguous", "paid, and could pair more than one way (E16)"),
                          ("rejected", "rejected by the bank: no money left"),
                          ("returned", "returned: the money left and came back")):  # fmt: skip
        r = summary.row([f"  {words}", f'=COUNTIFS({line_status},"{status}")',
                         f'=SUMIFS({amounts},{line_status},"{status}")'], formats={3: MONEY})  # fmt: skip
        checkpoints.append(("Summary", f"C{r}", totals["lines"][status]["amount"]))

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
    period, window = totals["report_period"], totals["approval_period"]
    cover.row(["ArthTrace working paper: approved payments against the bank's payment report"], bold=True)
    cover.blank()
    for label, value in (
        ("Firm", case.firm_ref),
        ("Client reference", case.case_ref),
        ("Tax year", case.tax_year),
        ("Workflow", f"{result.manifest['pack']['id']} {result.manifest['pack']['version']}"),
        ("Engine", f"ArthTrace engine {ENGINE_VERSION} (code {short(CODE_DIGEST)})"),
        ("Manifest hash", result.manifest_sha256),
        ("Status", status),
        ("Files", f"The bank's report runs from {period['first']} to {period['last']}; the approvals cover "
                  f"{window['first']} to {window['last']}."),
        ("How it pairs", "A bank line pairs with the approved payment whose payment id it gives back. A paid line without "
                         "one pairs with the one approved payment, not paid by its id, to the same account and bank code, "
                         "of exactly its amount, whose approval covers the day it was paid; a pairing the engine cannot "
                         "choose is listed as ambiguous."),
        ("What it checks", "Each paid line against its approval: the account and bank code paid, the amount, the account "
                           "paid from, and the day against the day of approval and the days the approval covers. A payment "
                           "paid more than once, one not paid once its window closed, and a payment no approval covers are "
                           "exceptions too."),
        ("Read only", "ArthTrace checks what happened from the files a firm gives it; it holds, stops or changes no "
                      "payment."),
        ("Holder", holders.summary_text(result.holders)),
        ("How to check", "Each figure on Summary is a formula over Payments and Bank, and each payment's paid amount a "
                         "formula over its bank lines. Every line names its file and row."),
    ):  # fmt: skip
        cover.row([label, value])
        cover.ws.cell(cover.ws.max_row, 1).font = Font(name=FONT, size=10, bold=True)
        cover.ws.cell(cover.ws.max_row, 2).alignment = Alignment(wrap_text=True, vertical="top")

    save(workbook, path)
    return checkpoints
