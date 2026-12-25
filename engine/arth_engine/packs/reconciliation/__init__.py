"""Reconciliation: records from two sources paired by the kernel's matcher (kernel/match.py).

    ledger_bank.py  MATCH-LEDGER-BANK: a funds ledger's deposits and withdrawals against the bank account
    compute.py      LEDGER-BANK-TOTALS: what matched, what is missing and what is ambiguous, by amount
    workbook.py     the working paper: every pairing with both lines, and the totals as formulas
    settlement_bank.py     MATCH-SETTLEMENT-BANK: a payment gateway's settlements against the bank account, by
                           UTR first and then by amount and date
    settlement_totals.py   SETTLEMENT-BANK-TOTALS: how the money flowed, and the settlements and bank lines by status
    settlement_workbook.py the working paper: every settlement, its lines and its bank line, with formulas

The first module to use the matcher on real kinds of record. Its exceptions are E15, a record one
source shows and the other does not, and E16, a record that could pair more than one way; settlements add
E22, a settlement the bank credited short or over.
"""
