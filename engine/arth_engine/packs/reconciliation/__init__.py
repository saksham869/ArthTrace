"""Reconciliation: records from two sources paired by the kernel's matcher (kernel/match.py).

    ledger_bank.py  MATCH-LEDGER-BANK: a funds ledger's deposits and withdrawals against the bank account
    compute.py      LEDGER-BANK-TOTALS: what matched, what is missing and what is ambiguous, by amount
    workbook.py     the working paper: every pairing with both lines, and the totals as formulas
    settlement_bank.py     MATCH-SETTLEMENT-BANK: a payment gateway's settlements against the bank account, by
                           UTR first and then by amount and date
    settlement_totals.py   SETTLEMENT-BANK-TOTALS: how the money flowed, and the settlements and bank lines by status
    settlement_workbook.py the working paper: every settlement, its lines and its bank line, with formulas
    payment_execution.py   MATCH-PAYMENT-EXECUTION: a bank's payment report against a company's approved payments,
                           by payment id first and then by account and amount within the approval's window, and
                           each paid line checked against its approval
    payment_totals.py      PAYMENT-EXECUTION-TOTALS: how the approved total became what the bank paid
    payment_workbook.py    the working paper: every approval and every bank line, with formulas
    ais_trades.py          MATCH-AIS-TRADES: the AIS's sales of securities against the tradebooks' delivery sales,
                           by ISIN and quantity within five days
    ais_totals.py          AIS-TRADES-TOTALS: both sides by status, and the values of the sales found on both
    ais_workbook.py        the working paper: every AIS sale and every delivery sale, with formulas
    tds_bank.py            MATCH-TDS-BANK: Form 26AS's interest and dividends against the bank's credits, by their net
                           within three days
    tds_totals.py          TDS-BANK-TOTALS: the tax by status of booking, kind and deductor, and what the bank showed
    tds_workbook.py        the working paper: every line, every deductor and every bank line, with formulas

The first module to use the matcher on real kinds of record. Its exceptions are E15, a record one
source shows and the other does not, and E16, a record that could pair more than one way; settlements add
E22, a settlement the bank credited short or over, payments E25 to E32, what a payment the bank made
does not share with its approval, the AIS E33, a sale the AIS records that no tradebook shows, and E34, a
delivery sale the AIS does not list, and tax deducted E36, interest or a dividend in Form 26AS with no bank credit of
its net.
"""
