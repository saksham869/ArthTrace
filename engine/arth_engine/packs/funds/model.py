"""A funds ledger entry: one movement of a client's money at a broker.

Like every record the kernel handles, it carries its id, the id of the raw row it came from and that
row's source location. Its amounts are Money, in the ledger's currency. balance is the closing balance
the statement prints after the entry: the engine checks it, never replaces it.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from arth_engine.kernel.money import Money
from arth_engine.model import SourceLocation

DEPOSIT = "deposit"  # money the client paid in
WITHDRAWAL = "withdrawal"  # money paid out to the client
SETTLEMENT = "settlement"  # a settlement bill: the net of a day's trades and their charges
OTHER = "other"  # a type of entry the adapter does not know yet; the CA classifies it
KINDS = (DEPOSIT, WITHDRAWAL, SETTLEMENT, OTHER)


@dataclass(frozen=True)
class LedgerEntry:
    id: str
    raw_row_id: str
    sequence: int  # its place in its statement, oldest first, from 1
    period: tuple[str, str]  # the statement's period, YYYY-MM-DD, as its title gives it
    traded: str  # the transaction date, YYYY-MM-DD
    settled: str  # the settlement date, YYYY-MM-DD
    kind: str  # one of KINDS
    code: str  # the statement's own type for the entry, such as STOCKS_SETTLEMENT
    entry_type: str  # the statement's transaction type, such as bill
    exchange: str  # "" where the statement says N/A
    settlement_number: str  # "" where the statement says N/A
    reference: str  # the bill or payment reference, "" where there is none
    narration: str  # "" where the statement says N/A
    voucher: str
    credit: Money
    debit: Money
    balance: Money
    source: SourceLocation

    def to_canonical(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "raw_row_id": self.raw_row_id,
            "sequence": self.sequence,
            "period": list(self.period),
            "traded": self.traded,
            "settled": self.settled,
            "kind": self.kind,
            "code": self.code,
            "entry_type": self.entry_type,
            "exchange": self.exchange,
            "settlement_number": self.settlement_number,
            "reference": self.reference,
            "narration": self.narration,
            "voucher": self.voucher,
            "credit": self.credit.to_canonical(),
            "debit": self.debit.to_canonical(),
            "balance": self.balance.to_canonical(),
            "source": self.source.to_canonical(),
        }
