"""AIS-TRADES-TOTALS: what the AIS says the client sold, against the delivery sales in the tradebooks, in counts and
rupees.

It changes nothing it is given. It counts the AIS's sales by status and adds up their values as the AIS gives them,
does the same for the tradebooks' delivery sales at the prices they sold for, and, for the sales found on both sides,
sets the AIS's values beside the trades': the difference is shown, never raised, since the AIS's value is often an
estimate at a day's price.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from arth_engine.errors import CaseFileError
from arth_engine.kernel.canonical import digest
from arth_engine.kernel.rules import RuleInfo

from . import ais_trades
from .ais_trades import AIS_STATUSES, FOUND, SALE_STATUSES, AisTradesMatch

ID = "AIS-TRADES-TOTALS"
VERSION = "0.1.0"
ZERO = Decimal("0.00")

PARAMS = {
    "ais": "the AIS's sales by status, at the values the AIS gives them",
    "trades": "the tradebooks' delivery sales by status, at the prices the shares sold for, before charges",
    "found": "for the sales found on both sides, the AIS's values, the trades' values and the difference",
    "fund_units": "the AIS's sales of a mutual fund's units, by an ISIN that starts INF, counted apart",
}

INFO = RuleInfo(
    id=ID,
    version=VERSION,
    basis="the AIS's sales and the tradebooks' delivery sales counted and added up by status; for the sales found on "
    "both sides, the AIS's values beside the trades'",
    params=PARAMS,
)


def rule() -> dict[str, Any]:
    # No CA has confirmed this rule yet, so every value it makes is labelled that way.
    return {"id": ID, "version": VERSION, "params_sha256": digest(PARAMS), "ca_confirmed": False}


@dataclass(frozen=True)
class AisTradesTotals:
    """What AIS-TRADES-TOTALS hands to the working paper: the matching and the totals."""

    matched: AisTradesMatch
    totals: dict[str, Any]
    rules: tuple[dict[str, Any], ...]


def _sum(values: Any) -> Decimal:
    return sum(values, ZERO)


def run(records: tuple[Any, ...], matched: AisTradesMatch) -> AisTradesTotals:
    if not matched.ais:
        raise CaseFileError("checking the AIS against the tradebooks needs the AIS's sales of securities, and this case has none")
    ais: dict[str, Any] = {"sales": {"count": len(matched.ais), "consideration": _sum(s.consideration.amount for s in matched.ais)}}
    for status in AIS_STATUSES:
        chosen = [sale for sale in matched.ais if matched.status(sale.id) == status]
        ais[status] = {"count": len(chosen), "consideration": _sum(sale.consideration.amount for sale in chosen)}
    funds = [sale for sale in matched.ais if sale.fund_units]
    ais["fund_units"] = {"count": len(funds), "consideration": _sum(sale.consideration.amount for sale in funds)}

    trades: dict[str, Any] = {"delivery_sales": {"count": len(matched.sales), "value": _sum(s.value for s in matched.sales)}}
    for status in SALE_STATUSES:
        chosen = [sale for sale in matched.sales if matched.status(sale.id) == status]
        trades[status] = {"count": len(chosen), "value": _sum(sale.value for sale in chosen)}

    found_ais = [sale for sale in matched.ais if matched.status(sale.id) == FOUND]
    found = {
        "pairs": len(matched.result.links),
        "ais": _sum(sale.consideration.amount for sale in found_ais),
        "trades": _sum(sale.value for sale in matched.sales if matched.status(sale.id) == FOUND),
    }
    found["difference"] = found["ais"] - found["trades"]
    days = sorted(sale.sold_on for sale in matched.ais)
    delivered = sorted(sale.sold_on for sale in matched.sales)
    totals = {
        "ais": {
            "days": ais_trades.DAYS,
            "ais": ais,
            "trades": trades,
            "found": found,
            "ais_period": {"first": days[0], "last": days[-1]},
            "trades_period": {"first": delivered[0], "last": delivered[-1]} if delivered else {"first": "", "last": ""},
            "ambiguities": len(matched.result.ambiguous),
        }
    }
    return AisTradesTotals(matched=matched, totals=totals, rules=(ais_trades.rule(), rule()))
