# Test pack

`make_pack.py` writes Zerodha-style tradebooks for one made-up client year, FY 2025-26, on real NSE market data. The output is byte-for-byte the same on every machine.

`fsi_samples.py` holds made-up files for the dividend workflow (Schedule FSI): a dividend schedule, SBI rates and a case, with the CA inputs for the foreign tax credit (31.2% Indian tax, the US treaty's 25%). `python3 testpack/fsi_samples.py` writes them to `out/fsi`, and to `out/fsi-mapped` the same three dividends in the report of Example Broker, a broker made up for the test pack, in a layout of its own: the broker's name and the period above the header, dates as 15-Sep-2025, a net amount beside the gross and an end line. No adapter reads it; `example-broker.map.json`, a CA's map of the layout, does, as a CSV file and as a workbook. `example-broker.pdf` is the same report as a PDF, each security's name wrapped onto a second line, read by `example-broker-pdf.map.json`. `example-broker-activity.csv` is Example Broker's activity report: each transaction a row of its own, the tax withheld on a dividend a negative amount on its own row, and an interest row to pass over; `example-broker-activity.map.json` pairs each tax row with its dividend, into the same three dividends. The layout copies no real broker's.

`pdf_samples.py` writes made-up PDFs, byte by byte through `pdf_writer.py`, with no PDF library, so they are the same on every machine: a two-page dividend statement from Example Global Brokerage (an invented platform) holding the same three dividends, the same statement locked with the password 1234, a scan with no text, a page in an unknown layout, and a statement whose totals do not add up. `python3 testpack/pdf_samples.py` writes them to `out/pdf`. No real company issued them.

`ledger_samples.py` writes made-up funds ledgers in the layout of Groww's "Statement of accounts of funds" PDF, for the funds ledger workflow: a year on one landscape page, 13 entries newest first under a header printed over two lines, with payment references and voucher numbers wrapping onto a second line, as on the real statement; the same ledger with one debit changed so its balance breaks; and the same entries over two pages. The layout comes from a real statement its owner shared, read outside the repository; every value is made up, the client is "Sample Client (made up)", and a MADE-UP watermark crosses each page. `python3 testpack/ledger_samples.py` writes the ledgers and a case to `out/ledger`.

`bank_samples.py` writes a made-up bank statement in ArthTrace's bank statement template for the same client and year: salary, rent and bills, and a line for each of the sample ledger's deposits and withdrawals, a day later for payouts. A second statement has one payout missing and a rent payment that fits a deposit as well as its own bank line. Two more fill the template's holder columns: `bank-named.csv` names the sample client, and `bank-other-holder.csv` another made-up client, for the holder check. `bank.xlsx` is the statement as an Excel workbook a CA might keep: date cells shown as 01-04-2025, amounts as numbers with an empty cell for no debit or credit, and each balance a formula on the one above, saved with the result Excel would give, binary rounding and all (1036308.8500000001). `python3 testpack/bank_samples.py` writes them, the sample ledger and a case to `out/bank`. No bank issued them.

`example-bank.csv` and `example-bank.xlsx` hold the same lines as the download of Example Bank, a bank made up for the test pack, in a layout of its own: the bank's name, the account and the period above the header, dates as 01/04/2025, amounts grouped 1,23,456.78, balances marked Cr and a summary under the lines. No adapter reads it; `example-bank.map.json`, a CA's map of the layout, does. `example-bank-web.xls` is the same download as a web page under an `.xls` name, as some banks send their "Excel" download: the bank's name in a heading, the account in a table of its own, then the lines' table, each empty cell written `&nbsp;`, with the summary under the lines. The same map reads it into the same lines, the header at row 6 of the page. `example-bank.pdf` is Example Bank's statement of the same lines on two PDF pages: the header printed over two lines and again on page 2, an opening balance, a balance carried forward and brought forward, a footer on each page, long descriptions wrapped onto the line below, and a summary after the lines. `example-bank-pdf.map.json` reads it, passing over the opening balance, the balances carried and brought forward and the footers, into the CSV's lines exactly. `bank_samples.EXAMPLE_PDF_LOCKED` is the same PDF locked with a made-up password, `PDF_PASSWORD`, as banks send statements by email. `python3 testpack/bank_samples.py` writes them with the ledger and a case to `out/bank-mapped`. The layout copies no real bank's.

`xlsx_writer.py` writes those workbooks part by part, with no spreadsheet library, so they are the same bytes on every machine. They are laid out the way Excel saves a workbook (text in a shared string table, dates as day numbers under a date format, each formula with its saved result) and stored in the zip uncompressed, so no zlib version can change a byte. `fsi_samples.py` uses it for `dividends.xlsx`, the dividend schedule as a workbook.

`xls_writer.py` writes Excel 97-2003 workbooks (`.xls`) the same way, with no spreadsheet library: an OLE compound file holding one Workbook stream of the few BIFF8 records a reader needs, with no timestamps, so the bytes never change. `bank.xls`, `example-bank.xls`, `dividends.xls` and `example-broker.xls` hold the same cells as their `.xlsx` siblings, and a test checks that each reads cell for cell alike. The engine reads real `.xls` files through xlrd, and where LibreOffice is installed a test also reads an `.xls` file LibreOffice saves.

`pdf_writer.py` writes the PDFs: text in Helvetica placed where a page needs it, rules, an optional picture and optional RC4 encryption, one content stream per page and no timestamps, so the bytes never change. `pdf_samples.py`, `ledger_samples.py`, `bank_samples.py` and `fsi_samples.py` lay out their pages with it, and it holds none of their data.

| Case | What it is | Must raise |
|---|---|---|
| `out/clean` | Equity and F&O tradebooks for the year | Nothing |
| `out/seeded` | The same year with planted problems | What `expected.json` lists |

**Real**, from NSE's daily bhavcopy files (`market/nse-eod-2025-26.csv`): the 13 trading days, the five stocks and their ISINs, the NIFTY and BANKNIFTY contracts with NSE's own trading symbols, expiry dates and lot sizes, and every price. Each trade takes one of that day's real prices for its instrument: open, high, low, close or last.

**Made up**: the client, the trade and order numbers, the quantities (always whole lots), the times, and whether a position opened with a buy or a sell.

Quantity and price are written with 6 decimals, as Console's CSV writes them. fo-wrapped confirmed this for F&O; equity is assumed to match until a real file shows otherwise.

`expected.json` also carries the P&L and turnover the engine must reach, worked out by `make_pack.py` from the round trips it made, not by the engine. A stock is in at most one position at a time, so first-in-first-out pairing has exactly one answer.

Each planted problem arrives with the file it needs. The duplicate row (E4) is in the tradebooks now. Contract notes and the funds ledger bring E1, E5 and E11 in week 2, the AIS brings E9 in week 3, and the GIFT worked example brings E14 in week 4. The clean year never trades on 30 March 2026, the year's last trading day: problem 4 trades on it.

## Rebuilding the market file

Only needed to add days or instruments. `pick_market.py` reads NSE's "UDiFF Common Bhavcopy Final" files from a folder outside the repo and picks rows by fixed rules (its docstring lists them), so the same files always give the same output. The download commands are in `market/README.md`.

```bash
python3 testpack/pick_market.py ~/Downloads/nse-small
```

## What the real data showed

1. **NSE's contract names are the symbols the engine reads.** Across all 310,993 F&O rows in the files used (every stock and index on 8 days, NIFTY and BANKNIFTY on 5 more), the engine's symbol parser agreed with NSE's own expiry date, strike and option type every time.
2. **The holiday list is right.** The rule the first test pack used (Thursday expiries until August 2025, Tuesday from September, moved to the previous trading day for a holiday on the list) gives every NIFTY monthly expiry of the year and all 35 weekly expiries seen, including the three moved by holidays: 30 April 2025, 20 October 2025 and 2 March 2026.
3. **NSE changed live contracts' expiry dates and lot sizes without changing their symbols.** NIFTY25SEPFUT showed an expiry of 25 September 2025 on 9 July and 30 September from 20 August, after expiries moved to Tuesdays. NIFTY26MAR25000CE showed 26 March, then 31 March, then 30 March 2026, and its lot went from 75 to 65. The engine's instrument key includes the expiry date, so a position held across such a change would get two keys; FIFO therefore pairs F&O by exchange and trading symbol, and a test holds a contract across the September move. The first real Zerodha file will show which expiry date Console prints. Every held contract in this pack keeps one expiry date and one lot size.
4. **Lot sizes moved during the year**: NIFTY from 75 to 65, BANKNIFTY from 30 to 35 and back to 30, each change reaching newer contracts first.
5. **HDFC Bank went ex-bonus 1:1 on 26 August 2025**, so its price halves between 20 August and 17 September in the data. The clean year never holds a stock across a jump like this. A holding that crosses a bonus would make a good planted problem later, because the share count doubles while the price halves.
