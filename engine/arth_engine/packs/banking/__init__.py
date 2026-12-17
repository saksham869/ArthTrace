"""Bank statements: the lines of a client's bank account, each with the balance after it.

    adapters/   the statements it reads: ArthTrace's bank statement template (a CSV)
    model.py    a bank line, with the closing balance the statement prints after it
    balance.py  BANK-BALANCE: each closing balance must follow from the one before it (E3)

Built in step 6 of the shared-engine plan for the first reconciliation of two sources: a broker's
funds ledger against the bank account its money moves through. Adapters for real banks' statements
come with consented files.
"""
