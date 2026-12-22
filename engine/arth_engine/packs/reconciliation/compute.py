"""LEDGER-BANK-TOTALS: what MATCH-LEDGER-BANK found, in counts and amounts.

For deposits and for withdrawals: how many the ledger shows and for how much, and of those, how many
matched a bank line, how many have none (E15) and how many could pair more than one way (E16). For
the bank statement: how many lines it has, and how many matched, are ambiguous or match nothing. A
bank line that matches nothing is usually not about the broker at all (salary, rent, shopping).

The case gives one funds ledger and one or more bank statements, all in one currency.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from arth_engine.errors import CaseFileError
from arth_engine.kernel.canonical import digest
from arth_engine.kernel.rules import RuleInfo

from ..funds.model import DEPOSIT, WITHDRAWAL, LedgerEntry
from . import ledger_bank
from .ledger_bank import LedgerBankMatch, amount

ID = "LEDGER-BANK-TOTALS"
VERSION = "0.1.0"
ZERO = Decimal("0.00")
LEDGER_STATUSES = ("matched", "missing from the bank", "ambiguous")
BANK_STATUSES = ("matched", "ambiguous", "not matched")

PARAMS = {
    "ledger": "deposits and withdrawals, each by its status: matched, missing from the bank, ambiguous",
    "bank": "every line, by its status: matched, ambiguous, not matched",
    "statements": "one funds ledger and one or more bank statements per case, in one currency",
}

INFO = RuleInfo(
    id=ID,
    version=VERSION,
    basis="the ledger's deposits and withdrawals and the bank's lines, each totalled by how it matched",
    params=PARAMS,
)


def rule() -> dict[str, Any]:
    # No CA has confirmed this rule yet, so every value it makes is labelled that way.
    return {"id": ID, "version": VERSION, "params_sha256": digest(PARAMS), "ca_confirmed": False}


@dataclass(frozen=True)
class LedgerBankTotals:
    """What LEDGER-BANK-TOTALS hands to the working paper: the matching, and the totals."""

    matched: LedgerBankMatch
    totals: dict[str, Any]
    rules: tuple[dict[str, Any], ...]


def _tally(records: list[Any]) -> dict[str, Any]:
    return {"count": len(records), "amount": sum((amount(record) for record in records), ZERO)}


def run(records: tuple[Any, ...], matched: LedgerBankMatch) -> LedgerBankTotals:
    ledgers = {entry.source.document_sha256 for entry in records if isinstance(entry, LedgerEntry)}
    banks = {line.source.document_sha256 for line in matched.bank}
    if len(ledgers) != 1:
        raise CaseFileError(
            f"reconciling against the bank needs one funds ledger per case, and this case has {len(ledgers)}"
        )
    if not banks:
        raise CaseFileError("reconciling against the bank needs a bank statement, and this case has none")
    currencies = sorted({line.balance.currency for line in matched.bank} | {e.balance.currency for e in matched.movements})
    if len(currencies) > 1:
        raise CaseFileError(
            f"the ledger and the bank statements are in {', '.join(currencies)}; reconcile one currency per case"
        )

    def ledger_side(kind: str) -> dict[str, Any]:
        entries = [entry for entry in matched.movements if entry.kind == kind]
        tally = _tally(entries)
        for status in LEDGER_STATUSES:
            tally[status] = _tally([entry for entry in entries if matched.status(entry.id) == status])
        return tally

    bank: dict[str, Any] = {
        "lines": len(matched.bank),
        "credits": sum((line.credit.amount for line in matched.bank), ZERO),
        "debits": sum((line.debit.amount for line in matched.bank), ZERO),
    }
    for status in BANK_STATUSES:
        lines = [line for line in matched.bank if matched.status(line.id) == status]
        bank[status] = {
            "count": len(lines),
            "credits": sum((line.credit.amount for line in lines), ZERO),
            "debits": sum((line.debit.amount for line in lines), ZERO),
        }
    totals = {
        "recon": {
            "currency": currencies[0] if currencies else "",
            "days": ledger_bank.DAYS,
            "deposits": ledger_side(DEPOSIT),
            "withdrawals": ledger_side(WITHDRAWAL),
            "bank": bank,
            "bank_period": {"first": matched.bank[0].posted, "last": matched.bank[-1].posted},
            "links": len(matched.result.links),
            "ambiguities": len(matched.result.ambiguous),
        }
    }
    return LedgerBankTotals(matched=matched, totals=totals, rules=(ledger_bank.rule(), rule()))
