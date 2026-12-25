"""Payments: what a payment gateway collected for a merchant and paid out to the merchant's bank account.

    adapters/       the reports it reads: ArthTrace's settlement report template, a CSV file or a workbook
    model.py        a settlement line: a payment, refund, chargeback or adjustment, with its fee and tax
    lines.py        SETTLEMENT-LINES: each line's credit or debit must follow from its amount, fee and tax (E20)
    settlements.py  a settlement, the lines a gateway paid out in one bank transfer; SETTLEMENT-SAME: its
                    lines must agree on its UTR and date (E21)
    pending.py      SETTLEMENT-PENDING: a payment taken more than seven days before the report ends and
                    not settled (E23)

Built for the first workflow of Banking and Settlement: a gateway's settlements against the bank account
they are paid into (settlement_bank.py, with reconciliation/settlement_bank.py). Adapters for gateways'
own reports come with consented files.
"""
