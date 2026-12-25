"""Tax deducted at source against the bank: every line of Form 26AS, and each payment of interest or a dividend found
in the client's bank statement.

The eighth workflow, and the sixth of Capital markets and financial evidence. It reads Form 26AS's lines of tax
deducted (Form No. 168 from Tax Year 2026-27, and the AIS's part on TDS gives the same lines): Form 26AS as TRACES
gives a taxpayer, its Text download or its HTML view saved from the browser, Part I read as downloaded
(tds/adapters/download.py); ArthTrace's template (tds/adapters/lines.py) as a CSV file or an Excel workbook; or a
download whose rows each name the deductor in a layout a CA of the firm has mapped once (tds/adapters/lines_map.py). And it reads the client's bank statements: ArthTrace's template, or a bank's own download or PDF statement
in a layout a CA has mapped (banking/adapters/bank_map.py).

Stage 4 checks each line's status of booking (TDS-CREDIT, E35): the return's credit is restricted to what Form 26AS
reflects, so a line not marked final is raised, unmatched or overbooked at high severity and provisional at medium.
It checks the bank statement's running balance too (BANK-BALANCE, E3). MATCH-TDS-BANK then pairs each line of interest
or a dividend with the one bank credit of its net, the amount paid less the tax deducted, within three days: E36 for a
line with no bank credit, E16 where more than one pairing fits. Lines of other sections, such as salary, are listed
and not compared. TDS-BANK-TOTALS adds up the tax by status of booking, by kind of income and by deductor. It writes
tds.json and a working paper whose figures are formulas over the lines and the bank's.
"""
from __future__ import annotations

from pathlib import Path

from arth_engine.export import formula_check
from arth_engine.model import CaseInput, RunResult
from arth_engine.outputs import write_json
from arth_engine.workflow import Computation, MapKind, WorkflowPack

from .banking import balance as bank_balance
from .banking.adapters import bank_map
from .banking.adapters.bank_statement import BankStatementTemplate
from .reconciliation import tds_bank, tds_totals, tds_workbook
from .reconciliation.tds_bank import TdsBankMatch
from .tds import credit
from .tds.adapters import lines_map
from .tds.adapters.download import Form26asDownload
from .tds.adapters.lines import TdsLinesTemplate


def compute_totals(records: tuple, case: CaseInput, references: dict, matched: TdsBankMatch) -> Computation:
    """Stage 6: the tax by status, kind and deductor, and the interest and dividends found in the bank."""
    recon = tds_totals.run(records, matched)
    totals = recon.totals["tds"]
    compared = sum(totals["bank"][state]["count"] for state in ("found", "no bank credit", "ambiguous"))
    note = (
        f"{totals['lines']['count']} lines of tax deducted by {len(totals['deductors'])} deductors, "
        f"{totals['lines']['tax_deducted']} deducted; {totals['status']['not final']['count']} not marked final; "
        f"{totals['bank']['found']['count']} of {compared} interest and dividend lines found in the bank"
    )
    return Computation(result=recon, groups={}, totals=recon.totals, rules=recon.rules, note=note)


def export(result: RunResult, case: CaseInput, out: Path) -> formula_check.FormulaCheck:
    """tds.json, then the working paper, then the paper's formula check."""
    recon: tds_totals.TdsBankTotals = result.computed
    matched = recon.matched

    def partner(record_id: str) -> str | None:
        found = matched.partner_of(record_id)
        return found.id if found is not None else None

    write_json(
        out / "tds.json",
        {
            "note": "Form 26AS's lines of tax deducted, and each payment of interest or a dividend against the bank. "
                    "Exact values, as Form 26AS gives them.",
            "rules": list(recon.rules),
            "totals": recon.totals,
            "lines": [
                {"line": line.id, "sequence": line.sequence, "deductor": line.deductor, "tan": line.tan,
                 "section": line.section, "kind": line.kind, "paid_on": line.paid_on, "status": line.status,
                 "booked_on": line.booked_on, "amount_paid": line.amount_paid.amount,
                 "tax_deducted": line.tax_deducted.amount,
                 "tds_deposited": line.tds_deposited.amount if line.tds_deposited is not None else None,
                 "net": line.net, "credit": tds_totals.status_group(line), "bank": matched.status(line.id),
                 "found_as": partner(line.id)}
                for line in matched.lines
            ],
            "bank": [
                {"line": line.id, "sequence": line.sequence, "posted": line.posted, "narration": line.narration,
                 "reference": line.reference, "debit": line.debit.amount, "credit": line.credit.amount,
                 "status": matched.status(line.id), "found_as": partner(line.id)}
                for line in matched.bank
            ],
            "links": [link.to_canonical() for link in matched.result.links],
            "ambiguities": [item.to_canonical() for item in matched.result.ambiguous],
        },  # fmt: skip
    )
    paper = out / "working_paper.xlsx"
    return formula_check.check(paper, tds_workbook.write(result, case, paper))


TDS_BANK = WorkflowPack(
    id="tds_bank",
    version="0.1.0",
    purpose="tax_working_paper",
    inputs=(lines_map.KIND, "bank.statement"),
    required=(lines_map.KIND, "bank.statement"),
    adapters=(TdsLinesTemplate(), Form26asDownload(), BankStatementTemplate()),
    record_group="statement_lines",
    checks=(credit, bank_balance),
    match=tds_bank.run,
    compute=compute_totals,
    export=export,
    classify_note="no classification step: each line's section says whether it is interest, a dividend or another payment",
    title="Tax deducted at source against the bank: every line of Form 26AS, and each payment of interest or a dividend "
    "found in the bank",
    reads=(
        "Form 26AS as TRACES gives it, its Text download or its HTML view saved from the browser, or its lines of tax "
        "deducted in ArthTrace's template (deductor, tan, section, transaction_date, booking_status, booking_date, "
        "amount_paid, tax_deducted, tds_deposited, remarks) as a CSV file or an Excel workbook, or a download in a "
        "layout the firm has mapped, and the bank statement in ArthTrace's template (date, "
        "value_date, narration, reference, currency, debit, credit, balance), or a bank's own download or PDF statement "
        "in a layout the firm has mapped"
    ),
    rule_catalog=(tds_bank.INFO, tds_totals.INFO),
    maps=(
        MapKind(lines_map.KIND, lines_map.FIELDS, lines_map.check, lines_map.MappedTdsLines, lines_map.summary),
        MapKind(bank_map.KIND, bank_map.FIELDS, bank_map.check, bank_map.MappedBankStatement, bank_map.summary),
    ),
)

__all__ = ["TDS_BANK"]
