"""The AIS against the tradebooks: every sale the tax department records, found in the client's trades.

The seventh workflow, and the fifth of Capital markets. It reads the client's tradebooks, as the ITR-3 workflow does
(capital_markets/adapters/zerodha_tradebook.py), and the AIS's sales of securities: ArthTrace's template
(ais/adapters/sales.py) as a CSV file or an Excel workbook, or the AIS's own download in a layout a CA of the firm has
mapped once (ais/adapters/sales_map.py). The department publishes no layout for that download, so ArthTrace ships no
guess at one.

Stage 4 runs R2 on the trades, so a duplicate row is set aside as the ITR-3 run sets it aside (E4). MATCH-AIS-TRADES
then finds the tradebooks' delivery sales as PNL-FIFO does, per ISIN and day, and pairs each AIS sale with the one of
its ISIN and exact quantity within five days: E33 for a sale the AIS records that no tradebook shows, which may have
gone through another broker or demat account, E34 for a delivery sale the AIS does not list, and E16 where more than
one pairing fits. AIS-TRADES-TOTALS counts and adds up both sides, and sets the AIS's values beside the trades' for the
sales found on both, as a difference shown, never raised: the AIS's value is often an estimate at a day's price. It
writes ais.json and a working paper whose figures are formulas over the AIS's sales and the trades'.

The ITR-3 run is unchanged by it: the same tradebooks give the same ITR-3 run, with or without this check beside it.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from arth_engine.export import formula_check
from arth_engine.model import CaseInput, Finding, RunResult
from arth_engine.outputs import write_json
from arth_engine.workflow import Computation, MapKind, WorkflowPack

from .ais.adapters import sales_map
from .ais.adapters.sales import AisSalesTemplate
from .capital_markets.adapters.zerodha_tradebook import ZerodhaTradebook
from .capital_markets.checks import r2_duplicates
from .capital_markets.model import Trade
from .reconciliation import ais_totals, ais_trades, ais_workbook
from .reconciliation.ais_trades import AisTradesMatch


class TradesOnly:
    """R2 on the trades alone: the AIS's sales are not tradebook rows. Its findings are the ITR-3 run's own for the
    same tradebooks, so a CA's decision on a duplicate means the same in both."""

    ID = r2_duplicates.ID
    VERSION = r2_duplicates.VERSION

    def run(self, records: tuple[Any, ...]) -> list[Finding]:
        return r2_duplicates.run(tuple(record for record in records if isinstance(record, Trade)))


def compute_totals(records: tuple[Any, ...], case: CaseInput, references: dict[str, Any], matched: AisTradesMatch) -> Computation:
    """Stage 6: both sides by status, in counts and rupees, and the values of the sales found on both."""
    recon = ais_totals.run(records, matched)
    totals = recon.totals["ais"]
    note = (
        f"{totals['ais']['found']['count']} of {totals['ais']['sales']['count']} AIS sales found in the tradebooks; "
        f"{totals['ais']['not in the files']['count']} not in the files; {totals['trades']['not in the AIS']['count']} of "
        f"{totals['trades']['delivery_sales']['count']} delivery sales not in the AIS"
    )
    return Computation(result=recon, groups={}, totals=recon.totals, rules=recon.rules, note=note)


def export(result: RunResult, case: CaseInput, out: Path) -> formula_check.FormulaCheck:
    """ais.json, then the working paper, then the paper's formula check."""
    recon: ais_totals.AisTradesTotals = result.computed
    matched = recon.matched

    def partner(record_id: str) -> str | None:
        found = matched.partner_of(record_id)
        return found.id if found is not None else None

    write_json(
        out / "ais.json",
        {
            "note": "The AIS's sales of securities against the delivery sales in the tradebooks. Exact values; the AIS's "
                    "values are as the AIS gives them, often estimates.",
            "rules": list(recon.rules),
            "totals": recon.totals,
            "ais": [
                {"sale": sale.id, "sold_on": sale.sold_on, "isin": sale.isin, "security": sale.security,
                 "security_class": sale.security_class, "quantity": sale.quantity,
                 "consideration": sale.consideration.amount, "cost": sale.cost.amount if sale.cost is not None else None,
                 "information_code": sale.information_code, "reported_by": sale.reported_by,
                 "fund_units": sale.fund_units, "status": matched.status(sale.id), "found_as": partner(sale.id),
                 "difference": matched.difference(sale)}
                for sale in matched.ais
            ],
            "delivery_sales": [
                {**sale.to_canonical(), "status": matched.status(sale.id), "found_as": partner(sale.id)}
                for sale in matched.sales
            ],
            "links": [link.to_canonical() for link in matched.result.links],
            "ambiguities": [item.to_canonical() for item in matched.result.ambiguous],
        },  # fmt: skip
    )
    paper = out / "working_paper.xlsx"
    return formula_check.check(paper, ais_workbook.write(result, case, paper))


AIS_TRADES = WorkflowPack(
    id="ais_trades",
    version="0.1.0",
    purpose="tax_working_paper",
    inputs=("zerodha.tradebook", sales_map.KIND),
    required=("zerodha.tradebook", sales_map.KIND),
    adapters=(ZerodhaTradebook(), AisSalesTemplate()),
    record_group="sale_records",
    checks=(TradesOnly(),),
    match=ais_trades.run,
    compute=compute_totals,
    export=export,
    classify_note="no classification step: the ITR-3 workflow classifies the trades; this one finds the AIS's sales in them",
    title="The AIS against the tradebooks: every sale the tax department records, found in the client's trades",
    reads=(
        "the client's Zerodha tradebook CSVs, and the AIS's sales of securities in ArthTrace's template (sold_on, isin, "
        "security, security_class, quantity, sale_consideration, cost_of_acquisition, information_code, reported_by) as a "
        "CSV file or an Excel workbook, or the AIS's own download in a layout the firm has mapped"
    ),
    rule_catalog=(ais_trades.INFO, ais_totals.INFO),
    maps=(MapKind(sales_map.KIND, sales_map.FIELDS, sales_map.check, sales_map.MappedAisSales, sales_map.summary),),
)

__all__ = ["AIS_TRADES"]
