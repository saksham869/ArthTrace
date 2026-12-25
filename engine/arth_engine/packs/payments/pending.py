"""SETTLEMENT-PENDING: a payment taken more than DAYS days before the report ends, and not settled.

A report runs to its latest date: the latest day any of its lines was created or settled. A payment with no
settlement, taken more than DAYS days before that, raises E23, "payment not settled" (medium): the gateway
may be holding it, or it may have been settled in a report the case does not have. Payments taken in the
report's last DAYS days are not settled yet in the ordinary way, and raise nothing. Refunds, chargebacks
and adjustments with no settlement raise nothing either: they come out of a later settlement.
"""
from __future__ import annotations

from datetime import date

from arth_engine.kernel.ids import finding_id
from arth_engine.model import Finding

from .lines import place
from .model import PAYMENT, SettlementLine

ID = "SETTLEMENT-PENDING"
VERSION = "0.1.0"
CODE = "E23"
DAYS = 7


def runs_to(lines: list[SettlementLine]) -> str:
    """The report's latest date: the latest day any of its lines was created or settled."""
    return max(max(line.created_on, line.settled_on) for line in lines)


def run(records: tuple[object, ...]) -> list[Finding]:
    lines = [record for record in records if isinstance(record, SettlementLine)]
    if not lines:
        return []
    last = runs_to(lines)
    findings = []
    for line in lines:
        if line.type != PAYMENT or line.settlement_id:
            continue
        waited = (date.fromisoformat(last) - date.fromisoformat(line.created_on)).days
        if waited <= DAYS:
            continue
        findings.append(
            Finding(
                id=finding_id(ID, VERSION, CODE, (line.id,)),
                check_id=ID,
                check_version=VERSION,
                code=CODE,
                severity="medium",
                record_ids=(line.id,),
                detail={
                    "what": (
                        f"the payment {line.entity_id} of {line.amount.amount} taken on {line.created_on} is not settled "
                        f"in a report that runs to {last}, {waited} days later; this check allows {DAYS}, so ask the "
                        "gateway whether it is held, or settled in a report the case does not have"
                    ),
                    "amount": str(line.amount.amount),
                    "days": waited,
                    "lines": [place(line, "the payment")],
                },
            )
        )
    return findings
