"""Gateway settlements against the bank statement: every settlement matched to the bank line it was paid in.

The fifth workflow, and the first of Banking and Settlement: settlement verification and payment-to-bank matching. It reads a payment gateway's settlement report in
ArthTrace's template (payments/adapters/settlement_report.py), as a CSV file or an Excel workbook, or the
gateway's own report in a layout a CA has mapped (payments/adapters/settlement_map.py), and the bank
statements of the account the gateway pays into: ArthTrace's template, or a bank's own download or PDF
statement in a layout a CA has mapped (banking/adapters/bank_map.py). It only reads: it moves no money and
changes nothing at the gateway or the bank.

Stage 4 checks each line's credit or debit against its amount, fee and tax (SETTLEMENT-LINES, E20), each
settlement's lines for one UTR and date (SETTLEMENT-SAME, E21), payments not settled more than seven days
before the report ends (SETTLEMENT-PENDING, E23) and the bank statement's running balance (BANK-BALANCE,
E3). MATCH-SETTLEMENT-BANK then pairs each settlement with its bank line, by its UTR first and then by its
exact net within three days, with the kernel's matcher: E22 for a settlement the bank credited short or
over, E15 for one with no bank line, E16 where more than one pairing fits. SETTLEMENT-BANK-TOTALS shows how
the money flowed and what matched. It writes settlements.json and a working paper whose figures are
formulas over the report's lines and the bank's.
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
from .payments import lines, pending, settlements
from .payments.adapters import settlement_map
from .payments.adapters.settlement_report import SettlementReportTemplate
from .reconciliation import settlement_bank, settlement_totals, settlement_workbook
from .reconciliation.settlement_bank import SettlementBankMatch, amount


def compute_totals(
    records: tuple[Any, ...], case: CaseInput, references: dict[str, Any], matched: SettlementBankMatch
) -> Computation:
    """Stage 6: how the money flowed, and what matched, is missing or is ambiguous, in counts and amounts."""
    recon = settlement_totals.run(records, matched)
    totals = recon.totals["settlements"]
    found = totals["settlements"]
    note = (
        f"{found['by UTR'] + found['by amount and date']} of {found['count']} settlements paired with their bank line "
        f"({found['by UTR']} by UTR, {found['by amount and date']} by amount and date); "
        f"{found['credited short']['count'] + found['credited over']['count']} credited short or over; "
        f"{totals['not_settled']['count']} lines not settled yet"
    )
    return Computation(result=recon, groups={}, totals=recon.totals, rules=recon.rules, note=note)


def export(result: RunResult, case: CaseInput, out: Path) -> formula_check.FormulaCheck:
    """settlements.json, then the working paper, then the paper's formula check."""
    recon: settlement_totals.SettlementBankTotals = result.computed
    matched = recon.matched

    def link_id(record_id: str) -> str | None:
        link = matched.link_of(record_id)
        return link.id if link else None

    write_json(
        out / "settlements.json",
        {
            "note": "A payment gateway's settlements against the bank statement. Exact values.",
            "rules": list(recon.rules),
            "totals": recon.totals,
            "settlements": [
                {"settlement": s.id, "settlement_id": s.settlement_id, "utr": s.utr, "settled_on": s.settled_on,
                 "net": s.net, "lines": len(s.lines), "line_ids": list(s.lines), "status": matched.status(s.id),
                 "paired_by": matched.paired_by(s.id), "difference": matched.difference(s), "link": link_id(s.id)}
                for s in matched.settlements
            ],
            "bank": [
                {"line": line.id, "sequence": line.sequence, "posted": line.posted, "narration": line.narration,
                 "reference": line.reference, "debit": line.debit.amount, "credit": line.credit.amount,
                 "status": matched.status(line.id), "paired_by": matched.paired_by(line.id), "link": link_id(line.id)}
                for line in matched.bank
            ],
            "links": [link.to_canonical() for link in matched.result.links],
            "ambiguities": [item.to_canonical() for item in matched.result.ambiguous],
        },  # fmt: skip
    )
    paper = out / "working_paper.xlsx"
    return formula_check.check(paper, settlement_workbook.write(result, case, paper))


SETTLEMENT_BANK = WorkflowPack(
    id="settlement_bank",
    version="0.1.0",
    purpose="payment_reconciliation",
    inputs=("gateway.settlement_report", "bank.statement"),
    required=("gateway.settlement_report", "bank.statement"),
    adapters=(SettlementReportTemplate(), BankStatementTemplate()),
    record_group="statement_lines",
    checks=(lines, settlements, pending, bank_balance),
    match=settlement_bank.run,
    compute=compute_totals,
    export=export,
    classify_note="no classification step: each line's type says whether it is a payment, refund, chargeback or adjustment",
    title="Gateway settlements against the bank: every settlement matched to the bank line it was paid in",
    reads=(
        "a payment gateway's settlement report in ArthTrace's template (type, entity_id, order_id, created_on, currency, "
        "amount, fee, tax, debit, credit, settlement_id, settlement_utr, settled_on) as a CSV file or an Excel workbook, "
        "or the gateway's own report in a layout the firm has mapped, and the bank statement in ArthTrace's template (date, "
        "value_date, narration, reference, currency, debit, credit, balance), or a bank's own download or PDF statement "
        "in a layout the firm has mapped"
    ),
    rule_catalog=(settlement_bank.INFO, settlement_totals.INFO),
    maps=(
        MapKind(settlement_map.KIND, settlement_map.FIELDS, settlement_map.check, settlement_map.MappedSettlementReport,
                settlement_map.summary),
        MapKind(bank_map.KIND, bank_map.FIELDS, bank_map.check, bank_map.MappedBankStatement, bank_map.summary),
    ),
)

__all__ = ["SETTLEMENT_BANK", "amount"]
