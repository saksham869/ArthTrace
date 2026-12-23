# Two-minute demo

Everything here uses the made-up files in `testpack/out`. Never use a real client's files in a demo, a screenshot or a recording.

**Before you start:** from the repository root, run `./demo.sh`. It makes the test files, starts the service on port 8000 and the app on port 3000. Open http://localhost:3000. Use a new client reference for each case (SYN-DEMO-01, SYN-DEMO-02, …): the same reference continues the same case, by design. To start from an empty list of cases, point the service at a new data folder: `ARTH_DATA=~/arth-private/demo-fresh ./demo.sh`.

## The path (about two minutes)

| Time | Do | Point out |
|---|---|---|
| 0:00 | New case. F&O is selected. Continue. Client reference `SYN-DEMO-01`, Create case | A reference, not a name; the tax year is FY 2025-26 |
| 0:10 | Tick the synthetic consent, Record consent, Continue | Consent comes before any file; real clients' consent is never preselected |
| 0:20 | Drop `testpack/out/seeded/tradebook-EQ-2025-26.csv` and `tradebook-FO-2025-26.csv`. Continue, Run reconciliation | Each file is checked as a run would check it |
| 0:35 | The run: the manifest SHA-256, "Working paper formulas checked: 12 of 12 match", F&O gross profit ₹4,77,541.75 | The hash is the run's identity: same files, rules and decisions give the same hash |
| 0:50 | Click F&O gross profit or loss, then the first closed quantity, then Source line. Escape | Figure → record → source: the trade's row exactly as the tradebook has it |
| 1:10 | Exceptions: E4, a duplicate row. Press J, then Enter. Choose Accept, reviewer `CA-01`, Record decision | The decision makes a new run; the banner shows both run ids |
| 1:30 | Click the earlier run's id in the banner | The old run is unchanged and says a newer one exists |
| 1:45 | Back to the new run. Download evidence pack | `arthtrace-evidence-{run_id}.zip`: working paper, manifest, hash, findings |

## If there is more time

- **Dividends from abroad:** workflow Schedule FSI; upload `testpack/out/pdf/statement.pdf` (or `statement-locked.pdf`, password `1234`, to show the password asked for only when needed) and the reference file `testpack/out/fsi/sbi-tt-rates.csv`. The run shows US ₹13,261.18, GB ₹8,420.00, total ₹21,681.18, and the foreign tax credit "Waiting for CA input". In CA inputs give 31.2 and, for US, 25; Save and run again: the US credit is ₹3,315.09 in a new run.
- **A refused file:** upload `testpack/out/pdf/scanned.pdf` to a dividend case: it is refused with the service's reason (a scan has no text to read).
- **Funds ledger:** upload `testpack/out/ledger/ledger.pdf`: closing balance ₹6,749.50, difference ₹0.00. In a second case, `ledger-broken.pdf` gives E3, which names page 1, line 20 (the entry) and line 22 (the balance before).
- **Ledger against the bank:** upload `testpack/out/bank/ledger.pdf` and `bank-problems.csv`: E15 (a withdrawal with no bank line) and E16 (a deposit that could pair two ways).
- **A bank statement kept in Excel:** in a "Ledger against the bank" case, upload `ledger.pdf` and `bank.xlsx` (or `bank.xls`, the Excel 97-2003 form many banks still send) from `testpack/out/bank`. The figures are the CSV's, and a bank line's evidence shows its row and the cells as the workbook holds them.
- **Someone else's bank statement:** make a "Ledger against the bank" case with `ledger.pdf` and `bank-other-holder.csv` from `testpack/out/bank`. The run's Holder line says the files name different holders, and E17 points at the ledger's client name and the bank statement's holder column, without showing either. With `bank-named.csv` instead, the Holder line says every file names the same holder, linked by name.
- **Teach ArthTrace a bank's layout:** in a "Ledger against the bank" case, upload `ledger.pdf` and `example-bank.csv` from `testpack/out/bank-mapped`. The bank's download is refused, with Teach ArthTrace this layout. Click row 7, then pick Txn Date, Description, Balance, Value Date, Ref No./Cheque No., Debit and Credit; DD/MM/YYYY, 1,23,456.78 (Indian), Oldest first; Ends the table on row 33; tick Cr or Dr; give a title. Try the map with 123,456.78 first: row 8 is refused, naming the Balance column. With 1,23,456.78: 24 lines, and every balance follows. Confirm with `CA-01`: the file is added, and the run pairs it as the template's statement pairs. The Maps page shows the map, part by part.
- **Teach ArthTrace a broker's report:** in a Schedule FSI case, upload `example-broker.csv` from `testpack/out/fsi-mapped`. It is refused, with Teach ArthTrace this layout. Click row 6, pick Payment Date, Security, ISIN, Country, Gross Amount, Tax Withheld and Currency; DD-MMM-YYYY and 123,456.78 (thousands); Ends the table on row 11; give a title. Try the map: 3 dividends, GBP gross 80.00 and USD gross 163.45. Confirm with `CA-01`, add `sbi-tt-rates.csv` as the rate file, give 31.2 and 25 for the credit, and run: the figures are the schedule's, US ₹13,261.18, GB ₹8,420.00 and a credit of ₹3,315.09.
- **A CA's sign-off on a rule:** on an F&O run, follow "Review and confirm them" to the Rules page, which opens on PNL-FIFO. Sign off: try a name as the reference (refused), then `CA-01`, tick, Confirm sign-off. Back on the run: "The firm's sign-offs changed after this run". Run again: the new run's F&O figures say CA confirmed, the evidence drawer names CA-01, and the working paper's rule table says who confirmed it and when. On the Rules page, Withdraw, then run the case again: the first run comes back, exactly as it was.
- **Reject instead of Accept** on the F&O duplicate: both rows count, and a new E13 appears for the position that is now left open. The figures change in the new run; the old run keeps its own.
