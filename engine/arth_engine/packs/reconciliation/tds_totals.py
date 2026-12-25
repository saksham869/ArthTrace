"""TDS-BANK-TOTALS: the tax deducted Form 26AS shows, by status of booking, by kind of income and by deductor, and the
interest and dividends found in the bank, in counts and rupees.

It changes nothing it is given. It adds up each line's amount paid or credited, tax deducted and TDS deposited: by
status of booking, since the return's credit is what Form 26AS reflects; by kind, interest, dividends and the other
sections; and by deductor, as the return's schedule of tax deducted on income other than salary lists them, by TAN.
Then it counts the interest and dividend lines by what the bank showed, and the bank's credits by whether a line
paired with them.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from arth_engine.errors import CaseFileError
from arth_engine.kernel.canonical import digest
from arth_engine.kernel.rules import RuleInfo

from ..tds.model import DIVIDEND, INTEREST, TdsLine
from . import tds_bank
from .tds_bank import BANK_STATUSES, LINE_STATUSES, TdsBankMatch

ID = "TDS-BANK-TOTALS"
VERSION = "0.1.0"
ZERO = Decimal("0.00")
STATUS_GROUPS = ("final", "not final", "not given")  # F; U, P or O; no status, as the AIS's lines come
KINDS = (INTEREST, DIVIDEND, "other")

PARAMS = {
    "lines": "every line's amount paid or credited, tax deducted and TDS deposited, where the file gives it",
    "status": "the same by status of booking: final (F), not final (U, P or O), and not given",
    "kinds": "the same by kind: interest, dividends, and the other sections, which are not compared with the bank",
    "deductors": "the same by deductor, by TAN, with the TDS deposited on lines marked final",
    "bank": "the interest and dividend lines by what the bank showed, at their net, and the bank's credits by status",
}

INFO = RuleInfo(
    id=ID,
    version=VERSION,
    basis="the tax deducted Form 26AS shows, added up by status of booking, by kind of income and by deductor; the "
    "interest and dividends found in the bank, counted and added up at their net",
    params=PARAMS,
)


def rule() -> dict[str, Any]:
    # No CA has confirmed this rule yet, so every value it makes is labelled that way.
    return {"id": ID, "version": VERSION, "params_sha256": digest(PARAMS), "ca_confirmed": False}


@dataclass(frozen=True)
class TdsBankTotals:
    """What TDS-BANK-TOTALS hands to the working paper: the matching and the totals."""

    matched: TdsBankMatch
    totals: dict[str, Any]
    rules: tuple[dict[str, Any], ...]


def status_group(line: TdsLine) -> str:
    """final for F; not final for U, P or O; not given where the file gives no status of booking."""
    if not line.status:
        return "not given"
    return "final" if line.final else "not final"


def kind_of(line: TdsLine) -> str:
    return line.kind or "other"


def _sum(values: Any) -> Decimal:
    return sum(values, ZERO)


def _amounts(chosen: list[TdsLine]) -> dict[str, Any]:
    given = [line for line in chosen if line.tds_deposited is not None]
    return {
        "count": len(chosen),
        "amount_paid": _sum(line.amount_paid.amount for line in chosen),
        "tax_deducted": _sum(line.tax_deducted.amount for line in chosen),
        "tds_deposited": _sum(line.tds_deposited.amount for line in given if line.tds_deposited is not None),
    }


def run(records: tuple[Any, ...], matched: TdsBankMatch) -> TdsBankTotals:
    lines = list(matched.lines)
    if not lines:
        raise CaseFileError("checking tax deducted against the bank needs Form 26AS's lines of tax deducted, and this "
                            "case has none")  # fmt: skip
    status = {group: _amounts([line for line in lines if status_group(line) == group]) for group in STATUS_GROUPS}
    kinds = {kind: _amounts([line for line in lines if kind_of(line) == kind]) for kind in KINDS}
    short = [line for line in lines if line.tds_deposited is not None and line.tds_deposited.amount < line.tax_deducted.amount]

    deductors = []
    for tan in sorted({line.tan for line in lines}):
        own = [line for line in lines if line.tan == tan]
        deductors.append({
            "tan": tan,
            "deductor": own[0].deductor,
            **_amounts(own),
            "final_deposited": _sum(line.tds_deposited.amount for line in own
                                    if line.final and line.tds_deposited is not None),  # fmt: skip
        })

    bank: dict[str, Any] = {}
    for state in LINE_STATUSES:
        chosen = [line for line in lines if matched.status(line.id) == state]
        bank[state] = {"count": len(chosen), "net": _sum(line.net for line in chosen),
                       "amount_paid": _sum(line.amount_paid.amount for line in chosen)}  # fmt: skip
    credits = [line for line in matched.bank if line.credit.amount > 0]
    credited: dict[str, Any] = {"count": len(credits), "amount": _sum(line.credit.amount for line in credits)}
    for state in BANK_STATUSES:
        chosen = [line for line in credits if matched.status(line.id) == state]
        credited[state] = {"count": len(chosen), "amount": _sum(line.credit.amount for line in chosen)}

    days = sorted(line.paid_on for line in lines)
    totals = {
        "tds": {
            "days": tds_bank.DAYS,
            "lines": _amounts(lines),
            "status": status,
            "kinds": kinds,
            "short": {"count": len(short),
                      "difference": _sum(line.tax_deducted.amount - line.tds_deposited.amount for line in short
                                         if line.tds_deposited is not None)},  # fmt: skip
            "deductors": deductors,
            "bank": bank,
            "credits": credited,
            "period": {"first": days[0], "last": days[-1]},
            "ambiguities": len(matched.result.ambiguous),
        }
    }
    return TdsBankTotals(matched=matched, totals=totals, rules=(tds_bank.rule(), rule()))
