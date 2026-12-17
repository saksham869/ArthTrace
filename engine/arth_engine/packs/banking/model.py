"""A bank line: one movement on a client's bank account.

Like every record the kernel handles, it carries its id, the id of the raw row it came from and that
row's source location. credit is money into the account and debit money out of it, in the account's
currency. balance is the closing balance the statement prints after the line: the engine checks it,
never replaces it.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from arth_engine.kernel.money import Money
from arth_engine.model import SourceLocation


@dataclass(frozen=True)
class BankLine:
    id: str
    raw_row_id: str
    sequence: int  # its place in its statement, oldest first, from 1
    posted: str  # the date the bank posted it, YYYY-MM-DD
    value_date: str  # YYYY-MM-DD, or "" where the statement gives none
    narration: str  # the statement's description, as printed
    reference: str  # a cheque or reference number, "" where there is none
    credit: Money  # money into the account
    debit: Money  # money out of the account
    balance: Money
    source: SourceLocation

    def to_canonical(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "raw_row_id": self.raw_row_id,
            "sequence": self.sequence,
            "posted": self.posted,
            "value_date": self.value_date,
            "narration": self.narration,
            "reference": self.reference,
            "credit": self.credit.to_canonical(),
            "debit": self.debit.to_canonical(),
            "balance": self.balance.to_canonical(),
            "source": self.source.to_canonical(),
        }
