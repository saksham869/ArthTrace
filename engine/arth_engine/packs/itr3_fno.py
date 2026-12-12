"""ITR-3 for a trader with equity and F&O activity: the first workflow.

It reads the Zerodha tradebook, runs the duplicate-row part of R2, and computes FIFO P&L and ICAI
turnover (stage 6, rules PNL-FIFO and TURNOVER-ICAI). Contract notes, the funds ledger, the Tax P&L
and the AIS join in weeks 2 and 3, each as a new input and new checks here.
"""
from __future__ import annotations

from . import WorkflowPack

ITR3_FNO = WorkflowPack(
    id="itr3_fno",
    version="0.1.0",
    purpose="tax_working_paper",
    inputs=("zerodha.tradebook",),
    required=("zerodha.tradebook",),
    checks=("R2",),
)
