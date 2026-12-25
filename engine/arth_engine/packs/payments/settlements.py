"""A settlement: the lines a gateway paid out together, in one bank transfer with one UTR.

group() gathers a report's settled lines by their settlement_id, in the order the report first shows each
settlement. A settlement's net is what its lines gave less what they took, as the report gives them; the
bank transfer should be that amount. Its id is a record id on its first line, so the same report always
gives the same settlements.

SETTLEMENT-SAME: a settlement's lines must agree on its UTR, the date it was settled and the currency. Where
they do not, its lines raise E21, "field disagrees" (high), and the settlement is not matched to the bank,
since the engine cannot tell which UTR or date is the settlement's: the CA finds which line is wrong.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from arth_engine.kernel.ids import finding_id, record_id
from arth_engine.model import Finding, SourceLocation

from .lines import place
from .model import SettlementLine

ID = "SETTLEMENT-SAME"
VERSION = "0.1.0"
CODE = "E21"


@dataclass(frozen=True)
class Settlement:
    id: str
    settlement_id: str
    utr: str  # its lines' UTR, "" where the report gives none; its first line's where they disagree
    settled_on: str  # its lines' date, its first line's where they disagree
    currency: str
    net: Decimal  # what its lines gave less what they took
    lines: tuple[str, ...]  # its lines' ids, in report order
    agrees: bool  # whether its lines agree on the UTR, the date and the currency
    source: SourceLocation  # its first line's place

    def to_canonical(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "settlement_id": self.settlement_id,
            "utr": self.utr,
            "settled_on": self.settled_on,
            "currency": self.currency,
            "net": self.net,
            "lines": list(self.lines),
            "agrees": self.agrees,
            "source": self.source.to_canonical(),
        }


def _lines(records: tuple[object, ...]) -> list[SettlementLine]:
    found = [record for record in records if isinstance(record, SettlementLine)]
    return sorted(found, key=lambda line: (line.source.document_sha256, line.sequence))


def _by_settlement(records: tuple[object, ...]) -> dict[str, list[SettlementLine]]:
    grouped: dict[str, list[SettlementLine]] = {}
    for line in _lines(records):
        if line.settlement_id:
            grouped.setdefault(line.settlement_id, []).append(line)
    return grouped


def _differs(lines: list[SettlementLine]) -> list[str]:
    """What a settlement's lines disagree on, in words, with each value they give."""
    said = []
    for field, words in (("settlement_utr", "UTR"), ("settled_on", "date")):
        values = sorted({getattr(line, field) or "(none)" for line in lines})
        if len(values) > 1:
            said.append(f"its {words} ({', '.join(values)})")
    currencies = sorted({line.amount.currency for line in lines})
    if len(currencies) > 1:
        said.append(f"its currency ({', '.join(currencies)})")
    return said


def group(records: tuple[object, ...]) -> tuple[Settlement, ...]:
    settlements = []
    for settlement_id, lines in _by_settlement(records).items():
        first = lines[0]
        settlements.append(
            Settlement(
                id=record_id("settlement", first.source.document_sha256, first.source.page, first.source.row),
                settlement_id=settlement_id,
                utr=first.settlement_utr,
                settled_on=first.settled_on,
                currency=first.amount.currency,
                net=sum((line.net for line in lines), Decimal("0.00")),
                lines=tuple(line.id for line in lines),
                agrees=not _differs(lines),
                source=first.source,
            )
        )
    return tuple(settlements)


def run(records: tuple[object, ...]) -> list[Finding]:
    findings = []
    for settlement_id, lines in _by_settlement(records).items():
        differs = _differs(lines)
        if not differs:
            continue
        record_ids = tuple(line.id for line in lines)
        findings.append(
            Finding(
                id=finding_id(ID, VERSION, CODE, record_ids),
                check_id=ID,
                check_version=VERSION,
                code=CODE,
                severity="high",
                record_ids=record_ids,
                detail={
                    "what": (
                        f"the {len(lines)} lines of settlement {settlement_id} disagree on {' and '.join(differs)}, so "
                        "the engine does not match it to the bank; the CA finds which line is wrong"
                    ),
                    "settlement_id": settlement_id,
                    "lines": [place(line, "a line of the settlement") for line in lines],
                },
            )
        )
    return findings
