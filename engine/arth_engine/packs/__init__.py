"""Workflow packs: each workflow's adapters, checks, rules and files for people.

A pack is a WorkflowPack (arth_engine/workflow.py), a Python constant that a caller hands to run().
Packs may import the kernel; the kernel never imports a pack.

    capital_markets/  broker trades: the tradebook adapter, R2, FIFO and turnover, the ITR-3 workbook
    india_tax/        Indian tax rules several workflows share, such as FX-SBI-TT for foreign income
    itr3_fno.py       ITR-3 for a trader with equity and F&O activity, wired from capital_markets
"""
from __future__ import annotations

from ..workflow import WorkflowPack
from .itr3_fno import ITR3_FNO

__all__ = ["WorkflowPack", "ITR3_FNO"]
