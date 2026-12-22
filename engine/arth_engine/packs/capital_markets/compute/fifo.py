"""PNL-FIFO: realised profit and loss, first in, first out (Engine Spec, calculations 1 and 2).

    F&O              per exchange and trading symbol: fills in time order; an opposite fill closes
                     the oldest open lots first. A short position (sell first) closes on the later buy.
    Equity intraday  per ISIN and day: that day's buys and sells are paired first, oldest with
                     oldest, up to the smaller side. Same-day buying and selling is speculative.
    Equity delivery  per ISIN: what is left of each day's buys joins a first-in-first-out queue;
                     a sale closes the oldest shares. A sale with nothing queued is listed, not guessed.

Realised P&L for each closed quantity = (sell price - buy price) x quantity, before charges, which
arrive with the contract notes. Listed shares held more than 12 months, trade date to trade date,
are long term. Each bucket's default treatment is a rule the CA can switch for a client later.

F&O groups by exchange and trading symbol, not by the instrument key, because NSE moved some live
contracts' expiry dates in FY 2025-26 without renaming them; the instrument key, which includes the
expiry date, would split such a contract in two. See testpack/README.md.
"""
from __future__ import annotations

import calendar
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import date

from arth_engine.kernel.canonical import digest
from arth_engine.kernel.ids import value_id
from arth_engine.kernel.rules import RuleInfo

from ..model import Leg, Match, OpenPosition, Trade, UnmatchedSale

ID = "PNL-FIFO"
VERSION = "0.1.0"
LONG_TERM_AFTER_MONTHS = 12

FO = "fo"
INTRADAY = "equity_intraday"
DELIVERY = "equity_delivery"

PARAMS = {
    "fo": "per exchange and trading symbol, fills in time order, first in first out; a short closes on the later buy",
    "equity_intraday": "per ISIN and day, the day's buys and sells paired oldest first, up to the smaller side",
    "equity_delivery": "per ISIN, leftover buys queued first in first out; a sale with no queued buy is listed",
    "long_term_after_months": LONG_TERM_AFTER_MONTHS,
    "buckets": {
        FO: "non-speculative business income",
        INTRADAY: "speculative business income",
        DELIVERY: "capital gains",
    },
    "charges": "not deducted yet; they come from the contract notes",
}

INFO = RuleInfo(
    id=ID,
    version=VERSION,
    basis="realised profit and loss, first in, first out, in the three groups an ITR-3 return reports: F&O as "
    "non-speculative business income, same-day equity as speculative business income, equity delivery as capital gains",
    params=PARAMS,
    jurisdiction="IN",
)


def rule() -> dict:
    # No CA has confirmed this rule yet, so every value it makes is labelled that way (demo check 6).
    return {"id": ID, "version": VERSION, "params_sha256": digest(PARAMS), "ca_confirmed": False}


@dataclass
class _Lot:
    trade: Trade
    remaining: int


def _order(trade: Trade) -> tuple:
    return (trade.trade_date, trade.trade_time, trade.source.document_sha256, trade.source.page or 0, trade.source.row)


def add_months(day: date, months: int) -> date:
    index = day.month - 1 + months
    year, month = day.year + index // 12, index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def is_long_term(bought: date, sold: date) -> bool:
    """Held more than 12 months: sold after the same date 12 months on."""
    return sold > add_months(bought, LONG_TERM_AFTER_MONTHS)


def _match(bucket: str, group: str, opening: Trade, closing: Trade, quantity: int) -> Match:
    buy, sell = (opening, closing) if opening.side == "BUY" else (closing, opening)
    holding_days = term = None
    if bucket == DELIVERY:
        bought, sold = date.fromisoformat(buy.trade_date), date.fromisoformat(sell.trade_date)
        holding_days = (sold - bought).days
        term = "long" if is_long_term(bought, sold) else "short"
    return Match(
        id=value_id(ID, VERSION, f"match|{bucket}", (opening.id, closing.id)),
        bucket=bucket,
        group=group,
        instrument_key=closing.instrument_key,
        quantity=quantity,
        buy=Leg(buy.id, buy.trade_date, buy.price),
        sell=Leg(sell.id, sell.trade_date, sell.price),
        opened_by=opening.side,
        closing_trade=closing.id,
        pnl=(sell.price - buy.price) * quantity,
        holding_days=holding_days,
        term=term,
    )


def _open(bucket: str, group: str, lots: list[_Lot], year_end: date) -> OpenPosition:
    latest = max((lot.trade for lot in lots), key=_order)
    expiry = latest.expiry_date
    return OpenPosition(
        id=value_id(ID, VERSION, f"open|{bucket}", (lot.trade.id for lot in lots)),
        bucket=bucket,
        group=group,
        instrument_key=latest.instrument_key,
        side="long" if lots[0].trade.side == "BUY" else "short",
        quantity=sum(lot.remaining for lot in lots),
        lots=tuple(Leg(lot.trade.id, lot.trade.trade_date, lot.trade.price) for lot in lots),
        lot_quantities=tuple(lot.remaining for lot in lots),
        expiry_date=expiry,
        past_expiry=expiry is not None and date.fromisoformat(expiry) <= year_end,
    )


def derivative_group(trade: Trade) -> str:
    venue = trade.instrument_key.split("|", 1)[0]
    return f"{venue}|{trade.symbol}"


def equity_group(trade: Trade) -> str:
    return f"ISIN|{trade.isin}" if trade.isin else trade.instrument_key


def _derivatives(trades: list[Trade], year_end: date, matches: list, positions: list) -> None:
    groups: dict[str, list[Trade]] = defaultdict(list)
    for trade in trades:
        groups[derivative_group(trade)].append(trade)
    for group in sorted(groups):
        queue: deque[_Lot] = deque()
        for fill in sorted(groups[group], key=_order):
            remaining = fill.quantity
            while remaining and queue and queue[0].trade.side != fill.side:
                lot = queue[0]
                quantity = min(remaining, lot.remaining)
                matches.append(_match(FO, group, lot.trade, fill, quantity))
                lot.remaining -= quantity
                remaining -= quantity
                if lot.remaining == 0:
                    queue.popleft()
            if remaining:
                queue.append(_Lot(fill, remaining))
        if queue:
            positions.append(_open(FO, group, list(queue), year_end))


def _equity(trades: list[Trade], year_end: date, matches: list, positions: list, unmatched: list) -> None:
    groups: dict[str, list[Trade]] = defaultdict(list)
    for trade in trades:
        groups[equity_group(trade)].append(trade)
    for group in sorted(groups):
        held: deque[_Lot] = deque()
        days: dict[str, list[Trade]] = defaultdict(list)
        for fill in sorted(groups[group], key=_order):
            days[fill.trade_date].append(fill)
        for day in sorted(days):
            buys = [_Lot(fill, fill.quantity) for fill in days[day] if fill.side == "BUY"]
            sells = [_Lot(fill, fill.quantity) for fill in days[day] if fill.side == "SELL"]

            # Same-day buys and sells first: speculative, oldest paired with oldest.
            b = s = 0
            while b < len(buys) and s < len(sells):
                buy, sell = buys[b], sells[s]
                quantity = min(buy.remaining, sell.remaining)
                opening, closing = (buy.trade, sell.trade) if _order(buy.trade) < _order(sell.trade) else (sell.trade, buy.trade)
                matches.append(_match(INTRADAY, group, opening, closing, quantity))
                buy.remaining -= quantity
                sell.remaining -= quantity
                if buy.remaining == 0:
                    b += 1
                if sell.remaining == 0:
                    s += 1

            # What is left is delivery: sales close the oldest held shares, purchases join the queue.
            for sale in sells[s:]:
                remaining = sale.remaining
                while remaining and held:
                    lot = held[0]
                    quantity = min(remaining, lot.remaining)
                    matches.append(_match(DELIVERY, group, lot.trade, sale.trade, quantity))
                    lot.remaining -= quantity
                    remaining -= quantity
                    if lot.remaining == 0:
                        held.popleft()
                if remaining:
                    unmatched.append(
                        UnmatchedSale(
                            id=value_id(ID, VERSION, "unmatched_sale", (sale.trade.id,)),
                            group=group,
                            instrument_key=sale.trade.instrument_key,
                            trade=sale.trade.id,
                            quantity=remaining,
                            price=sale.trade.price,
                            date=sale.trade.trade_date,
                        )
                    )
            for purchase in buys[b:]:
                if purchase.remaining:
                    held.append(_Lot(purchase.trade, purchase.remaining))
        if held:
            positions.append(_open(DELIVERY, group, list(held), year_end))


def match_all(trades: tuple[Trade, ...], year_end: date) -> tuple[list[Match], list[OpenPosition], list[UnmatchedSale]]:
    matches: list[Match] = []
    positions: list[OpenPosition] = []
    unmatched: list[UnmatchedSale] = []
    _derivatives([trade for trade in trades if trade.segment == "FO"], year_end, matches, positions)
    _equity([trade for trade in trades if trade.segment == "EQ"], year_end, matches, positions, unmatched)
    return matches, positions, unmatched
