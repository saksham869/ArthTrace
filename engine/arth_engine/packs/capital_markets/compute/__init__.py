"""Stage 6, compute: realised P&L first in, first out, open positions, and ICAI turnover.

Runs on the counted trades only, so a duplicate row set aside by R2 is never counted twice. A
position still open when the year's trades run out raises E13 (Info): the CA notes it.
"""
from __future__ import annotations

from datetime import date

from arth_engine.kernel.ids import finding_id
from arth_engine.model import Finding

from ..model import PnlResult, Trade
from . import fifo, turnover


def year_end(tax_year: str) -> date:
    """'2025-26' ends on 31 March 2026."""
    return date(int(tax_year[:4]) + 1, 3, 31)


def run(trades: tuple[Trade, ...], tax_year: str) -> PnlResult:
    matches, positions, unmatched = fifo.match_all(trades, year_end(tax_year))
    return PnlResult(
        matches=tuple(sorted(matches, key=lambda item: item.id)),
        open_positions=tuple(sorted(positions, key=lambda item: item.id)),
        unmatched_sales=tuple(sorted(unmatched, key=lambda item: item.id)),
        totals=turnover.totals(matches),
        rules=(fifo.rule(), turnover.rule()),
    )


def findings(pnl: PnlResult) -> list[Finding]:
    """E13 for each position still open at the end of the trades."""
    raised = []
    for position in pnl.open_positions:
        record_ids = tuple(leg.trade for leg in position.lots)
        what = (
            "open past its expiry: these files hold no closing trade or settlement for it"
            if position.past_expiry
            else "open at year end"
        )
        raised.append(
            Finding(
                id=finding_id(fifo.ID, fifo.VERSION, "E13", record_ids),
                check_id=fifo.ID,
                check_version=fifo.VERSION,
                code="E13",
                severity="info",
                record_ids=record_ids,
                detail={
                    "what": what,
                    "instrument_key": position.instrument_key,
                    "side": position.side,
                    "quantity": position.quantity,
                    "expiry_date": position.expiry_date,
                },
            )
        )
    return raised
