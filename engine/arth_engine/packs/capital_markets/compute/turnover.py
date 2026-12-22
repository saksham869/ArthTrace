"""TURNOVER-ICAI: turnover on both bases, and the totals per bucket (Engine Spec, calculation 3).

Turnover for F&O and for same-day equity is the absolute sum of profits and losses. Since the ICAI
Guidance Note's 2022 revision, option premium is not added. Brokers' sheets can differ on what one
"trade" is, so the engine computes two bases and shows both; the CA firm picks one:

    trade basis     the absolute realised P&L of each closing trade, added up
    contract basis  the absolute net realised P&L of each contract, added up (F&O: each trading
                    symbol over the year; same-day equity: each stock on each day)

Delivery equity is capital gains, not business turnover: it gets sale value, cost and gain by term.
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any

from arth_engine.kernel.canonical import digest
from arth_engine.kernel.rules import RuleInfo

from ..model import Match
from .fifo import DELIVERY, FO, INTRADAY

ID = "TURNOVER-ICAI"
VERSION = "0.1.0"
PARAMS = {
    "trade_basis": "sum over closing trades of the absolute realised P&L of each",
    "contract_basis": "sum over contracts of the absolute net realised P&L; same-day equity per stock per day",
    "option_premium": "not added (ICAI Guidance Note on Tax Audit, 2022 revision)",
    "segments": [FO, INTRADAY],
}

INFO = RuleInfo(
    id=ID,
    version=VERSION,
    basis="turnover for F&O and same-day equity, as the ICAI Guidance Note on Tax Audit (2022 revision) describes it",
    params=PARAMS,
    jurisdiction="IN",
)

ZERO = Decimal("0")


def rule() -> dict:
    # No CA has confirmed this rule yet, so every value it makes is labelled that way (demo check 6).
    return {"id": ID, "version": VERSION, "params_sha256": digest(PARAMS), "ca_confirmed": False}


def _contract(match: Match) -> str:
    return match.group if match.bucket == FO else f"{match.group}|{match.buy.date}"


def _business(matches: list[Match]) -> dict[str, Any]:
    by_trade: dict[str, Decimal] = defaultdict(lambda: ZERO)
    by_contract: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for match in matches:
        by_trade[match.closing_trade] += match.pnl
        by_contract[_contract(match)] += match.pnl
    return {
        "realised_pnl": sum((match.pnl for match in matches), ZERO),
        "turnover_trade_basis": sum((abs(value) for value in by_trade.values()), ZERO),
        "turnover_contract_basis": sum((abs(value) for value in by_contract.values()), ZERO),
        "closing_trades": len(by_trade),
        "matches": len(matches),
    }


def _capital_gains(matches: list[Match]) -> dict[str, Any]:
    return {
        "short_term_gain": sum((match.pnl for match in matches if match.term == "short"), ZERO),
        "long_term_gain": sum((match.pnl for match in matches if match.term == "long"), ZERO),
        "sale_value": sum((match.sell.price * match.quantity for match in matches), ZERO),
        "cost": sum((match.buy.price * match.quantity for match in matches), ZERO),
        "matches": len(matches),
    }


def totals(matches: list[Match]) -> dict[str, Any]:
    return {
        FO: _business([match for match in matches if match.bucket == FO]),
        INTRADAY: _business([match for match in matches if match.bucket == INTRADAY]),
        DELIVERY: _capital_gains([match for match in matches if match.bucket == DELIVERY]),
    }
