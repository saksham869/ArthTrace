"""Schedule FSI for dividends received abroad: the second workflow, built on synthetic files.

It reads ArthTrace's dividend schedule (a CSV) or a dividend statement PDF in a made-up sample
layout, and, as reference data, a file of SBI's TT buying rates. It converts each dividend under
FX-SBI-TT, totals the rupee income by source country (FSI-DIVIDENDS), works out the credit for the
tax withheld abroad (FTC, with the CA's inputs: the rate of Indian tax and each treaty rate), and
writes dividends.json and a working paper. A dividend read from a PDF keeps its page and line. A
dividend given in two files is counted once (FSI-DUP, exception E4). Built in steps 4 and 5 of the shared-engine plan to
test whether a second module reuses the kernel: the kernel gained reference data in runs and the
shared workbook writer for it, and nothing else. A list of dividends in another layout, such as a
broker's own report or a firm's own register, is read once a CA of the firm maps it (dividend_map.py).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from arth_engine.export import formula_check
from arth_engine.kernel.rules import RuleInfo
from arth_engine.model import CaseInput, RunResult
from arth_engine.outputs import write_json
from arth_engine.workflow import Computation, MapKind, WorkflowPack

from .foreign_income import compute, credit, duplicates, workbook
from .foreign_income.adapters import dividend_map
from .foreign_income.adapters.dividend_schedule import DividendSchedule
from .foreign_income.adapters.sample_statement import SampleDividendStatement
from .foreign_income.model import Dividend
from .india_tax import ftc as india_ftc
from .india_tax import fx as india_fx
from .india_tax.fx import SbiTtRates

RATES = SbiTtRates.kind


def compute_dividends(dividends: tuple[Dividend, ...], case: CaseInput, references: dict[str, Any]) -> Computation:
    """Stage 6: each dividend in rupees at SBI's rate, the totals by source country, and the credit for
    the tax withheld abroad (E14 where it is above the treaty rate or waits for the CA's inputs)."""
    income = compute.run(dividends, case.tax_year, references[RATES], dict(case.ca_inputs))
    earlier = income.totals["dividends"]["rates_from_an_earlier_date"]
    credit = income.credit.totals
    waits = f", waiting for {', '.join(credit['waiting_for'])}" if credit["waiting_for"] else ""
    return Computation(
        result=income,
        groups={"conversions": income.conversions, "tax_conversions": income.credit.conversions},
        totals=income.totals,
        rules=income.rules,
        findings=income.credit.findings,
        note=(
            f"{len(income.lines)} dividends converted at SBI TT buying rates; "
            f"{earlier} used the last rate before their date; "
            f"foreign tax credit on {credit['dividends']} with tax withheld{waits}"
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
            "foreign_tax": {
                "note": "Each dividend with tax withheld abroad: its tax in rupees under FTC, the treaty's limit and "
                "what is creditable. The figures by country are under totals.",
                "lines": [line.to_canonical() for line in income.credit.lines],
                "conversions": [conversion.to_canonical() for conversion in income.credit.conversions],
            },
        },
    )
    paper = out / "working_paper.xlsx"
    return formula_check.check(paper, workbook.write(result, case, paper))


FSI_DIVIDENDS = WorkflowPack(
    id="fsi_dividends",
    version="0.2.0",
    purpose="tax_working_paper",
    inputs=("foreign.dividends",),
    required=("foreign.dividends",),
    adapters=(DividendSchedule(), SampleDividendStatement()),
    record_group="dividends",
    checks=(duplicates,),
    compute=compute_dividends,
    export=export,
    references=(SbiTtRates(),),
    ca_inputs=credit.CA_INPUTS,
    classify_note="dividends from companies abroad as income from other sources, by source country (Schedule FSI)",
    title="Schedule FSI: dividends received from abroad",
    reads=(
        "ArthTrace's dividend schedule (pay_date, payer, isin, country, currency, gross, tax_withheld) as a CSV "
        "file or an Excel workbook, "
        "or a dividend statement PDF in the sample Example Global Brokerage layout (made up, for tests and demos), "
        "or a list of dividends in a layout the firm has mapped, such as a broker's report (in PDF too) or the firm's "
        "own register"
    ),
    maps=(MapKind(dividend_map.KIND, dividend_map.FIELDS, dividend_map.check, dividend_map.MappedDividends,
                  dividend_map.summary),),
    rule_catalog=tuple(
        RuleInfo.of(version) for book in (india_fx.RULES, compute.RULES, india_ftc.RULES) for version in book.versions()
    ),
)
