"""Funds ledger against the bank statement: every deposit and withdrawal matched to the bank account.

The fourth workflow, and the first to pair two sources. It reads a funds ledger (today Groww's PDF)
and the bank statements of the accounts its money moves through: ArthTrace's template, as a CSV file or an
Excel workbook, or a bank's own download or PDF statement in a layout a CA has mapped
(banking/adapters/bank_map.py). Both statements' running balances are checked line by line
(LEDGER-BALANCE, BANK-BALANCE: E3 where one breaks). MATCH-LEDGER-BANK then pairs each deposit with a
bank debit and each withdrawal with a bank credit, of the same amount, within three days, using the
kernel's matcher: E15 for a deposit or withdrawal with no bank line, E16 where more than one pairing
fits. LEDGER-BANK-TOTALS counts what
matched, what is missing and what is ambiguous. It writes recon.json and a working paper whose
figures are formulas over both statements' lines. Built in step 6 of the shared-engine plan; the
kernel gained its matching stage (stage 5) and the running-balance walk both statements share.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from arth_engine.export import formula_check
from arth_engine.model import CaseInput, RunResult
from arth_engine.outputs import write_json
from arth_engine.workflow import Computation, MapKind, WorkflowPack

from .banking import balance as bank_balance
from .banking.adapters import bank_map
from .banking.adapters.bank_statement import BankStatementTemplate
from .funds import balance as ledger_balance
from .funds.adapters.groww_ledger import GrowwFundsLedger
from .reconciliation import compute, ledger_bank, workbook
from .reconciliation.ledger_bank import LedgerBankMatch, amount


def compute_totals(
    records: tuple[Any, ...], case: CaseInput, references: dict[str, Any], matched: LedgerBankMatch
) -> Computation:
    """Stage 6: what matched, what is missing and what is ambiguous, in counts and amounts."""
    recon = compute.run(records, matched)
    totals = recon.totals["recon"]
    deposits, withdrawals, bank = totals["deposits"], totals["withdrawals"], totals["bank"]
    note = (
        f"deposits {deposits['matched']['count']} of {deposits['count']} matched, "
        f"withdrawals {withdrawals['matched']['count']} of {withdrawals['count']} matched; "
        f"{bank['matched']['count']} of {bank['lines']} bank lines paired with the ledger"
    )
    return Computation(result=recon, groups={}, totals=recon.totals, rules=recon.rules, note=note)


def export(result: RunResult, case: CaseInput, out: Path) -> formula_check.FormulaCheck:
    """recon.json, then the working paper, then the paper's formula check."""
    recon: compute.LedgerBankTotals = result.computed
    matched = recon.matched

    def link_id(record_id: str) -> str | None:
        link = matched.link_of(record_id)
        return link.id if link else None

    write_json(
        out / "recon.json",
        {
            "note": "A funds ledger's deposits and withdrawals against the bank statement. Exact values.",
            "rules": list(recon.rules),
            "totals": recon.totals,
            "ledger": [
                {"entry": entry.id, "sequence": entry.sequence, "kind": entry.kind, "traded": entry.traded,
                 "amount": amount(entry), "status": matched.status(entry.id), "link": link_id(entry.id)}
                for entry in matched.movements
            ],
            "bank": [
                {"line": line.id, "sequence": line.sequence, "posted": line.posted, "narration": line.narration,
                 "debit": line.debit.amount, "credit": line.credit.amount, "status": matched.status(line.id),
                 "link": link_id(line.id)}
                for line in matched.bank
            ],
            "links": [link.to_canonical() for link in matched.result.links],
            "ambiguities": [item.to_canonical() for item in matched.result.ambiguous],
        },  # fmt: skip
    )
    paper = out / "working_paper.xlsx"
    return formula_check.check(paper, workbook.write(result, case, paper))


LEDGER_BANK = WorkflowPack(
    id="ledger_bank",
    version="0.1.0",
    purpose="tax_working_paper",
    inputs=("broker.funds_ledger", "bank.statement"),
    required=("broker.funds_ledger", "bank.statement"),
    adapters=(GrowwFundsLedger(), BankStatementTemplate()),
    record_group="statement_lines",
    checks=(ledger_balance, bank_balance),
    match=ledger_bank.run,
    compute=compute_totals,
    export=export,
    classify_note="no classification step: the ledger's own types say which entries are deposits and withdrawals",
    title="Funds ledger against the bank: every deposit and withdrawal matched to the bank statement",
    reads=(
        "a Groww funds ledger PDF, and the bank statement in ArthTrace's template "
        "(date, value_date, narration, reference, currency, debit, credit, balance) as a CSV file or an Excel workbook, "
        "or a bank's own download or PDF statement in a layout the firm has mapped"
    ),    rule_catalog=(ledger_bank.INFO, compute.INFO),
    maps=(MapKind(bank_map.KIND, bank_map.FIELDS, bank_map.check, bank_map.MappedBankStatement, bank_map.summary),),
)
