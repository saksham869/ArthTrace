"""SETTLEMENT-BANK-TOTALS: what MATCH-SETTLEMENT-BANK found, and how the money flowed, in counts and amounts.

For the report's lines: payments, refunds, chargebacks and adjustments, each counted with its amount, fee,
tax, debit and credit, and how much of it is settled. The flow from what customers paid to what the merchant
was paid: payments, less the gateway's fees and the tax on them, less refunds and chargebacks, plus or less
adjustments, gives the net the lines should come to; the net the report gives may differ by what E20 found.
For the settlements: how many there are and for how much, by status (matched, credited short or over,
ambiguous, missing from the bank, lines disagree, nothing to pay). For the bank statement: how many lines it
has, and how many matched, are ambiguous or match nothing. A bank line that matches nothing is usually not
about the gateway at all (rent, salaries, suppliers), or is the bank line of a settlement not matched.

The case gives one settlement report and one or more bank statements, all in one currency.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from arth_engine.errors import CaseFileError
from arth_engine.kernel.canonical import digest
from arth_engine.kernel.rules import RuleInfo

from ..payments.model import ADJUSTMENT, CHARGEBACK, PAYMENT, REFUND, TYPES, SettlementLine
from ..payments.pending import runs_to
from . import settlement_bank
from .settlement_bank import BANK_STATUSES, SETTLEMENT_STATUSES, SettlementBankMatch

ID = "SETTLEMENT-BANK-TOTALS"
VERSION = "0.1.0"
ZERO = Decimal("0.00")

PARAMS = {
    "lines": "payments, refunds, chargebacks and adjustments, each with its amount, fee, tax, debit and credit, and "
    "how much of it is settled",
    "flow": "payments less fees, tax on fees, refunds and chargebacks, plus adjustments in and less adjustments out, "
    "gives the net from amounts; the report's net is what its lines gave less what they took",
    "settlements": "every settlement, by its status: " + ", ".join(SETTLEMENT_STATUSES),
    "bank": "every bank line, by its status: " + ", ".join(BANK_STATUSES),
    "statements": "one settlement report and one or more bank statements per case, in one currency",
}

INFO = RuleInfo(
    id=ID,
    version=VERSION,
    basis="the report's lines totalled by type, the flow from payments to the net settled, and the settlements and "
    "bank lines each totalled by how they matched",
    params=PARAMS,
)


def rule() -> dict[str, Any]:
    # No CA has confirmed this rule yet, so every value it makes is labelled that way.
    return {"id": ID, "version": VERSION, "params_sha256": digest(PARAMS), "ca_confirmed": False}


@dataclass(frozen=True)
class SettlementBankTotals:
    """What SETTLEMENT-BANK-TOTALS hands to the working paper: the matching, every line, and the totals."""

    matched: SettlementBankMatch
    lines: tuple[SettlementLine, ...]  # every line of the report, in its order
    totals: dict[str, Any]
    rules: tuple[dict[str, Any], ...]


def _sum(values: Any) -> Decimal:
    return sum(values, ZERO)


def _type(lines: list[SettlementLine]) -> dict[str, Any]:
    settled = [line for line in lines if line.settlement_id]
    return {
        "count": len(lines),
        "amount": _sum(line.amount.amount for line in lines),
        "fee": _sum(line.fee.amount for line in lines),
        "tax": _sum(line.tax.amount for line in lines),
        "debit": _sum(line.debit.amount for line in lines),
        "credit": _sum(line.credit.amount for line in lines),
        "settled": {"count": len(settled), "net": _sum(line.net for line in settled)},
    }


def run(records: tuple[Any, ...], matched: SettlementBankMatch) -> SettlementBankTotals:
    lines = sorted((r for r in records if isinstance(r, SettlementLine)), key=lambda line: line.sequence)
    reports = {line.source.document_sha256 for line in lines}
    if len(reports) != 1:
        raise CaseFileError(
            f"reconciling settlements against the bank needs one settlement report per case, and this case has {len(reports)}"
        )
    if not matched.bank:
        raise CaseFileError("reconciling settlements against the bank needs a bank statement, and this case has none")
    currencies = sorted({line.amount.currency for line in lines} | {line.balance.currency for line in matched.bank})
    if len(currencies) > 1:
        raise CaseFileError(
            f"the settlement report and the bank statements are in {', '.join(currencies)}; reconcile one currency per case"
        )

    by_type = {kind: _type([line for line in lines if line.type == kind]) for kind in TYPES}
    adjustments = [line for line in lines if line.type == ADJUSTMENT]
    flow = {
        "payments": by_type[PAYMENT]["amount"],
        "fees": _sum(line.fee.amount for line in lines),
        "tax": _sum(line.tax.amount for line in lines),
        "refunds": by_type[REFUND]["amount"],
        "chargebacks": by_type[CHARGEBACK]["amount"],
        "adjustments_in": _sum(line.amount.amount for line in adjustments if not line.takes),
        "adjustments_out": _sum(line.amount.amount for line in adjustments if line.takes),
        "from_amounts": _sum(line.expected for line in lines),
        "reported": _sum(line.net for line in lines),
    }
    flow["difference"] = flow["reported"] - flow["from_amounts"]
    unsettled = [line for line in lines if not line.settlement_id]

    settlements: dict[str, Any] = {"count": len(matched.settlements), "net": _sum(s.net for s in matched.settlements)}
    for status in SETTLEMENT_STATUSES:
        chosen = [s for s in matched.settlements if matched.status(s.id) == status]
        settlements[status] = {"count": len(chosen), "net": _sum(s.net for s in chosen)}
    settlements["by UTR"] = sum(1 for s in matched.settlements if matched.paired_by(s.id) == "UTR")
    settlements["by amount and date"] = sum(1 for s in matched.settlements if matched.paired_by(s.id) == "amount and date")
    settlements["difference"] = _sum(matched.difference(s) for s in matched.settlements)

    bank: dict[str, Any] = {
        "lines": len(matched.bank),
        "credits": _sum(line.credit.amount for line in matched.bank),
        "debits": _sum(line.debit.amount for line in matched.bank),
    }
    for status in BANK_STATUSES:
        chosen = [line for line in matched.bank if matched.status(line.id) == status]
        bank[status] = {
            "count": len(chosen),
            "credits": _sum(line.credit.amount for line in chosen),
            "debits": _sum(line.debit.amount for line in chosen),
        }
    totals = {
        "settlements": {
            "currency": currencies[0] if currencies else "",
            "days": settlement_bank.DAYS,
            "lines": {"count": len(lines), **by_type},
            "flow": flow,
            "not_settled": {"count": len(unsettled), "net": _sum(line.net for line in unsettled)},
            "settlements": settlements,
            "bank": bank,
            "report_period": {"first": min(line.created_on for line in lines), "last": runs_to(lines)},
            "bank_period": {"first": matched.bank[0].posted, "last": matched.bank[-1].posted},
            "links": len(matched.result.links),
            "ambiguities": len(matched.result.ambiguous),
        }
    }
    return SettlementBankTotals(matched=matched, lines=tuple(lines), totals=totals,
                                rules=(settlement_bank.rule(), rule()))  # fmt: skip
