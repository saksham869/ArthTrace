"""SETTLEMENT-LINES: each line's credit or debit must follow from its amount, fee and tax.

A payment gives its settlement its amount less the gateway's fee and the tax on the fee; a refund or a
chargeback takes its amount, plus any fee and tax on it; an adjustment does one or the other, as its debit
says. Where the report's credit or debit is not that, the line raises E20, "field disagrees" (high): the fee
or the tax may be wrong, a fee may include its tax where the report says it does not, or the credit may be.
The line counts as the report gives it, since that is the money that moved; a CA's decision on the
finding records the review and changes no figure.
"""
from __future__ import annotations

from typing import Any

from arth_engine.kernel.ids import finding_id
from arth_engine.model import Finding

from .model import SettlementLine

ID = "SETTLEMENT-LINES"
VERSION = "0.1.0"
CODE = "E20"


def place(record: Any, role: str) -> dict[str, Any]:
    source = record.source
    return {"record": record.id, "document_sha256": source.document_sha256, "page": source.page, "row": source.row,
            "role": role}  # fmt: skip


def run(records: tuple[object, ...]) -> list[Finding]:
    findings = []
    for line in (record for record in records if isinstance(record, SettlementLine)):
        if line.net == line.expected:
            continue
        verb = "takes" if line.takes else "gives"
        should, says = abs(line.expected), abs(line.net)
        difference = line.net - line.expected
        findings.append(
            Finding(
                id=finding_id(ID, VERSION, CODE, (line.id,)),
                check_id=ID,
                check_version=VERSION,
                code=CODE,
                severity="high",
                record_ids=(line.id,),
                detail={
                    "what": (
                        f"the {line.type} {line.entity_id} of {line.amount.amount} on {line.created_on} has a fee of "
                        f"{line.fee.amount} and tax of {line.tax.amount}, so it {verb} {should}; the report says it "
                        f"{verb} {says}, {abs(difference)} {'more' if difference > 0 else 'less'} for the merchant"
                    ),
                    "expected": str(line.expected),
                    "reported": str(line.net),
                    "difference": str(difference),
                    "lines": [place(line, "the settlement line")],
                },
            )
        )
    return findings
