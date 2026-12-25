"""Approved payments against the bank's payment report: every payment the bank made checked against its approval.

The sixth workflow, and the first of Payment Assurance: a company's payment intent and approvals verified
against what its bank executed. It reads the company's approved payments in ArthTrace's template
(assurance/adapters/approved_payments.py) and the bank's payment report in ArthTrace's template
(assurance/adapters/payment_report.py), each as a CSV file or an Excel workbook. It only reads: it checks
what happened from the files and produces evidence, and holds, stops or changes no payment. It is not a
control at the bank.

Stage 4 checks that each approved payment was approved by someone other than the person who prepared it
(PAYMENT-APPROVER, E24). MATCH-PAYMENT-EXECUTION then pairs each line of the bank's report with its approved
payment, by its payment id first and, for a paid line without one, by account and amount on a day its
approval covers, with the kernel's matcher, and checks each paid line against its approval: E26 for a
changed beneficiary account or bank code, E27 for a different amount, E32 for another account paid from, E31
for a payment made before it was approved and E30 for one made outside its window. E28 is a payment paid
more than once, E29 one not paid once its window closed, E25 a paid line no approval covers, and E16 a
pairing that could go more than one way. PAYMENT-EXECUTION-TOTALS shows how the approved total became what
the bank paid. It writes payments.json and a working paper whose figures are formulas over the approvals and
the bank's lines.

A firm's CA can map a layout neither template reads, once, such as the payment run its ERP exports or its
bank's payment status report (kernel/maps.py): a map of kind company.approved_payments
(assurance/adapters/approved_map.py) or bank.payment_report (assurance/adapters/report_map.py) reads the
file into the same records, with the same checks.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from arth_engine.export import formula_check
from arth_engine.model import CaseInput, RunResult
from arth_engine.outputs import write_json
from arth_engine.workflow import Computation, MapKind, WorkflowPack

from .assurance import approvals
from .assurance.adapters import approved_map, report_map
from .assurance.adapters.approved_payments import ApprovedPaymentsTemplate
from .assurance.adapters.payment_report import PaymentReportTemplate
from .reconciliation import payment_execution, payment_totals, payment_workbook
from .reconciliation.payment_execution import BY_ACCOUNT, BY_ID, PaymentExecutionMatch


def compute_totals(
    records: tuple[Any, ...], case: CaseInput, references: dict[str, Any], matched: PaymentExecutionMatch
) -> Computation:
    """Stage 6: how the approved total became what the bank paid, and the approvals and lines by status."""
    recon = payment_totals.run(records, matched)
    totals = recon.totals["payments"]
    approved, lines = totals["approved"], totals["lines"]
    note = (
        f"{approved[BY_ID] + approved[BY_ACCOUNT]} of {approved['count']} approved payments paid ({approved[BY_ID]} by "
        f"payment id, {approved[BY_ACCOUNT]} by account and amount); {approved['paid with differences']['count']} with a "
        f"difference; {approved['not paid']['count']} not paid; {lines['not approved']['count']} paid lines with no approval"
    )
    return Computation(result=recon, groups={}, totals=recon.totals, rules=recon.rules, note=note)


def export(result: RunResult, case: CaseInput, out: Path) -> formula_check.FormulaCheck:
    """payments.json, then the working paper, then the paper's formula check."""
    recon: payment_totals.PaymentExecutionTotals = result.computed
    matched = recon.matched

    def link_id(record_id: str) -> str | None:
        link = matched.link_of(record_id)
        return link.id if link else None

    write_json(
        out / "payments.json",
        {
            "note": "A company's approved payments against its bank's payment report. Exact values.",
            "rules": list(recon.rules),
            "totals": recon.totals,
            "payments": [
                {"payment": p.id, "payment_id": p.payment_id, "batch_id": p.batch_id, "beneficiary": p.beneficiary,
                 "account": p.account, "bank_code": p.bank_code, "source_account": p.source_account,
                 "amount": p.amount.amount, "pay_from": p.pay_from, "pay_until": p.pay_until,
                 "prepared_by": p.prepared_by, "approved_by": p.approved_by, "approved_on": p.approved_on,
                 "status": matched.status(p.id), "paired_by": matched.paired_by(p.id),
                 "line_ids": [line.id for line in matched.lines_of(p)], "paid_lines": len(matched.paid_lines(p)),
                 "paid": matched.paid(p), "difference": matched.difference(p), "paid_again": matched.paid_again(p),
                 "link": link_id(p.id)}
                for p in matched.payments
            ],
            "lines": [
                {"line": line.id, "sequence": line.sequence, "payment_id": line.payment_id,
                 "bank_reference": line.bank_reference, "debit_account": line.debit_account,
                 "beneficiary": line.beneficiary, "account": line.account, "bank_code": line.bank_code,
                 "amount": line.amount.amount, "executed_on": line.executed_on, "bank_status": line.status,
                 "reason": line.reason, "status": matched.status(line.id), "payment": matched.paired.get(line.id),
                 "paired_by": matched.paired_by(line.id), "link": link_id(line.id)}
                for line in matched.lines
            ],
            "links": [link.to_canonical() for link in matched.links],
            "ambiguities": [item.to_canonical() for item in matched.result.ambiguous],
        },  # fmt: skip
    )
    paper = out / "working_paper.xlsx"
    return formula_check.check(paper, payment_workbook.write(result, case, paper))


PAYMENT_EXECUTION = WorkflowPack(
    id="payment_execution",
    version="0.1.0",
    purpose="payment_assurance",
    inputs=("company.approved_payments", "bank.payment_report"),
    required=("company.approved_payments", "bank.payment_report"),
    adapters=(ApprovedPaymentsTemplate(), PaymentReportTemplate()),
    record_group="payment_records",
    checks=(approvals,),
    match=payment_execution.run,
    compute=compute_totals,
    export=export,
    classify_note="no classification step: each line's status says whether the bank paid, rejected or returned it",
    title="Approved payments against the bank: every payment the bank made checked against its approval",
    reads=(
        "a company's approved payments in ArthTrace's template (payment_id, batch_id, beneficiary, beneficiary_account, "
        "beneficiary_bank_code, source_account, currency, amount, pay_from, pay_until, prepared_by, approved_by, "
        "approved_on) and the bank's payment report in ArthTrace's template (payment_id, bank_reference, debit_account, "
        "beneficiary, beneficiary_account, beneficiary_bank_code, currency, amount, executed_on, status, reason), each "
        "as a CSV file or an Excel workbook; or either in a layout the firm's CA has mapped"
    ),
    rule_catalog=(payment_execution.INFO, payment_totals.INFO),
    maps=(
        MapKind(approved_map.KIND, approved_map.FIELDS, approved_map.check, approved_map.MappedApprovedPayments,
                approved_map.summary),
        MapKind(report_map.KIND, report_map.FIELDS, report_map.check, report_map.MappedPaymentReport, report_map.summary),
    ),  # fmt: skip
)

__all__ = ["PAYMENT_EXECUTION"]
