"""Tax deducted at source, as Form 26AS gives it: each line of tax a deductor deducted from a payment to the client.

Form 26AS is the department's annual tax statement on TRACES (Form No. 168 from Tax Year 2026-27, under the
Income-tax Act, 2025). Its part of tax deducted lists each deductor, by name and TAN, and under it each payment: the
section, the date of payment or credit, the status of booking, the amount paid or credited, the tax deducted and the
TDS deposited. The AIS repeats the same lines in its part on TDS and TCS. TRACES offers the statement as a PDF, an
Excel workbook, a text file or a web page, and publishes no layout for them. ArthTrace reads the text file and the web
page saved from the browser as downloaded, finding Part I by the titles its tables print (adapters/download.py); its
own template (adapters/lines.py), for lines copied from the statement; and a download whose rows each name the
deductor through a map a CA of the firm makes once (adapters/lines_map.py).

credit.py checks each line's status of booking (TDS-CREDIT): the department gives the return credit for what Form 26AS
reflects, so a line it does not mark final is raised for the CA.
"""
