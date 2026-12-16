"""Capital-markets records: trades, the quantities FIFO closes, and what stays open.

Moved here from the kernel's model in step 2 of the shared-engine plan; their canonical forms are
unchanged, so every record digest stays the same. Each trade carries the id of the raw row it came
from and that row's source location, which is all the kernel asks of a record.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from arth_engine.model import SourceLocation


@dataclass(frozen=True)
class Trade:
    id: str
    raw_row_id: str
    trade_id: str
    order_id: str
    instrument_key: str
    symbol: str
    isin: str | None
    exchange: str
    segment: str  # "EQ" or "FO"
    side: str  # "BUY" or "SELL"
    quantity: int
    price: Decimal  # fixed at 6 places
    trade_date: str  # YYYY-MM-DD
    trade_time: str  # ISO 8601 with +05:30 stated
    expiry_date: str | None
    settlement_date: str | None  # filled from contract notes from week 2
    source: SourceLocation

    def to_canonical(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "raw_row_id": self.raw_row_id,
            "trade_id": self.trade_id,
            "order_id": self.order_id,
            "instrument_key": self.instrument_key,
            "symbol": self.symbol,
            "isin": self.isin,
            "exchange": self.exchange,
            "segment": self.segment,
            "side": self.side,
            "quantity": self.quantity,
            "price": self.price,
            "trade_date": self.trade_date,
            "trade_time": self.trade_time,
            "expiry_date": self.expiry_date,
            "settlement_date": self.settlement_date,
            "source": self.source.to_canonical(),
        }

    def facts(self) -> dict[str, Any]:
        """What the trade says, without where it was found."""
        data = self.to_canonical()
        for key in ("id", "raw_row_id", "source"):
            data.pop(key)
        return data


@dataclass(frozen=True)
class Leg:
    """One side of a closed quantity: the trade record, its date and its price."""

    trade: str  # Trade.id
    date: str
    price: Decimal

    def to_canonical(self) -> dict[str, Any]:
        return {"trade": self.trade, "date": self.date, "price": self.price}


@dataclass(frozen=True)
class Match:
    """A closed quantity: one opening lot paired first in, first out with one closing trade."""

    id: str
    bucket: str  # "fo", "equity_intraday" or "equity_delivery"
    group: str  # what FIFO pairs within: exchange and trading symbol for F&O, ISIN for equity
    instrument_key: str
    quantity: int
    buy: Leg
    sell: Leg
    opened_by: str  # "BUY" or "SELL": a short position opens with the sell
    closing_trade: str  # Trade.id of the trade that closed it
    pnl: Decimal  # (sell price - buy price) x quantity, before charges
    holding_days: int | None = None  # equity delivery only
    term: str | None = None  # "short" or "long", equity delivery only

    def to_canonical(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "bucket": self.bucket,
            "group": self.group,
            "instrument_key": self.instrument_key,
            "quantity": self.quantity,
            "buy": self.buy.to_canonical(),
            "sell": self.sell.to_canonical(),
            "opened_by": self.opened_by,
            "closing_trade": self.closing_trade,
            "pnl": self.pnl,
            "holding_days": self.holding_days,
            "term": self.term,
        }


@dataclass(frozen=True)
class OpenPosition:
    """Quantity still open when the year's trades run out (Engine Spec, E13)."""

    id: str
    bucket: str
    group: str
    instrument_key: str
    side: str  # "long" or "short"
    quantity: int
    lots: tuple[Leg, ...]
    lot_quantities: tuple[int, ...]
    expiry_date: str | None
    past_expiry: bool  # a derivative that expired inside the year with no closing trade in these files

    def to_canonical(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "bucket": self.bucket,
            "group": self.group,
            "instrument_key": self.instrument_key,
            "side": self.side,
            "quantity": self.quantity,
            "lots": [
                dict(leg.to_canonical(), quantity=quantity) for leg, quantity in zip(self.lots, self.lot_quantities)
            ],
            "expiry_date": self.expiry_date,
            "past_expiry": self.past_expiry,
        }


@dataclass(frozen=True)
class UnmatchedSale:
    """A delivery sale with no purchase in these files, such as shares bought in an earlier year.

    Its cost is unknown, so no gain is computed and nothing is guessed.
    """

    id: str
    group: str
    instrument_key: str
    trade: str  # Trade.id
    quantity: int
    price: Decimal
    date: str

    def to_canonical(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "group": self.group,
            "instrument_key": self.instrument_key,
            "trade": self.trade,
            "quantity": self.quantity,
            "price": self.price,
            "date": self.date,
        }


@dataclass(frozen=True)
class PnlResult:
    """Realised profit and loss, open positions and ICAI turnover, before charges."""

    matches: tuple[Match, ...]
    open_positions: tuple[OpenPosition, ...]
    unmatched_sales: tuple[UnmatchedSale, ...]
    totals: dict[str, Any]
    rules: tuple[dict[str, Any], ...]
