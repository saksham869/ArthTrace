"""Workflow packs: each workflow's adapters, reference data, checks, rules and files for people.

A pack is a WorkflowPack (arth_engine/workflow.py), a Python constant that a caller hands to run().
Packs may import the kernel; the kernel never imports a pack.

    capital_markets/  broker trades: the tradebook adapter, R2, FIFO and turnover, the ITR-3 workbook
    foreign_income/   dividends from abroad: the dividend schedule, FSI-DIVIDENDS, the FSI workbook
    funds/            a client's money at a broker: the funds ledger, LEDGER-BALANCE, LEDGER-TOTALS
    india_tax/        Indian tax rules several workflows share, such as FX-SBI-TT for foreign income
    itr3_fno.py       ITR-3 for a trader with equity and F&O activity, wired from capital_markets
    fsi_dividends.py  Schedule FSI for dividends received abroad, wired from foreign_income
    funds_ledger.py   a funds ledger checked line by line, wired from funds
"""
from __future__ import annotations

from ..workflow import WorkflowPack
from .fsi_dividends import FSI_DIVIDENDS
from .funds_ledger import FUNDS_LEDGER
from .itr3_fno import ITR3_FNO

PACKS: dict[str, WorkflowPack] = {pack.id: pack for pack in (ITR3_FNO, FSI_DIVIDENDS, FUNDS_LEDGER)}

__all__ = ["WorkflowPack", "ITR3_FNO", "FSI_DIVIDENDS", "FUNDS_LEDGER", "PACKS"]
