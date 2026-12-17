"""R2, duplicate rows inside the tradebook. Raises E4.

Two rows are the same trade when they share exchange, segment, trade date and trade ID. The earlier
row is counted and the later one set aside, and the CA sees both (Engine Spec, E4: "both rows, and
which one is counted"). If the copies disagree on any field, the finding says so and is raised as
high severity. A CA who rejects the finding says the rows are two trades, and both are counted
(model.set_aside). Week 2 extends R2 to the contract notes.
"""
from __future__ import annotations

from arth_engine.kernel.ids import finding_id
from arth_engine.model import Finding

from ..model import Trade

ID = "R2"
VERSION = "0.1.0"
CODE = "E4"


def run(trades: tuple[Trade, ...]) -> list[Finding]:
    groups: dict[tuple[str, str, str, str], list[Trade]] = {}
    for trade in sorted(trades, key=lambda t: (t.source.document_sha256, t.source.row)):
        key = (trade.exchange, trade.segment, trade.trade_date, trade.trade_id)
        groups.setdefault(key, []).append(trade)

    findings: list[Finding] = []
    for key in sorted(groups):
        copies = groups[key]
        if len(copies) < 2:
            continue
        counted, *excluded = copies
        exact = all(other.facts() == counted.facts() for other in excluded)
        record_ids = tuple(trade.id for trade in copies)
        findings.append(
            Finding(
                id=finding_id(ID, VERSION, CODE, record_ids),
                check_id=ID,
                check_version=VERSION,
                code=CODE,
                severity="medium" if exact else "high",
                record_ids=record_ids,
                detail={
                    "what": "duplicate row" if exact else "same trade ID with different values",
                    "exchange": key[0],
                    "segment": key[1],
                    "trade_date": key[2],
                    "trade_id": key[3],
                    "rows": [trade.source.row for trade in copies],
                    "counted": counted.id,
                    "excluded": [trade.id for trade in excluded],
                },
            )
        )
    return findings
