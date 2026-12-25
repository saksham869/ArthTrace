"""Workflow packs: each workflow's adapters, reference data, checks, rules and files for people.

A pack is a WorkflowPack (arth_engine/workflow.py), a Python constant that a caller hands to run().
Packs may import the kernel; the kernel never imports a pack.

    banking/          bank statements: the CSV template, BANK-BALANCE
    capital_markets/  broker trades: the tradebook adapter, R2, FIFO and turnover, the ITR-3 workbook
    foreign_income/   dividends from abroad: the dividend schedule, FSI-DIVIDENDS, the FSI workbook
    funds/            a client's money at a broker: the funds ledger, LEDGER-BALANCE, LEDGER-TOTALS
    india_tax/        Indian tax rules several workflows share, such as FX-SBI-TT for foreign income
    ais/              the tax department's AIS: the template for its sales of securities, and the map of its own download
    tds/              tax deducted at source as Form 26AS gives it: the template for its lines, the map of a download,
                      and TDS-CREDIT
    payments/         a payment gateway's settlement report: the template, the map of a gateway's own report,
                      SETTLEMENT-LINES, SETTLEMENT-SAME and SETTLEMENT-PENDING
    assurance/        a company's approved payments and its bank's payment report: the two templates, the maps
                      of an ERP's and a bank's own files, and PAYMENT-APPROVER
    reconciliation/   two sources paired: MATCH-LEDGER-BANK, MATCH-SETTLEMENT-BANK, MATCH-PAYMENT-EXECUTION,
                      MATCH-AIS-TRADES and MATCH-TDS-BANK, their totals and working papers
    itr3_fno.py       ITR-3 for a trader with equity and F&O activity, wired from capital_markets
    fsi_dividends.py  Schedule FSI for dividends received abroad, wired from foreign_income
    funds_ledger.py   a funds ledger checked line by line, wired from funds
    ledger_bank.py    a funds ledger against the bank statement, wired from funds, banking and reconciliation
    ais_trades.py     the AIS's sales of securities against the tradebooks, wired from ais, capital_markets and
                      reconciliation
    tds_bank.py       Form 26AS's tax deducted against the bank statement, wired from tds, banking and reconciliation
    settlement_bank.py  a gateway's settlements against the bank statement, wired from payments, banking and
                      reconciliation: the first workflow of Banking and Settlement
    payment_execution.py  approved payments against the bank's payment report, wired from assurance and
                      reconciliation: the first workflow of Payment Assurance
"""
from __future__ import annotations

from ..workflow import WorkflowPack
from .ais_trades import AIS_TRADES
from .fsi_dividends import FSI_DIVIDENDS
from .funds_ledger import FUNDS_LEDGER
from .itr3_fno import ITR3_FNO
from .ledger_bank import LEDGER_BANK
from .payment_execution import PAYMENT_EXECUTION
from .settlement_bank import SETTLEMENT_BANK
from .tds_bank import TDS_BANK

PACKS: dict[str, WorkflowPack] = {
    pack.id: pack
    for pack in (ITR3_FNO, FSI_DIVIDENDS, FUNDS_LEDGER, LEDGER_BANK, AIS_TRADES, TDS_BANK, SETTLEMENT_BANK,
                 PAYMENT_EXECUTION)
}

__all__ = [
    "WorkflowPack", "ITR3_FNO", "FSI_DIVIDENDS", "FUNDS_LEDGER", "LEDGER_BANK", "AIS_TRADES", "TDS_BANK",
    "SETTLEMENT_BANK", "PAYMENT_EXECUTION", "PACKS",
]  # fmt: skip
