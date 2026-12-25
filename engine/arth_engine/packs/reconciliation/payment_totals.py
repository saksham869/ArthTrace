"""PAYMENT-EXECUTION-TOTALS: what MATCH-PAYMENT-EXECUTION found, and how the approved total became what the bank
paid, in counts and amounts.

For the approved payments: how many there are and for how much, by status (paid as approved, paid with
differences, paid more than once, not paid, not due yet, ambiguous), and how each paid one was paired: by
its payment id, or by account and amount. For the bank's report: its lines by what the bank did (paid,
rejected, returned) and, for paid lines, by how they paired (matched, not approved, ambiguous).

The flow accounts for every amount the bank paid: the approved total, less what is not paid, not due yet or
held as ambiguous, plus the approved amount again for each payment paid more than once, plus each paid
line's difference from its approved amount, plus paid lines no approval covers and paid lines held as
ambiguous, gives what the bank paid. It always does; the working paper shows it with formulas, so a CA can
see it hold without ArthTrace.

The case gives one or more approved lists and one or more bank payment reports, all in one currency.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from arth_engine.errors import InvariantBroken
from arth_engine.kernel.canonical import digest
from arth_engine.kernel.rules import RuleInfo

from ..assurance.model import PAID, REJECTED, RETURNED
from . import payment_execution
from .payment_execution import BY_ACCOUNT, BY_ID, LINE_STATUSES, PAYMENT_STATUSES, PaymentExecutionMatch

ID = "PAYMENT-EXECUTION-TOTALS"
VERSION = "0.1.0"
ZERO = Decimal("0.00")

PARAMS = {
    "payments": "every approved payment, by its status: " + ", ".join(PAYMENT_STATUSES),
    "lines": "every line of the bank's report, by what the bank did (paid, rejected, returned) and, for paid lines, by "
    "how they paired: " + ", ".join(LINE_STATUSES[:3]),
    "flow": "the approved total, less what is not paid, not due yet or held as ambiguous, plus the approved amount "
    "again for each payment paid more than once, plus each paid line's difference from its approved amount, plus paid "
    "lines no approval covers and paid lines held as ambiguous, gives what the bank paid",
    "files": "one or more approved lists and one or more bank payment reports per case, in one currency",
}

INFO = RuleInfo(
    id=ID,
    version=VERSION,
    basis="the approved payments and the bank's lines each totalled by status, and the flow from the approved total to "
    "what the bank paid",
    params=PARAMS,
)


def rule() -> dict[str, Any]:
    # No CA has confirmed this rule yet, so every value it makes is labelled that way.
    return {"id": ID, "version": VERSION, "params_sha256": digest(PARAMS), "ca_confirmed": False}


@dataclass(frozen=True)
class PaymentExecutionTotals:
    """What PAYMENT-EXECUTION-TOTALS hands to the working paper: the matching and the totals."""

    matched: PaymentExecutionMatch
    totals: dict[str, Any]
    rules: tuple[dict[str, Any], ...]


def _sum(values: Any) -> Decimal:
    return sum(values, ZERO)


def run(records: tuple[Any, ...], matched: PaymentExecutionMatch) -> PaymentExecutionTotals:
    payments, lines = matched.payments, matched.lines
    status = {record.id: matched.status(record.id) for record in (*payments, *lines)}

    approved: dict[str, Any] = {"count": len(payments), "amount": _sum(p.amount.amount for p in payments)}
    for name in PAYMENT_STATUSES:
        chosen = [payment for payment in payments if status[payment.id] == name]
        approved[name] = {"count": len(chosen), "amount": _sum(p.amount.amount for p in chosen)}
    approved[BY_ID] = sum(1 for payment in payments if matched.paired_by(payment.id) == BY_ID)
    approved[BY_ACCOUNT] = sum(1 for payment in payments if matched.paired_by(payment.id) == BY_ACCOUNT)

    report: dict[str, Any] = {"count": len(lines)}
    for name in (PAID, REJECTED, RETURNED):
        chosen = [line for line in lines if line.status == name]
        report[name] = {"count": len(chosen), "amount": _sum(line.amount.amount for line in chosen)}
    for name in LINE_STATUSES[:3]:  # how the paid lines paired
        chosen = [line for line in lines if status[line.id] == name]
        report[name] = {"count": len(chosen), "amount": _sum(line.amount.amount for line in chosen)}

    flow = {
        "approved": approved["amount"],
        "not_paid": approved["not paid"]["amount"],
        "not_due": approved["not due yet"]["amount"],
        "held": approved["ambiguous"]["amount"],
        "paid_again": _sum(matched.paid_again(payment) for payment in payments),
        "differences": _sum(matched.difference(payment) for payment in payments),
        "not_approved": report["not approved"]["amount"],
        "held_lines": report["ambiguous"]["amount"],
    }
    flow["from_approvals"] = (flow["approved"] - flow["not_paid"] - flow["not_due"] - flow["held"] + flow["paid_again"]
                              + flow["differences"] + flow["not_approved"] + flow["held_lines"])  # fmt: skip
    flow["paid"] = report[PAID]["amount"]
    if flow["from_approvals"] != flow["paid"]:
        raise InvariantBroken(f"the approved payments account for {flow['from_approvals']} and the bank paid {flow['paid']}")

    totals = {
        "payments": {
            "currency": payments[0].amount.currency,
            "runs_to": matched.runs_to,
            "approved": approved,
            "lines": report,
            "flow": flow,
            "report_period": {"first": min(line.executed_on for line in lines), "last": matched.runs_to},
            "approval_period": {"first": min(p.pay_from for p in payments), "last": max(p.pay_until for p in payments)},
            "links": len(matched.links),
            "ambiguities": len(matched.result.ambiguous),
        }
    }
    return PaymentExecutionTotals(matched=matched, totals=totals, rules=(payment_execution.rule(), rule()))
