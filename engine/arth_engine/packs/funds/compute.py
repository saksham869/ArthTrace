"""LEDGER-TOTALS: a funds ledger's opening and closing balances, and what moved between them.

Each entry counts under its kind: deposits (money the client paid in), withdrawals (money paid out
to the client), settlement bills, and other entries the adapter does not know yet. For each kind the
rule adds up the credits and the debits. The opening balance is the balance before the oldest entry:
its printed balance less its credit plus its debit. The closing balance is the one printed after the
newest entry. The difference, the closing balance less the opening balance and every entry's credit
less its debit, is zero when the statement adds up; LEDGER-BALANCE shows where it does not.

A settlement bill is cash, not profit: what a day's sales brought in less what its purchases cost,
after charges. Profit needs the trades themselves, from the tradebook and the contract notes.

The workflow reads one statement per case, so the balances are that statement's.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from arth_engine.errors import CaseFileError
from arth_engine.kernel.canonical import digest
from arth_engine.kernel.rules import RuleInfo

from .model import KINDS, OTHER, LedgerEntry

ID = "LEDGER-TOTALS"
VERSION = "0.1.0"
ZERO = Decimal("0.00")

PARAMS = {
    "kinds": "deposit, withdrawal, settlement bill or other, from the statement's own type for each entry",
    "opening_balance": "the oldest entry's printed balance, less its credit, plus its debit",
    "closing_balance": "the balance printed after the newest entry",
    "difference": "the closing balance less the opening balance and every credit less every debit",
    "settlements": "cash, not profit: sales in less purchases out, after charges",
    "statements": "one per case",
}

INFO = RuleInfo(
    id=ID,
    version=VERSION,
    basis="a broker's funds ledger added up: each entry by its kind, the opening and closing balances, and the "
    "difference, which is zero when the statement adds up",
    params=PARAMS,
)


def rule() -> dict[str, Any]:
    # No CA has confirmed this rule yet, so every value it makes is labelled that way.
    return {"id": ID, "version": VERSION, "params_sha256": digest(PARAMS), "ca_confirmed": False}


@dataclass(frozen=True)
class LedgerTotals:
    """What LEDGER-TOTALS hands to the working paper: the entries oldest first, and the totals."""

    entries: tuple[LedgerEntry, ...]
    totals: dict[str, Any]
    rules: tuple[dict[str, Any], ...]

    def expected_balance(self, index: int) -> Decimal:
        """The balance the entries give after entry `index` (oldest first): the balance printed before
        it plus its credit less its debit. For the oldest entry, the opening balance does that."""
        entry = self.entries[index]
        before = self.totals["ledger"]["opening_balance"] if index == 0 else self.entries[index - 1].balance.amount
        return before + entry.credit.amount - entry.debit.amount


def run(entries: tuple[LedgerEntry, ...]) -> LedgerTotals:
    statements = {entry.source.document_sha256 for entry in entries}
    if len(statements) > 1:
        raise CaseFileError(
            f"the funds ledger workflow reads one statement per case, and this case has {len(statements)}; "
            "give each statement its own case"
        )
    if not entries:
        raise CaseFileError("the funds ledger has no entries to total")
    ordered = tuple(sorted(entries, key=lambda entry: entry.sequence))
    by_kind = {kind: {"count": 0, "credits": ZERO, "debits": ZERO, "net": ZERO} for kind in KINDS}
    for entry in ordered:
        figures = by_kind[entry.kind]
        figures["count"] += 1
        figures["credits"] += entry.credit.amount
        figures["debits"] += entry.debit.amount
    for figures in by_kind.values():
        figures["net"] = figures["credits"] - figures["debits"]
    first, last = ordered[0], ordered[-1]
    opening = first.balance.amount - first.credit.amount + first.debit.amount
    closing = last.balance.amount
    moved = sum((figures["net"] for figures in by_kind.values()), ZERO)
    totals = {
        "ledger": {
            "currency": first.balance.currency,
            "period": {"from": first.period[0], "to": first.period[1]},
            "dates": {"first": min(entry.traded for entry in ordered), "last": max(entry.traded for entry in ordered)},
            "entries": len(ordered),
            "opening_balance": opening,
            "by_kind": by_kind,
            "other_codes": sorted({entry.code for entry in ordered if entry.kind == OTHER}),
            "closing_balance": closing,
            "difference": closing - opening - moved,
        }
    }
    return LedgerTotals(entries=ordered, totals=totals, rules=(rule(),))
