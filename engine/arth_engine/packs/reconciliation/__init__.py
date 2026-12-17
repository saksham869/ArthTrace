"""Reconciliation: records from two sources paired by the kernel's matcher (kernel/match.py).

    ledger_bank.py  MATCH-LEDGER-BANK: a funds ledger's deposits and withdrawals against the bank account
    compute.py      LEDGER-BANK-TOTALS: what matched, what is missing and what is ambiguous, by amount
    workbook.py     the working paper: every pairing with both lines, and the totals as formulas

The first module to use the matcher on real kinds of record. Its exceptions are E15, a record one
source shows and the other does not, and E16, a record that could pair more than one way.
"""
