"""PAYMENT-APPROVER: a payment must be approved by someone other than the person who prepared it.

A company's own rule for payments is that one person prepares a payment and another approves it, so that no
one person can send money alone. An approved payment whose approved_by is its prepared_by (in any case)
raises E24, "approved by its preparer" (high): the list shows no second person's approval for it. The
payment is still checked against the bank like any other; a CA's decision on the finding records the
review and changes no figure. A list a CA's map reads may give no preparer: who prepared a payment is then
not known, and the check is not made for it.
"""
from __future__ import annotations

from typing import Any

from arth_engine.kernel.ids import finding_id
from arth_engine.model import Finding

from .model import ApprovedPayment

ID = "PAYMENT-APPROVER"
VERSION = "0.1.0"
CODE = "E24"


def place(record: Any, role: str) -> dict[str, Any]:
    """Where a record is, for a finding: its file, page and row, and what it is to the finding."""
    source = record.source
    return {"record": record.id, "document_sha256": source.document_sha256, "page": source.page, "row": source.row,
            "role": role}  # fmt: skip


def run(records: tuple[object, ...]) -> list[Finding]:
    findings = []
    for payment in (record for record in records if isinstance(record, ApprovedPayment)):
        if not payment.prepared_by or payment.prepared_by.casefold() != payment.approved_by.casefold():
            continue
        findings.append(
            Finding(
                id=finding_id(ID, VERSION, CODE, (payment.id,)),
                check_id=ID,
                check_version=VERSION,
                code=CODE,
                severity="high",
                record_ids=(payment.id,),
                detail={
                    "what": (
                        f"the payment {payment.payment_id} of {payment.amount.amount} to {payment.beneficiary} was "
                        f"prepared and approved by the same person, {payment.approved_by}, on {payment.approved_on}; "
                        "the list shows no second person's approval"
                    ),
                    "payment_id": payment.payment_id,
                    "approved_by": payment.approved_by,
                    "lines": [place(payment, "the approved payment")],
                },
            )
        )
    return findings
