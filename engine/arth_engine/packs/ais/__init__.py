"""The tax department's statement of a client's year: the AIS, the Annual Information Statement.

The AIS lists what the Income Tax Department has been told about a taxpayer for a financial year: tax deducted
and collected, the financial transactions reporting entities file (SFT), taxes paid, demands and refunds, and
other information. A taxpayer or their CA downloads it from the e-filing portal: the whole statement as a PDF or
as a JSON file for the department's own utility, each opened with a password, or each kind of information on its
own as a spreadsheet. ArthTrace reads one kind so far: the sales of securities and units of mutual funds, which
depositories and the registrars of mutual funds report.

    model.py               a sale as the AIS records it
    adapters/sales.py      ArthTrace's template for those sales
    adapters/sales_map.py  the AIS's own download of them, in a layout a CA of the firm maps once

The AIS's layout is not published, so ArthTrace does not guess it: a firm's CA maps the download once, on a real
file, and every case after reads by that map (kernel/maps.py).
"""
