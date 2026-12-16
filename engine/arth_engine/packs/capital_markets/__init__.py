"""Capital markets: everything the engine knows about broker trades.

    adapters/   the Zerodha tradebook, read by header name and refused in any other layout
    checks/     R2, duplicate rows in a tradebook (E4)
    compute/    PNL-FIFO and TURNOVER-ICAI, with E13 for positions still open
    keys.py     instrument keys and NSE's contract names
    model.py    trades, closed quantities, open positions and sales with no purchase
    workbook.py the ITR-3 working paper

This code sat in the kernel until step 2 of the shared-engine plan. It may import the kernel; the
kernel never imports it. Workflows that use it, such as ITR-3 for an F&O trader (packs/itr3_fno.py),
wire these parts into the kernel's stages.
"""
