"""ArthTrace's approved payments: a template, one row per payment a company approved, as a CSV file or an Excel
workbook (kernel/templates.py).

    payment_id,batch_id,beneficiary,beneficiary_account,beneficiary_bank_code,source_account,currency,amount,
    pay_from,pay_until,prepared_by,approved_by,approved_on

It is ArthTrace's own template, for a list exported from a company's accounting, ERP or treasury system and
put into these columns. Columns are matched by name, every row is kept as written, and any other set of
columns is refused.

payment_id is the company's own id for the payment, the one it sends its bank and the bank's report gives
back; one list gives each payment id once. batch_id is the payment run it was approved in, and may be empty.
beneficiary is whom it pays, beneficiary_account their account and beneficiary_bank_code the code of their
bank and branch (an IFSC in India, a sort code or a SWIFT code elsewhere); source_account is the company's
account it is paid from (fields.py says how accounts are written). amount is a plain decimal above zero, in
one currency per list. pay_from and pay_until are the first and last days its approval covers, YYYY-MM-DD;
in a workbook, a date cell reads that way whatever date format Excel shows it in. prepared_by and approved_by
are the company's own references for the people who prepared and approved it, and approved_on the day it
was approved.
"""
from __future__ import annotations

from arth_engine.errors import RowError
from arth_engine.kernel import templates
from arth_engine.kernel.ids import record_id
from arth_engine.model import RawRow, SourceLocation

from ..model import ApprovedPayment
from .fields import Cells

KIND = "company.approved_payments"
LAYOUT = "arthtrace.approved_payments_csv/v1"
XLSX_LAYOUT = "arthtrace.approved_payments_xlsx/v1"
XLS_LAYOUT = "arthtrace.approved_payments_xls/v1"  # an Excel 97-2003 workbook, read cell for cell as an .xlsx one
LAYOUTS = {templates.CSV: LAYOUT, templates.XLSX: XLSX_LAYOUT, templates.XLS: XLS_LAYOUT}
COLUMNS = (
    "payment_id", "batch_id", "beneficiary", "beneficiary_account", "beneficiary_bank_code", "source_account",
    "currency", "amount", "pay_from", "pay_until", "prepared_by", "approved_by", "approved_on",
)  # fmt: skip


def _template(blob: bytes) -> templates.Template | None:
    try:
        return templates.read(blob)
    except templates.Unreadable:
        return None


class ApprovedPaymentsTemplate:
    kind = KIND

    def detect(self, blob: bytes) -> str | None:
        template = _template(blob)
        if template is None or template.differs(COLUMNS):
            return None
        return LAYOUTS[template.form]

    def explain(self, blob: bytes) -> str:
        try:
            template = templates.read(blob)
        except templates.Unreadable as exc:
            return f"layout {LAYOUT}, {XLSX_LAYOUT} or {XLS_LAYOUT}: {exc}"
        return f"layout {LAYOUTS[template.form]}; {template.differs(COLUMNS) or 'it matches'}"

    def parse(self, blob: bytes, layout: str, document_sha256: str, name: str) -> list[RawRow]:
        """Every row exactly as written, with its row number. Rows with nothing in them are skipped."""
        template = templates.read(blob)
        rows = [
            RawRow(
                id=record_id("raw", document_sha256, None, number),
                kind=KIND,
                source=SourceLocation(document_sha256, None, number),
                cells=tuple(zip(template.header, cells)),
            )
            for number, cells in template.records(name)
        ]
        if not rows:
            raise RowError(name, 1, None, "the list has no payments")
        return rows

    def map(self, rows: list[RawRow], layout: str, name: str) -> list[ApprovedPayment]:
        payments: list[ApprovedPayment] = []
        seen: dict[str, int] = {}
        for sequence, row in enumerate(rows, start=1):
            payment = approved(row, name, sequence, {column: value.strip() for column, value in row.cells})
            if payment.payment_id in seen:
                said = f"repeats row {seen[payment.payment_id]}: the same payment id twice in one list"
                raise RowError(name, row.source.row, "payment_id", said)
            seen[payment.payment_id] = row.source.row
            payments.append(payment)
        currencies = sorted({payment.amount.currency for payment in payments})
        if len(currencies) > 1:
            said = f"one list is in one currency, not {', '.join(currencies)}"
            raise RowError(name, rows[0].source.row, "currency", said)
        return payments


def approved(row: RawRow, name: str, sequence: int, cells: dict[str, str]) -> ApprovedPayment:
    """An approved payment, checked column by column, from the template's fields as text."""
    read = Cells(row, name, cells)
    payment_id, batch_id = read.text("payment_id"), read.text("batch_id", required=False)
    beneficiary = read.text("beneficiary")
    account, bank_code = read.account("beneficiary_account"), read.account("beneficiary_bank_code")
    source_account = read.account("source_account")
    amount = read.amount("amount", read.currency())
    pay_from, pay_until = read.day("pay_from"), read.day("pay_until")
    if pay_until < pay_from:
        raise read.refuse("pay_until", f"{pay_until} is before pay_from, {pay_from}; a window ends on or after its first day")
    return ApprovedPayment(
        id=record_id("approvedpayment", row.source.document_sha256, row.source.page, row.source.row),
        raw_row_id=row.id,
        sequence=sequence,
        payment_id=payment_id,
        batch_id=batch_id,
        beneficiary=beneficiary,
        account=account,
        bank_code=bank_code,
        source_account=source_account,
        amount=amount,
        pay_from=pay_from,
        pay_until=pay_until,
        prepared_by=read.text("prepared_by"),
        approved_by=read.text("approved_by"),
        approved_on=read.day("approved_on"),
        source=row.source,
    )
