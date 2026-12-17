"""Schedule FSI for dividends received abroad: the second workflow, built on synthetic files.

It reads ArthTrace's dividend schedule (a CSV) or a dividend statement PDF in a made-up sample
layout, and, as reference data, a file of SBI's TT buying rates. It converts each dividend under
FX-SBI-TT, totals the rupee income by source country (FSI-DIVIDENDS), and writes dividends.json and
a working paper. A dividend read from a PDF keeps its page and line. A dividend given in two files is
counted once (FSI-DUP, exception E4). Built in steps 4 and 5 of the shared-engine plan to
test whether a second module reuses the kernel: the kernel gained reference data in runs and the
shared workbook writer for it, and nothing else.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from arth_engine.export import formula_check
from arth_engine.model import CaseInput, RunResult
from arth_engine.outputs import write_json
from arth_engine.workflow import Computation, WorkflowPack

from .foreign_income import compute, duplicates, workbook
from .foreign_income.adapters.dividend_schedule import DividendSchedule
from .foreign_income.adapters.sample_statement import SampleDividendStatement
from .foreign_income.model import Dividend
from .india_tax.fx import SbiTtRates

RATES = SbiTtRates.kind


def compute_dividends(dividends: tuple[Dividend, ...], case: CaseInput, references: dict[str, Any]) -> Computation:
    """Stage 6: each dividend in rupees at SBI's rate, and the totals by source country."""
    income = compute.run(dividends, case.tax_year, references[RATES])
    earlier = income.totals["dividends"]["rates_from_an_earlier_date"]
    return Computation(
        result=income,
        groups={"conversions": income.conversions},
        totals=income.totals,
        rules=income.rules,
        note=(
            f"{len(income.lines)} dividends converted at SBI TT buying rates; "
            f"{earlier} used the last rate before their date"
        ),
    )


def export(result: RunResult, case: CaseInput, out: Path) -> formula_check.FormulaCheck:
    """dividends.json, then the working paper, then the paper's formula check."""
    income = result.computed
    write_json(
        out / "dividends.json",
        {
            "note": "Dividends from abroad in rupees at SBI TT buying rates, by source country. Exact values.",
            "rules": list(income.rules),
            "totals": income.totals,
            "lines": [
                {
                    "dividend": dividend.id,
                    "conversion": conversion.id,
                    "country": dividend.country,
                    "pay_date": dividend.pay_date,
                    "rupees": compute.rupees(conversion),
                }
                for dividend, conversion in income.lines
            ],
            "conversions": [conversion.to_canonical() for conversion in income.conversions],
        },
    )
    paper = out / "working_paper.xlsx"
    return formula_check.check(paper, workbook.write(result, case, paper))


FSI_DIVIDENDS = WorkflowPack(
    id="fsi_dividends",
    version="0.1.0",
    purpose="tax_working_paper",
    inputs=("foreign.dividends",),
    required=("foreign.dividends",),
    adapters=(DividendSchedule(), SampleDividendStatement()),
    record_group="dividends",
    checks=(duplicates,),
    compute=compute_dividends,
    export=export,
    references=(SbiTtRates(),),
    classify_note="dividends from companies abroad as income from other sources, by source country (Schedule FSI)",
    title="Schedule FSI: dividends received from abroad",
    reads=(
        "ArthTrace's dividend schedule CSV (pay_date, payer, isin, country, currency, gross, tax_withheld), "
        "or a dividend statement PDF in the sample Example Global Brokerage layout (made up, for tests and demos)"
    ),
)
