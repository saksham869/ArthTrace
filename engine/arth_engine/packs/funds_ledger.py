"""The funds ledger workflow: a broker's record of a client's money, checked line by line.

It reads one funds ledger per case, today Groww's "Statement of accounts of funds" PDF. Every entry
keeps its page and line. LEDGER-BALANCE checks that each closing balance follows from the one before
it (E3 where one does not), and LEDGER-TOTALS gives the opening and closing balances and what moved
between them: deposits, withdrawals, settlement bills and anything the adapter does not know yet. It
writes ledger.json and a working paper whose figures are formulas over every entry. Built in step 6
of the shared-engine plan, as a third workflow on the same kernel: the kernel's PDF reader learnt
headers printed over two lines and values that wrap onto the next line, and nothing else changed.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from arth_engine.export import formula_check
from arth_engine.model import CaseInput, RunResult
from arth_engine.outputs import write_json
from arth_engine.workflow import Computation, WorkflowPack

from .funds import balance, compute, workbook
from .funds.adapters.groww_ledger import GrowwFundsLedger
from .funds.model import KINDS, LedgerEntry


def compute_totals(entries: tuple[LedgerEntry, ...], case: CaseInput, references: dict[str, Any]) -> Computation:
    """Stage 6: the statement's balances, and what moved between them by kind."""
    ledger = compute.run(entries)
    totals = ledger.totals["ledger"]
    counts = ", ".join(f"{totals['by_kind'][kind]['count']} {kind}" for kind in KINDS)
    adds_up = "the balances add up" if totals["difference"] == 0 else f"the balances differ by {totals['difference']}"
    return Computation(
        result=ledger,
        groups={},
        totals=ledger.totals,
        rules=ledger.rules,
        note=f"{totals['entries']} entries ({counts}); {adds_up}",
    )


def export(result: RunResult, case: CaseInput, out: Path) -> formula_check.FormulaCheck:
    """ledger.json, then the working paper, then the paper's formula check."""
    ledger: compute.LedgerTotals = result.computed
    write_json(
        out / "ledger.json",
        {
            "note": "A funds ledger's balances and what moved between them, from its own entries. Exact values.",
            "rules": list(ledger.rules),
            "totals": ledger.totals,
            "entries": [
                {
                    "entry": entry.id,
                    "sequence": entry.sequence,
                    "kind": entry.kind,
                    "traded": entry.traded,
                    "credit": entry.credit.amount,
                    "debit": entry.debit.amount,
                    "balance": entry.balance.amount,
                    "expected_balance": ledger.expected_balance(index),
                }
                for index, entry in enumerate(ledger.entries)
            ],
        },
    )
    paper = out / "working_paper.xlsx"
    return formula_check.check(paper, workbook.write(result, case, paper))


FUNDS_LEDGER = WorkflowPack(
    id="funds_ledger",
    version="0.1.0",
    purpose="tax_working_paper",
    inputs=("broker.funds_ledger",),
    required=("broker.funds_ledger",),
    adapters=(GrowwFundsLedger(),),
    record_group="ledger_entries",
    checks=(balance,),
    compute=compute_totals,
    export=export,
    match_note=(
        "no matching step yet: settlement bills will meet contract notes, and deposits and withdrawals the bank statement"
    ),
    classify_note="each entry as a deposit, a withdrawal, a settlement bill or other, from the statement's own type for it",
    title="Funds ledger: a broker's record of a client's money, checked line by line",
    reads="a Groww funds ledger PDF (Statement of accounts of funds), one per case",
    rule_catalog=(compute.INFO,),
)
