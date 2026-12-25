"""TDS-CREDIT: each line of tax deducted that Form 26AS does not mark final.

The department gives the return credit for the tax Form 26AS reflects, so a line whose status of booking is not F is
raised for the CA before the return claims it:

    E35, tax deducted not final in Form 26AS. U, unmatched (high): the deductor has not deposited the tax, or gave
         wrong details of the payment, so the credit is not booked until it corrects them. O, overbooked (high): the
         payment matched, but the deductor's statement claims more against it than was deposited. P, provisional
         (medium): a government deductor's statement, final once its Pay and Accounts Officer verifies the payment.

A line with no status of booking, as the AIS's lines come, raises nothing here. The check changes no line and sets
nothing aside, so a CA's decision on it records the review and changes no figure.
"""
from __future__ import annotations

from typing import Any

from arth_engine.kernel.ids import finding_id
from arth_engine.model import Finding

from .model import STATUSES, TdsLine

ID = "TDS-CREDIT"
VERSION = "0.1.0"
CODE = "E35"
SEVERITY = {"U": "high", "O": "high", "P": "medium"}
ADVICE = {
    "U": "the deductor has not deposited the tax, or gave wrong details of the payment, so the credit is not booked; ask "
         "the deductor to deposit it or correct its statement before the return claims it",
    "O": "the payment matched, but the deductor's statement claims more against it than was deposited; ask the deductor "
         "to correct its statement before the return claims it",
    "P": "a government deductor's statement, final once its Pay and Accounts Officer verifies the payment; the CA notes "
         "it and looks again before filing",
}  # fmt: skip


def place(line: TdsLine, role: str = "the line in Form 26AS") -> dict[str, Any]:
    source = line.source
    return {"record": line.id, "document_sha256": source.document_sha256, "page": source.page, "row": source.row,
            "role": role}  # fmt: skip


def run(records: tuple[object, ...]) -> list[Finding]:
    findings: list[Finding] = []
    for line in (record for record in records if isinstance(record, TdsLine)):
        if line.status not in SEVERITY:
            continue
        deposited = (f", {line.tds_deposited.amount} shown as deposited" if line.tds_deposited is not None else "")
        words = STATUSES[line.status]
        findings.append(
            Finding(
                id=finding_id(ID, VERSION, CODE, (line.id,)),
                check_id=ID,
                check_version=VERSION,
                code=CODE,
                severity=SEVERITY[line.status],
                record_ids=(line.id,),
                detail={
                    "what": (
                        f"Form 26AS marks the tax {line.deductor} ({line.tan}) deducted under section {line.section} on "
                        f"{line.paid_on} as {words} ({line.status}), {line.tax_deducted.amount} deducted{deposited}: "
                        f"{ADVICE[line.status]}"
                    ),
                    "status": line.status,
                    "deductor": line.deductor,
                    "tan": line.tan,
                    "section": line.section,
                    "paid_on": line.paid_on,
                    "tax_deducted": str(line.tax_deducted.amount),
                    "tds_deposited": str(line.tds_deposited.amount) if line.tds_deposited is not None else None,
                    "lines": [place(line)],
                },
            )
        )
    return findings
