"""Foreign income: dividends from shares held abroad, for Schedule FSI.

    adapters/   ArthTrace's dividend schedule (a CSV template), refused in any other layout
    model.py    a dividend paid abroad, with its gross amount and the tax withheld
    compute.py  FSI-DIVIDENDS: each dividend's rupee value under FX-SBI-TT, and the totals by country
    credit.py   the credit for the tax withheld abroad under FTC, with the CA's inputs it needs
    workbook.py the working paper: dividends, the rates used, the totals by country and the credit

Built on synthetic files in steps 4 and 5 of the shared-engine plan, to test whether a second module
reuses the kernel. Adapters for real platform statements come with consented files.
"""
