"""Payment assurance: what a company approved to pay, checked against what its bank executed.

    adapters/       the files it reads, each in ArthTrace's template, as a CSV file or an Excel workbook: the
                    company's list of approved payments, and the bank's report of the payments it executed;
                    and the same two in a layout a CA has mapped (approved_map.py, report_map.py)
    model.py        an approved payment, with its beneficiary, amount, window and approval; and a line of the
                    bank's payment report, paid, rejected or returned
    approvals.py    PAYMENT-APPROVER: a payment approved by the person who prepared it (E24)

Built for the first workflow of Payment Assurance: approved payments against the bank's payment report
(payment_execution.py, with reconciliation/payment_execution.py). It only reads: it verifies what happened
and produces evidence, and holds, stops or changes no payment. A firm's own ERP export or its bank's own
report is read through a map its CA writes once; adapters for banks' own reports come with consented files.
"""
