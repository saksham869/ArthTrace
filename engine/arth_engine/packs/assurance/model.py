"""An approved payment, and a line of the bank's payment report.

A company prepares a payment, a second person approves it, and its bank executes it. The approved payment
records the company's intent: whom it pays (the beneficiary, their account and their bank's code), how much,
from which of its own accounts, in which window of days, who prepared it, and who approved it and when. A
line of the bank's payment report records what the bank did with one payment it was asked to make: paid it,
rejected it (no money left the account) or returned it (the money left and came back), with the account it
went to and the day. A payment the company sent the bank carries its payment id, which the bank's report
gives back; a payment made another way may not. Like every record the kernel handles, each carries its id,
the id of the raw row it came from and that row's source location.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from arth_engine.kernel.money import Money
from arth_engine.model import SourceLocation

PAID = "paid"
REJECTED = "rejected"
RETURNED = "returned"
STATUSES = (PAID, REJECTED, RETURNED)


@dataclass(frozen=True)
class ApprovedPayment:
    id: str
    raw_row_id: str
    sequence: int  # its place in its list, from 1
    payment_id: str  # the company's own id for the payment, which its bank's report gives back
    batch_id: str  # the payment run it was approved in, "" where the list gives none
    beneficiary: str  # whom it pays
    account: str  # the beneficiary's account, letters and digits only
    bank_code: str  # the code of the beneficiary's bank and branch, such as an IFSC, in upper case
    source_account: str  # the company's account it is paid from, letters and digits only
    amount: Money
    pay_from: str  # YYYY-MM-DD, the first day its approval covers
    pay_until: str  # YYYY-MM-DD, the last day
    prepared_by: str  # who prepared it, by the company's own reference for the person
    approved_by: str  # who approved it
    approved_on: str  # YYYY-MM-DD
    source: SourceLocation

    def to_canonical(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "raw_row_id": self.raw_row_id,
            "sequence": self.sequence,
            "payment_id": self.payment_id,
            "batch_id": self.batch_id,
            "beneficiary": self.beneficiary,
            "account": self.account,
            "bank_code": self.bank_code,
            "source_account": self.source_account,
            "amount": self.amount.to_canonical(),
            "pay_from": self.pay_from,
            "pay_until": self.pay_until,
            "prepared_by": self.prepared_by,
            "approved_by": self.approved_by,
            "approved_on": self.approved_on,
            "source": self.source.to_canonical(),
        }


@dataclass(frozen=True)
class BankPayment:
    id: str
    raw_row_id: str
    sequence: int  # its place in its report, from 1
    payment_id: str  # the company's payment id as the bank gives it back, "" where it gives none
    bank_reference: str  # the bank's own reference, such as a UTR, "" where the report gives none
    debit_account: str  # the company's account the bank paid it from, letters and digits only
    beneficiary: str  # the beneficiary's name as the bank gives it, "" where it gives none
    account: str  # the account the bank sent it to, letters and digits only
    bank_code: str  # that account's bank and branch code, in upper case
    amount: Money
    executed_on: str  # YYYY-MM-DD, the day the bank paid, rejected or returned it
    status: str  # one of STATUSES
    reason: str  # why the bank rejected or returned it, "" where the report gives none
    source: SourceLocation

    def to_canonical(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "raw_row_id": self.raw_row_id,
            "sequence": self.sequence,
            "payment_id": self.payment_id,
            "bank_reference": self.bank_reference,
            "debit_account": self.debit_account,
            "beneficiary": self.beneficiary,
            "account": self.account,
            "bank_code": self.bank_code,
            "amount": self.amount.to_canonical(),
            "executed_on": self.executed_on,
            "status": self.status,
            "reason": self.reason,
            "source": self.source.to_canonical(),
        }
