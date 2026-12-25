"""MATCH-AIS-TRADES: each sale the AIS records, found among the delivery sales in the client's tradebooks.

A share bought and sold on the same day never leaves the demat account, so the AIS, whose sales of securities come
from depositories and the registrars of mutual funds, lists only what was delivered out of it. The engine finds each
delivery sale in the tradebooks as PNL-FIFO does: per ISIN and day, the day's sales less what that day's buys pair
with, whether they close shares the files show being bought or shares held from before. Each AIS sale pairs with
the delivery sale of the same ISIN and exactly its quantity within DAYS days, since a depository records a sale when
the shares leave the account, a day or more after the trade. One AIS sale pairs with one delivery sale.

    E33, sale not in the files (high): the AIS records a sale that no tradebook in the case shows. The shares may
         have been sold through another broker or from another demat account, which the CA asks the client for, or
         the AIS may be wrong, which the client can tell the department through the AIS's feedback. A mutual fund's
         units (an ISIN that starts INF) bought from the fund itself are never in a tradebook, so their sale is
         raised at medium severity, for the CA to note.
    E34, sale not in the AIS (low): a delivery sale in the tradebooks that the AIS does not list. The AIS may not
         carry it yet, or may give it another date or quantity; a return that reports it is still right.
    E16, ambiguous match (medium): two or more pairings fit; the engine lists them, picks none, and the CA decides.

Values never decide a pairing: the AIS's sale value is often an estimate at the best price it has, such as the
day's closing price, so the difference from what the trades sold for is shown beside each pair, never raised. A
delivery sale whose trades give no ISIN cannot be compared, and is listed as such.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from arth_engine.kernel.canonical import digest
from arth_engine.kernel.ids import finding_id, value_id
from arth_engine.kernel.match import Link, MatchResult, MatchSpec, Side, match
from arth_engine.kernel.rules import RuleInfo
from arth_engine.model import CaseInput, Finding
from arth_engine.workflow import Matching

from ..ais.model import AisSale
from ..capital_markets.compute import fifo, year_end
from ..capital_markets.model import Trade

ID = "MATCH-AIS-TRADES"
VERSION = "0.1.0"
DAYS = 5
NOT_IN_FILES = "E33"
NOT_IN_AIS = "E34"
AMBIGUOUS = "E16"
FOUND = "found"
AIS_STATUSES = (FOUND, "not in the files", "ambiguous")
SALE_STATUSES = (FOUND, "not in the AIS", "ambiguous", "no ISIN")

PARAMS = {
    "pairs": "an AIS sale with a delivery sale in the tradebooks of the same ISIN",
    "quantities": "equal",
    "days": DAYS,
    "dates": "the AIS's date of sale or transfer against the day the trades were made",
    "delivery": "per ISIN and day, the day's sales less what that day's buys pair with, as PNL-FIFO finds them",
    "passes": "one to one; ambiguous answers are listed, never picked",
    "values": "shown beside each pair and never used to pair, since the AIS's value is often an estimate",
}

INFO = RuleInfo(
    id=ID,
    version=VERSION,
    basis="each AIS sale paired with the one delivery sale in the tradebooks of its ISIN and exact quantity within "
    "five days; a sale that could pair more than one way is listed, never picked",
    params=PARAMS,
)


def rule() -> dict[str, Any]:
    # No CA has confirmed this rule yet, so every value it makes is labelled that way.
    return {"id": ID, "version": VERSION, "params_sha256": digest(PARAMS), "ca_confirmed": False}


@dataclass(frozen=True)
class DeliverySale:
    """Shares delivered out of the demat account on one day, as the tradebooks show it: per ISIN and day, the sales
    that no buy of that day pairs with."""

    id: str
    isin: str  # "" when the trades give none
    symbol: str
    sold_on: str  # YYYY-MM-DD, the day the trades were made
    quantity: int
    value: Decimal  # the shares at the prices they sold for, before charges
    trades: tuple[str, ...]  # the sale trades, in the order they were made

    def to_canonical(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "isin": self.isin,
            "symbol": self.symbol,
            "sold_on": self.sold_on,
            "quantity": self.quantity,
            "value": self.value,
            "trades": list(self.trades),
        }


def _exact(value: Decimal) -> Decimal:
    """A value at two places when that loses no digit, as 1323.600000 is 1323.60; otherwise as it is."""
    paisa = value.quantize(Decimal("0.01"))
    return paisa if paisa == value else value


def delivery_sales(trades: tuple[Trade, ...], tax_year: str) -> tuple[DeliverySale, ...]:
    """The tradebooks' delivery sales, from PNL-FIFO's own pairing: what each day's sales close of the shares held,
    and what they sell of shares the files never show being bought."""
    equity = tuple(trade for trade in trades if trade.segment == "EQ")
    closed, _, unmatched = fifo.match_all(equity, year_end(tax_year))
    by_id = {trade.id: trade for trade in equity}
    parts: dict[tuple[str, str], list[tuple[str, int, Decimal]]] = defaultdict(list)
    for item in closed:
        if item.bucket == fifo.DELIVERY:
            parts[(item.group, item.sell.date)].append((item.sell.trade, item.quantity, item.sell.price))
    for sale in unmatched:
        parts[(sale.group, sale.date)].append((sale.trade, sale.quantity, sale.price))
    found = []
    for (_, day), items in parts.items():
        ids = sorted({trade for trade, _, _ in items}, key=lambda trade: (by_id[trade].trade_time, by_id[trade].trade_id))
        first = by_id[ids[0]]
        found.append(
            DeliverySale(
                id=value_id(ID, VERSION, "delivery_sale", ids),
                isin=first.isin or "",
                symbol=first.symbol,
                sold_on=day,
                quantity=sum(quantity for _, quantity, _ in items),
                value=_exact(sum((Decimal(quantity) * price for _, quantity, price in items), Decimal("0"))),
                trades=tuple(ids),
            )
        )
    return tuple(sorted(found, key=lambda sale: (sale.sold_on, sale.isin, sale.symbol)))


def _isin(record: AisSale | DeliverySale) -> tuple[str]:
    return (record.isin,)


def _quantity(record: AisSale | DeliverySale) -> Decimal:
    return Decimal(record.quantity)


def _day(record: AisSale | DeliverySale) -> date:
    return date.fromisoformat(record.sold_on)


SPEC = MatchSpec(
    rule_id=ID,
    rule_version=VERSION,
    left=Side("ais", key=_isin, amount=_quantity, date=_day),
    right=Side("trades", key=_isin, amount=_quantity, date=_day),
    days=DAYS,
    max_group=1,
)


@dataclass(frozen=True)
class AisTradesMatch:
    """What MATCH-AIS-TRADES hands to the computation and the working paper."""

    ais: tuple[AisSale, ...]  # every sale the AIS lists, by date, then as the file lists them
    sales: tuple[DeliverySale, ...]  # every delivery sale in the tradebooks, by date
    result: MatchResult

    def link_of(self, record_id: str) -> Link | None:
        return next((link for link in self.result.links if record_id in link.left + link.right), None)

    def status(self, record_id: str) -> str:
        """An AIS sale's status, one of AIS_STATUSES, or a delivery sale's, one of SALE_STATUSES."""
        if self.link_of(record_id) is not None:
            return FOUND
        if any(record_id in item.left + item.right for item in self.result.ambiguous):
            return "ambiguous"
        sale = next((item for item in self.sales if item.id == record_id), None)
        if sale is None:
            return "not in the files"
        return "not in the AIS" if sale.isin else "no ISIN"

    def partner_of(self, record_id: str) -> AisSale | DeliverySale | None:
        """The sale on the other side of a pair: the delivery sale an AIS sale was found as, or the reverse."""
        link = self.link_of(record_id)
        if link is None:
            return None
        other = link.right[0] if record_id in link.left else link.left[0]
        return next((item for item in (*self.ais, *self.sales) if item.id == other), None)

    def difference(self, sale: AisSale) -> Decimal:
        """The AIS's value less what the trades sold the shares for, for an AIS sale found in the tradebooks; zero for
        one not found."""
        partner = self.partner_of(sale.id)
        if not isinstance(partner, DeliverySale):
            return Decimal("0.00")
        return sale.consideration.amount - partner.value


def _place(source: Any, record: str, role: str) -> dict[str, Any]:
    return {"record": record, "document_sha256": source.document_sha256, "page": source.page, "row": source.row,
            "role": role}  # fmt: skip


def run(records: tuple[Any, ...], case: CaseInput) -> Matching:
    """Stage 5: the AIS's sales against the tradebooks' delivery sales."""
    ais = tuple(
        sorted((r for r in records if isinstance(r, AisSale)), key=lambda s: (s.sold_on, s.source.document_sha256, s.sequence))
    )
    trades = {record.id: record for record in records if isinstance(record, Trade)}
    sales = delivery_sales(tuple(trades.values()), case.tax_year)
    result = match(ais, [sale for sale in sales if sale.isin], SPEC)
    matched = AisTradesMatch(ais=ais, sales=sales, result=result)
    ais_by_id = {sale.id: sale for sale in ais}
    sale_by_id = {sale.id: sale for sale in sales}

    def trade_places(sale: DeliverySale) -> list[dict[str, Any]]:
        return [_place(trades[trade].source, trade, "a sale in the tradebook") for trade in sale.trades]

    findings: list[Finding] = []
    for item in result.unmatched:
        if item.side == "left":
            found = ais_by_id[item.id]
            advice = (
                "these are a mutual fund's units, which a tradebook shows only when they were bought on an exchange, so "
                "the CA looks for the sale in the fund's statement of account, and notes it"
                if found.fund_units
                else "ask the client for the broker or demat account it came from, or tell the department through the "
                "AIS's feedback if it is wrong"
            )
            findings.append(
                Finding(
                    id=finding_id(ID, VERSION, NOT_IN_FILES, (found.id,)),
                    check_id=ID,
                    check_version=VERSION,
                    code=NOT_IN_FILES,
                    severity="medium" if found.fund_units else "high",
                    record_ids=(found.id,),
                    detail={
                        "what": (
                            f"the AIS records a sale of {found.quantity} of {found.isin}"
                            f"{f' ({found.security})' if found.security else ''} on {found.sold_on}, for "
                            f"{found.consideration.amount}, and no tradebook in the case shows a delivery sale of that "
                            f"quantity within {DAYS} days: {advice}"
                        ),
                        "isin": found.isin,
                        "security": found.security,
                        "sold_on": found.sold_on,
                        "quantity": str(found.quantity),
                        "consideration": str(found.consideration.amount),
                        "fund_units": found.fund_units,
                        "days": DAYS,
                        "lines": [_place(found.source, found.id, "the sale in the AIS")],
                    },
                )
            )
        else:
            delivered = sale_by_id[item.id]
            findings.append(
                Finding(
                    id=finding_id(ID, VERSION, NOT_IN_AIS, delivered.trades),
                    check_id=ID,
                    check_version=VERSION,
                    code=NOT_IN_AIS,
                    severity="low",
                    record_ids=delivered.trades,
                    detail={
                        "what": (
                            f"the tradebooks deliver {delivered.quantity} of {delivered.isin} ({delivered.symbol}) out of "
                            f"the demat account on {delivered.sold_on}, sold for {delivered.value}, and the AIS lists no "
                            f"sale of that quantity within {DAYS} days: it may not carry it yet, or may give it another "
                            "date or quantity; a return that reports the sale is still right"
                        ),
                        "isin": delivered.isin,
                        "symbol": delivered.symbol,
                        "sold_on": delivered.sold_on,
                        "quantity": delivered.quantity,
                        "value": str(delivered.value),
                        "days": DAYS,
                        "lines": trade_places(delivered),
                    },
                )
            )
    for item in result.ambiguous:
        held = [ais_by_id[record] for record in item.left]
        delivered = [sale_by_id[record] for record in item.right]
        record_ids = tuple(sale.id for sale in held) + tuple(trade for sale in delivered for trade in sale.trades)
        findings.append(
            Finding(
                id=finding_id(ID, VERSION, AMBIGUOUS, record_ids),
                check_id=ID,
                check_version=VERSION,
                code=AMBIGUOUS,
                severity="medium",
                record_ids=record_ids,
                detail={
                    "what": f"{item.why}; the engine picks none, so the CA decides which pair",
                    "isin": (held or delivered)[0].isin,
                    "lines": [_place(sale.source, sale.id, "a sale in the AIS") for sale in held]
                    + [place for sale in delivered for place in trade_places(sale)],
                },
            )
        )
    not_in_files = sum(1 for finding in findings if finding.code == NOT_IN_FILES)
    not_in_ais = sum(1 for finding in findings if finding.code == NOT_IN_AIS)
    note = (
        f"{len(result.links)} of {len(ais)} AIS sales found among {len(sales)} delivery sales in the tradebooks; "
        f"{not_in_files} not in the files, {not_in_ais} delivery sales not in the AIS, {len(result.ambiguous)} ambiguous"
    )
    return Matching(
        result=matched,
        groups={"delivery_sales": sales, "links": result.links, "ambiguities": result.ambiguous,
                "unmatched": result.unmatched},  # fmt: skip
        findings=tuple(findings),
        note=note,
    )
