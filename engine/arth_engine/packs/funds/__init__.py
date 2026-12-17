"""A client's money at a broker: the funds ledger, its running balance and its totals.

    adapters/   the ledgers it reads: Groww's "Statement of accounts of funds" (a PDF)
    model.py    a ledger entry, with the closing balance the statement prints after it
    balance.py  LEDGER-BALANCE: each closing balance must follow from the one before it (E3)
    compute.py  LEDGER-TOTALS: opening and closing balances, deposits, withdrawals, settlement bills
    workbook.py the working paper: the totals as formulas over every entry, and the exceptions

Built in step 6 of the shared-engine plan, on the layout of a real ledger its owner shared.
"""
