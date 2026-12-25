"""ITR-3 for a trader with equity and F&O activity: the first workflow.

It reads the Zerodha tradebook, runs the duplicate-row part of R2, and computes FIFO P&L and ICAI
turnover (stage 6, rules PNL-FIFO and TURNOVER-ICAI). Its files for people are pnl.json and the
ITR-3 working paper, followed by the paper's formula check. The AIS's sales of securities are checked
against the same tradebooks by a workflow of their own (ais_trades.py), so this run stays as it is;
contract notes, the funds ledger and the Tax P&L join here later, each as a new input and new checks.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from arth_engine.export import formula_check
from arth_engine.model import CaseInput, RunResult
from arth_engine.outputs import write_json
from arth_engine.workflow import Computation, WorkflowPack

from .capital_markets import compute, workbook
from .capital_markets.adapters.zerodha_tradebook import ZerodhaTradebook
from .capital_markets.checks import r2_duplicates
from .capital_markets.compute import fifo, turnover
from .capital_markets.model import Trade


def compute_pnl(trades: tuple[Trade, ...], case: CaseInput, references: dict[str, Any]) -> Computation:
    """Stage 6: FIFO P&L, open positions and ICAI turnover, on the trades that count. This workflow
    reads no reference data yet."""
    pnl = compute.run(trades, case.tax_year)
    return Computation(
        result=pnl,
        groups={
            "pnl_matches": pnl.matches,
            "open_positions": pnl.open_positions,
            "unmatched_sales": pnl.unmatched_sales,
        },
        totals=pnl.totals,
        rules=pnl.rules,
        findings=tuple(compute.findings(pnl)),
        note=(
            f"{len(pnl.matches)} closed quantities, {len(pnl.open_positions)} positions open, "
            f"{len(pnl.unmatched_sales)} sales with no purchase in the files"
        ),
    )


def export(result: RunResult, case: CaseInput, out: Path) -> formula_check.FormulaCheck:
    """pnl.json, then the working paper, then the paper's formula check."""
    pnl = result.computed
    write_json(
        out / "pnl.json",
        {
            "note": "Realised P&L first in, first out, and ICAI turnover, before charges. Exact values.",
            "rules": list(pnl.rules),
            "totals": pnl.totals,
            "matches": [match.to_canonical() for match in pnl.matches],
            "open_positions": [position.to_canonical() for position in pnl.open_positions],
            "unmatched_sales": [sale.to_canonical() for sale in pnl.unmatched_sales],
        },
    )
    paper = out / "working_paper.xlsx"
    checkpoints = workbook.write(result, case.firm_ref, case.case_ref, case.tax_year, paper, decisions=case.decisions)
    return formula_check.check(paper, checkpoints)


ITR3_FNO = WorkflowPack(
    id="itr3_fno",
    version="0.1.0",
    purpose="tax_working_paper",
    inputs=("zerodha.tradebook",),
    required=("zerodha.tradebook",),
    adapters=(ZerodhaTradebook(),),
    record_group="trades",
    checks=(r2_duplicates,),
    compute=compute_pnl,
    export=export,
    match_note="week 2: R1 and R8 against contract notes",
    classify_note="F&O as non-speculative business, same-day equity as speculative, delivery as capital gains",
    title="ITR-3 for a trader with equity and F&O activity",
    reads="a Zerodha tradebook CSV",
    rule_catalog=(fifo.INFO, turnover.INFO),
)
