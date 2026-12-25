"""ArthTrace's bank payment report: a template, one row per payment a bank was asked to make, as a CSV file or an
Excel workbook (kernel/templates.py).

    payment_id,bank_reference,debit_account,beneficiary,beneficiary_account,beneficiary_bank_code,currency,amount,
    executed_on,status,reason

It is ArthTrace's own template, for the report a bank gives a company on the payments it made (a bulk
payment status report, or a download from its corporate banking portal) put into these columns; adapters for
banks' own reports come with consented files. Columns are matched by name, every row is kept as written, and
any other set of columns is refused.

payment_id is the company's payment id as the bank gives it back, empty for a payment made without one.
bank_reference is the bank's own reference, such as a UTR, and may be empty; one report gives each
reference once. debit_account is the company's account the bank paid from, beneficiary the name the bank
shows (it may be empty), beneficiary_account the account the bank sent the money to and
beneficiary_bank_code that account's bank and branch code (fields.py says how accounts are written). amount
is a plain decimal above zero, in one currency per report. executed_on is the day the bank paid, rejected or
returned it, YYYY-MM-DD. status is paid (the money left the account), rejected (it did not) or returned (it
left and came back), and reason is why the bank rejected or returned it, where the report says.
"""
from __future__ import annotations

from arth_engine.errors import RowError
from arth_engine.kernel import templates
from arth_engine.kernel.ids import record_id
from arth_engine.model import RawRow, SourceLocation

from ..model import STATUSES, BankPayment
from .fields import Cells

KIND = "bank.payment_report"
LAYOUT = "arthtrace.payment_report_csv/v1"
XLSX_LAYOUT = "arthtrace.payment_report_xlsx/v1"
XLS_LAYOUT = "arthtrace.payment_report_xls/v1"  # an Excel 97-2003 workbook, read cell for cell as an .xlsx one
LAYOUTS = {templates.CSV: LAYOUT, templates.XLSX: XLSX_LAYOUT, templates.XLS: XLS_LAYOUT}
COLUMNS = (
    "payment_id", "bank_reference", "debit_account", "beneficiary", "beneficiary_account", "beneficiary_bank_code",
    "currency", "amount", "executed_on", "status", "reason",
)  # fmt: skip


def _template(blob: bytes) -> templates.Template | None:
    try:
        return templates.read(blob)
    except templates.Unreadable:
        return None


class PaymentReportTemplate:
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
            raise RowError(name, 1, None, "the report has no payments")
        return rows

    def map(self, rows: list[RawRow], layout: str, name: str) -> list[BankPayment]:
        lines: list[BankPayment] = []
        seen: dict[str, int] = {}
        for sequence, row in enumerate(rows, start=1):
            line = bank_payment(row, name, sequence, {column: value.strip() for column, value in row.cells})
            if line.bank_reference in seen:
                said = f"repeats row {seen[line.bank_reference]}: the same bank reference twice in one report"
                raise RowError(name, row.source.row, "bank_reference", said)
            if line.bank_reference:
                seen[line.bank_reference] = row.source.row
            lines.append(line)
        currencies = sorted({line.amount.currency for line in lines})
        if len(currencies) > 1:
            said = f"one report is in one currency, not {', '.join(currencies)}"
            raise RowError(name, rows[0].source.row, "currency", said)
        return lines


def bank_payment(row: RawRow, name: str, sequence: int, cells: dict[str, str]) -> BankPayment:
    """A line of the bank's payment report, checked column by column, from the template's fields as text."""
    read = Cells(row, name, cells)
    payment_id, bank_reference = read.text("payment_id", required=False), read.text("bank_reference", required=False)
    debit_account = read.account("debit_account")
    beneficiary = read.text("beneficiary", required=False)
    account, bank_code = read.account("beneficiary_account"), read.account("beneficiary_bank_code")
    amount = read.amount("amount", read.currency())
    executed_on = read.day("executed_on")
    status = cells["status"].lower()
    if status not in STATUSES:
        raise read.refuse("status", f"{cells['status']!r} is not one of {', '.join(STATUSES)}")
    return BankPayment(
        id=record_id("bankpayment", row.source.document_sha256, row.source.page, row.source.row),
        raw_row_id=row.id,
        sequence=sequence,
        payment_id=payment_id,
        bank_reference=bank_reference,
        debit_account=debit_account,
        beneficiary=beneficiary,
        account=account,
        bank_code=bank_code,
        amount=amount,
        executed_on=executed_on,
        status=status,
        reason=read.text("reason", required=False),
        source=row.source,
    )
