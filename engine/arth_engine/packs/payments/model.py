"""A settlement line: one line of a payment gateway's settlement report.

A gateway collects a merchant's payments, keeps its fee and the tax on that fee, takes back refunds and
chargebacks, and pays the rest out in settlements: each settlement one bank transfer, with its own UTR.
Each line of the report is one payment, refund, chargeback or adjustment: its amount, the fee the gateway
charged for it without tax, the tax on that fee, and what it gave the settlement (credit) or took from it
(debit). A line not settled yet has no settlement. Like every record the kernel handles, it carries its
id, the id of the raw row it came from and that row's source location.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from arth_engine.kernel.money import Money
from arth_engine.model import SourceLocation

PAYMENT = "payment"
REFUND = "refund"
CHARGEBACK = "chargeback"
ADJUSTMENT = "adjustment"
TYPES = (PAYMENT, REFUND, CHARGEBACK, ADJUSTMENT)
TAKES = (REFUND, CHARGEBACK)  # a refund or a chargeback takes money from a settlement; a payment gives it


@dataclass(frozen=True)
class SettlementLine:
    id: str
    raw_row_id: str
    sequence: int  # its place in its report, from 1
    type: str  # one of TYPES
    entity_id: str  # the gateway's id for the payment, refund, chargeback or adjustment
    order_id: str  # the merchant's order it belongs to, "" where the report gives none
    created_on: str  # YYYY-MM-DD
    amount: Money  # what the payment, refund, chargeback or adjustment was for
    fee: Money  # what the gateway charged for it, without tax
    tax: Money  # the tax on that fee
    debit: Money  # what it took from the settlement
    credit: Money  # what it gave the settlement
    settlement_id: str  # the gateway's settlement, "" while the line is not settled
    settlement_utr: str  # the settlement's bank transfer reference, "" where the report gives none
    settled_on: str  # YYYY-MM-DD, "" while the line is not settled
    source: SourceLocation

    @property
    def takes(self) -> bool:
        """Whether the line takes money from its settlement: a refund, a chargeback or an adjustment with a debit."""
        return self.type in TAKES or (self.type == ADJUSTMENT and self.debit.amount > 0)

    @property
    def net(self) -> Decimal:
        """What the line gave its settlement less what it took, as the report gives them: below zero for a refund."""
        return self.credit.amount - self.debit.amount

    @property
    def expected(self) -> Decimal:
        """What the line should give its settlement, from its amount, fee and tax: the amount less the fee and
        tax for a line that gives money, and the amount plus the fee and tax taken for one that takes it."""
        charges = self.fee.amount + self.tax.amount
        return -(self.amount.amount + charges) if self.takes else self.amount.amount - charges

    def to_canonical(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "raw_row_id": self.raw_row_id,
            "sequence": self.sequence,
            "type": self.type,
            "entity_id": self.entity_id,
            "order_id": self.order_id,
            "created_on": self.created_on,
            "amount": self.amount.to_canonical(),
            "fee": self.fee.to_canonical(),
            "tax": self.tax.to_canonical(),
            "debit": self.debit.to_canonical(),
            "credit": self.credit.to_canonical(),
            "settlement_id": self.settlement_id,
            "settlement_utr": self.settlement_utr,
            "settled_on": self.settled_on,
            "source": self.source.to_canonical(),
        }
