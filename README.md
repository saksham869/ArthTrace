# ArthTrace

ArthTrace reconciles a trader's broker files and AIS into a source-linked ITR-3 working paper for CA firms. Every figure walks back to the file and row it came from, and every run ends in a manifest hash that anyone can recompute.

This repository holds the engine, the service API around it and the screens. On a CA firm's computer they run as one program, `arthtrace`, that listens on that computer only, answers only its own pages, and keeps every case in its own data folder: a website open in the same browser can neither reach it by a name of its own, change anything from its page, nor show it inside its own page. On first start it asks once for the firm's reference, which every case is filed under, and offers a sample case of made-up files, run by the engine, to look at first. Its Settings page makes a backup of the data folder, one zip with each file's SHA-256, which restores on another computer without changing anything already there. A case's own page deletes it, with its files and every run made of it, once its client reference is typed; a file another program holds open, such as a working paper open in Excel, stops the delete before anything goes.

## Layout

| Path | What it is |
|---|---|
| `engine/` | `arth_engine`: a pure Python library (no network, no database, no clock in its results) and the `arth` command. The kernel (runner, manifest, evidence, decisions) never imports a pack; `arth_engine/packs/` holds each workflow's adapters, reference data, checks, rules and working paper: ITR-3 for an F&O trader; Schedule FSI for dividends from abroad (`arth run CASE --pack fsi_dividends`, tested on made-up files only so far), where a dividend given in two files is counted once (exception E4), with the credit for tax withheld abroad; the funds ledger (`arth run CASE --pack funds_ledger`), a broker's record of a client's money, built on the layout of a real Groww statement; and the funds ledger against the bank (`--pack ledger_bank`), the first workflow that pairs two sources, with the kernel's matcher; and a payment gateway's settlements against the bank (`--pack settlement_bank`), the first workflow of Banking and Settlement, which pairs each settlement with its bank line by its UTR and then by its amount; and a company's approved payments against its bank's payment report (`--pack payment_execution`), the first workflow of Payment Assurance, which checks each payment the bank made against its approval; and the AIS's sales of securities against the tradebooks (`--pack ais_trades`), which finds every sale the tax department records in the client's trades; and the tax deducted at source that Form 26AS shows, against the bank (`--pack tds_bank`), which reads Form 26AS's own text download or saved web page as downloaded, checks each line's status of booking and finds each payment of interest or a dividend in the client's bank statement. The kernel reads PDF statements by page and line (`kernel/pdf.py`), including headers printed over two lines and values that wrap onto the next line, and Excel workbooks by sheet and row as Excel shows each cell (`kernel/xlsx.py`); ArthTrace's own templates read the same from a CSV file or a workbook (`kernel/templates.py`), and a bank's own download in a layout a CA has mapped (`kernel/maps.py`). `arth layout` shows a file in a layout it does not read yet as its column titles and the kind of each value, never a value (`kernel/layout.py`) |
| `testpack/` | `make_pack.py`: writes Zerodha-style tradebooks on real NSE prices, a clean case and a seeded case with planted problems. `market/` holds the NSE rows it uses. `fsi_samples.py` and `pdf_samples.py` hold made-up dividend files: a schedule as a CSV file and as an Excel workbook, SBI rates and PDF statements. `ledger_samples.py` writes made-up funds ledgers in Groww's layout, and `bank_samples.py` a made-up bank statement for the same year; `settlement_samples.py` writes a made-up payment gateway's settlement report and the bank statement it pays into, as a CSV file and as Excel workbooks, `payment_samples.py` a made-up company's approved payments and its bank's payment report, and a made-up bank's own download and PDF statement; `ais_samples.py` a made-up client's AIS sales of securities for the seeded case's tradebooks, in the template, as a workbook and as an AIS-style download with its map; `tds_samples.py` a made-up client's Form 26AS lines of tax deducted and bank statement, in the templates, as a workbook, as a Form 26AS-style download with its map, and as Form 26AS's text download and saved web page (`xlsx_writer.py` and `xls_writer.py` write workbooks byte by byte, the way Excel saves them, `pdf_writer.py` PDFs, and `zip_writer.py` zips, locked with a password when a test needs one) |
| `service/` | `arth_service`: a small FastAPI service around `run()` for the demo screens (see `service/README.md`) |
| `web/` | The web app: a case from consent to the evidence pack, on the service API (see `web/README.md`; a two-minute walkthrough in `web/DEMO.md`) |
| `packaging/` | The Windows zip a CA firm unzips and starts: a standalone Python with ArthTrace and the screens, built and started on Windows by CI, and kept for good on a release page for each version, such as `v0.1` (see `packaging/README.md`) |
| `site/` | The public website, live at https://arthtrace.pages.dev: a page in `site/public` that tells ArthTrace as a scroll story in particles, then the four layers, a map of the engine, market figures with their sources and a real run, and a page that walks a CA through a case in twelve steps on screenshots of the real program, with its security headers; Cloudflare Pages publishes it from `main` once its check passes (see `site/README.md`) |
| `demo.sh` | Makes the test files and starts ArthTrace as one program for the demo (`arthtrace`: the screens and the service on one address) |

## Rules

1. Real client files never enter this repository, its issues or CI logs. Keep them outside the repo folder, for example in `~/arth-private/`, on an encrypted disk.
2. Numbers are exact decimals, and nothing is calculated with a float. A CSV or PDF number is read from its text, and anything but a plain decimal is refused. An Excel workbook keeps numbers in binary, so a workbook's number is read as Excel shows it: exactly as typed when it has up to 15 significant digits (Excel's precision), and rounded to 15 when binary arithmetic left more (0.1 + 0.2 is stored as 0.30000000000000004 and read as 0.3).
3. Unknown file layouts are refused, never guessed. A layout a CA of the firm has mapped is read by that map, exactly, and each run records the version of the map that read each file. A scanned PDF, with no text, is read only through a reading that OCR made once and the case keeps, and its figures raise an exception for a CA to check. A password-protected PDF is read only from a copy unlocked with its password, and the password is never kept. A workbook locked with a password, or saved in an older format (.xls), is refused with how to save a copy ArthTrace reads.
4. The same files, rules and engine always give the same manifest hash.
5. The NSE rows in `testpack/market/` belong to NSE and are here only as test input. Raw NSE downloads stay outside the repo.
6. The CA decides. Every exception stays visible, and a CA's decision is an input that starts a new run: rejecting an exception reverses what the engine did with it, such as a duplicate it set aside. Figures from a rule say "awaiting CA confirmation" until a CA of the firm signs off that rule version.
7. The engine never stores a name or PAN. A case carries a client reference. A file's holder details (its PAN, name or account) are read only to check that every file in a case is one person's, and a run keeps where each is printed, never the value.

## Week 1 check

You need Python 3.12 and uv.

```bash
cd engine
uv sync
uv run python ../testpack/make_pack.py --out ../testpack/out
uv run arth run ../testpack/out/clean --out ../runs/clean-a
uv run arth run ../testpack/out/clean --out ../runs/clean-b
uv run arth verify ../testpack/out/clean ../runs/clean-a
uv run arth run ../testpack/out/seeded --out ../runs/seeded
uv run pytest -q
```

Week 1 is done when both clean runs print the same manifest hash, `verify` says the run was reproduced, and the seeded run raises one E4 for the planted duplicate row.

Every trade in the test pack is at a real NSE price for its day, and `testpack/README.md` lists what the real data showed, including two things week 2 has to handle: NSE moving a live contract's expiry date, and HDFC Bank's 1:1 bonus.

To walk a trade back to its source row, take any `id` from `runs/clean-a/trades.jsonl`:

```bash
uv run arth show ../runs/clean-a <first 12 characters of the id>
```

Without uv: run `python3.12 -m venv .venv`, activate it, run `pip install -e . pytest`, then drop `uv run` from the commands above.

## What a run computes

- **Realised profit and loss, first in, first out, before charges.** F&O is non-speculative business income; equity bought and sold the same day is speculative; delivery equity is capital gains, short or long term (held more than 12 months). Charges arrive with the contract notes.
- **ICAI turnover on two bases**, without option premium: the trade basis adds the absolute P&L of each closing trade, and the contract basis nets each contract first. The CA firm picks one.
- **Positions still open** at the end raise E13 (Info). A sale with no purchase in the files, such as shares bought in an earlier year, is listed with its cost unknown, never guessed.
- `runs/.../pnl.json` holds every closed quantity with the two trades it pairs, so each figure walks back to its rows.
- **`runs/.../working_paper.xlsx`**, the CA's working paper. Tabs: Cover, BP, CG, OS, Exceptions, Matches, Closing trades, Contracts, Trades, Contract notes, Ledger, AIS and Sources. Every BP and CG figure is a live formula (SUM, SUMIFS, IF and ROUND only) over the record tabs; every match names its two trades, and every trade names its file and row. Values from rules no CA has confirmed are labelled "awaiting CA confirmation".
- **Every push is tested on Linux and on Windows.** GitHub runs the engine, the formula check in LibreOffice, Tesseract reading the test pack's scan, the service and the web on Linux, and the engine's and the service's tests again on Windows, where most CA firms work, with Tesseract installed there as a firm installs it, off the PATH, reading the same scan: the same files must give the same run ID on every machine, and the golden tests pin it. The Windows job passed on its first run and is required like the others. `.gitattributes` keeps every text file's line endings as LF on every checkout, and the engine writes its outputs as bytes, never in a machine's own line endings.
- **The formula check.** After writing the workbook, `arth run` has LibreOffice recalculate a copy and requires every schedule figure to equal the engine's value to the paisa; a mismatch fails the run. Without LibreOffice the check is skipped and says so. ArthTrace takes the LibreOffice that `ARTH_LIBREOFFICE` names, else `soffice` or `libreoffice` on the PATH, else where its installer puts it: `/Applications/LibreOffice.app` on a Mac, `Program Files\LibreOffice\program` on Windows, whose installer leaves the PATH alone. On a Mac: `brew install --cask libreoffice`; on Windows, the installer from [libreoffice.org](https://www.libreoffice.org/download/download/). Settings on the screens says whether working papers are checked on that computer, by which LibreOffice, and how to install it if not.

The test pack's `expected.json` carries the P&L and turnover worked out by `make_pack.py` from its own round trips, never by the engine, and the tests require the engine to match them to the paisa.

## The foreign tax credit, and what the CA decides

A dividends run also works out the credit for tax withheld abroad (rule FTC): rule 128 of the Income-tax Rules 1962 and Form 67 up to tax year 2025-26, rule 76 of the Income-tax Rules 2026 and Form 44 from 2026-27. Each dividend's tax is converted at SBI's TT buying rate for the last day of the month before it was withheld, and capped at the treaty rate: tax above it gets no credit and raises E14. For each country, the credit is the lower of the creditable tax and the Indian tax on the same income. The working paper's Credit and Withheld tabs show it as formulas, and the Cover says when the form is due (and, for Form 44, whether these dividends alone reach the Rs 1,00,000 at which an accountant verifies it).

Two figures are the CA's, not the engine's: the rate of Indian tax on the income (an average or a marginal rate, with surcharge and cess) and each country's treaty rate. They are CA inputs, given under `ca_inputs` in `case.json` (`{"indian_tax_rate": "31.2", "treaty_rate.US": "25"}`) or in the web app. The kernel checks each one before a run and records it in the manifest, beside the CA's decisions, so a changed input makes a new run. Without them the credit waits, and E14 says which input to give. Manifest format 0.4 adds them.

## A CA's sign-off on the rules

Every rule the engine applies has an id, a version, its basis in words (the law, standard or method it follows), its parameters and the SHA-256 of those parameters (`engine/arth_engine/kernel/rules.py`). Each workflow lists the rule versions it can apply, its rule catalogue, so a CA can review all of them before any is used on a client.

A CA signs off one rule version by its id, version and parameter hash, with the CA's reference (a membership number or the firm's own reference, never a name) and the day. A sign-off is an input, like a decision: the run records it on that rule in the manifest (format 0.5), in the workflow's own files and in the working paper's rule table ("yes, by CA-01 on 2026-12-22"), so the run hash changes and figures from that rule stop saying "awaiting CA confirmation". The figures themselves do not change. A sign-off never stretches to other parameters: when the engine changes a rule's parameters, that is a new version, and it waits for a sign-off of its own. One version of a rule can hold different parameters for different years (FX-SBI-TT under rule 115 and under rule 206), which is why the hash, not the version alone, is what a CA confirms.

In a case folder, sign-offs go under `rule_confirmations` in `case.json` (`[{"rule_id": "PNL-FIFO", "version": "0.1.0", "params_sha256": "…", "confirmed_by": "CA-01", "confirmed_on": "2026-12-22"}]`). In the service and the web app, a CA of the firm signs off a rule version once, on the Rules page, and each of the firm's cases records it from its next run; a run made before keeps what it had.

## One holder per case

Every run checks that the files that name their holder name the same one (HOLDER-MATCH, in `engine/arth_engine/kernel/holders.py`), on every workflow. An adapter whose files print a holder reads what they print: the Groww ledger its client's PAN, name and codes, the bank template its optional `account_holder` and `account_number` columns, the sample dividend statement its account. The check compares them across the case's files:

- A tax id (a PAN) from one issuer that differs tells two holders apart, whatever else agrees. An account printed in full and equal on two files links them; accounts that differ are no conflict, because one holder can have several.
- Names are compared without case, punctuation, word order or honorifics. Equal names link files that no PAN tells apart. Names that could be one person's, such as an initial for a first name, link nothing: the CA confirms. Names that cannot be one person's tell two holders apart, unless a PAN or an account links the files.

E17 (high) says the files name different holders and points at the lines that differ: the engine cannot tell which is the client's, so the CA removes the other person's files or records a decision. E18 (medium) says the files may name one holder in a way a CA must confirm. The manifest (format 0.6) records where each file names its holder, by page and line, the holders the files make and how each pair compares, never a value. The working paper's Cover says what the check found, and its Sources tab lists the places. A record still keeps its own columns as printed: a real Groww statement's settlement numbers begin with the client's code.

```bash
python3 testpack/bank_samples.py
cd engine && uv run arth run ../testpack/out/bank --pack ledger_bank --out ../runs/recon
```

Swap `bank.csv` for `bank-named.csv` in that case to see the ledger and the bank statement linked by name, or for `bank-other-holder.csv` to see E17.

## The funds ledger

A funds ledger is the broker's record of a client's money: every deposit, withdrawal and settlement bill, with the balance after each. `arth run CASE --pack funds_ledger` reads one statement per case, today Groww's "Statement of accounts of funds" PDF. Every entry keeps its page and line. LEDGER-BALANCE checks that each balance follows from the one before it (the balance before, plus the credit, less the debit), and raises E3 where one does not. LEDGER-TOTALS gives the opening balance, deposits, withdrawals, settlement bills, other entries and the closing balance; a type of entry the adapter has not seen yet is totalled as "other" with its code, for the CA to classify, never guessed. Settlement bills are cash, not profit: profit needs the trades. The working paper's figures are formulas over every entry, and each entry shows the balance printed, the balance its entries give and the difference. The client's name, PAN and codes printed above the table are never read.

```bash
python3 testpack/ledger_samples.py
cd engine && uv run arth run ../testpack/out/ledger --pack funds_ledger --out ../runs/ledger
```

The layout was taken from a real statement its owner shared, read outside the repository; the samples copy its layout with made-up values.

## The ledger against the bank

`arth run CASE --pack ledger_bank` reads a funds ledger and the bank statements of the accounts its money moves through, today in ArthTrace's bank statement template (`date,value_date,narration,reference,currency,debit,credit,balance`, oldest first), as a CSV file or an Excel workbook, or a bank's own download or PDF statement in a layout the firm has mapped (below). Both statements' running balances are checked line by line (E3). Then each deposit pairs with a bank debit and each withdrawal with a bank credit, of the same amount, within three days. The kernel's matcher (`kernel/match.py`) does the pairing in the new matching stage, and never guesses: a deposit or withdrawal with no bank line raises E15, and one that could pair more than one way raises E16 for the CA. Bank lines that pair with nothing, such as salary and rent, raise nothing and are listed. The working paper shows every pairing with both lines, each at its place in its own statement.

```bash
python3 testpack/bank_samples.py
cd engine && uv run arth run ../testpack/out/bank --pack ledger_bank --out ../runs/recon
```

`bank-problems.csv`, in its own case, has a payout missing from the bank (E15) and a deposit that two bank debits fit (E16).

## Settlements against the bank

`arth run CASE --pack settlement_bank` is the first workflow of Banking and Settlement, the module for settlement verification and payment-to-bank matching (Payment Assurance, verifying an approved payment against what the bank executed, is another module). It reads a payment gateway's settlement report in ArthTrace's settlement report template (`type,entity_id,order_id,created_on,currency,amount,fee,tax,debit,credit,settlement_id,settlement_utr,settled_on`), as a CSV file or an Excel workbook, and the bank statement of the account the gateway pays into, in the bank template or a layout the firm has mapped. Each line is a payment, refund, chargeback or adjustment: its amount, the gateway's fee without tax, the tax on that fee, and what it gave its settlement (credit) or took from it (debit). The template is ArthTrace's own, so any gateway's report can be put into it, and a gateway's own report is read through a map a CA of the firm makes once (Statement maps, below). The workflow only reads: it moves no money and changes nothing at the gateway or the bank, and its consent purpose is `payment_reconciliation`, not a tax working paper.

The checks: a line whose credit or debit does not follow from its amount, fee and tax raises E20; a settlement whose lines disagree on its UTR or date raises E21 and is not matched; a payment taken more than seven days before the report ends and not settled raises E23. Then each settlement pairs with one bank line. First by reference: the kernel's matcher has a new pass for references both sides print, so a bank line that prints the settlement's UTR, in its reference or anywhere in its narration, pairs with it whatever the amounts, and a difference raises E22, credited short or over. Settlements left pair with the one bank line of their exact net within three days. A settlement with no bank line raises E15, and one that could pair more than one way E16. The working paper shows how the money flowed, from payments through fees, tax, refunds, chargebacks and adjustments to the net settled, and every settlement with its lines and its bank line, all as formulas.

```bash
python3 testpack/settlement_samples.py
cd engine && uv run arth run ../testpack/out/settlements --pack settlement_bank --out ../runs/settlements
```

`settlements-problems`, in its own case, has one problem of each kind: E20, E21, E22, E15, E16 and E23. The service ships it as the workflow's sample case.

## Approved payments against the bank

`arth run CASE --pack payment_execution` is the first workflow of Payment Assurance: a company's payment intent and approvals verified against what its bank executed. It reads the company's approved payments in ArthTrace's approved payments template (`payment_id,batch_id,beneficiary,beneficiary_account,beneficiary_bank_code,source_account,currency,amount,pay_from,pay_until,prepared_by,approved_by,approved_on`) and the bank's report of the payments it made in the bank payment report template (`payment_id,bank_reference,debit_account,beneficiary,beneficiary_account,beneficiary_bank_code,currency,amount,executed_on,status,reason`), each as a CSV file or an Excel workbook, one or more of each per case. A bank line is paid, rejected (no money left) or returned (it left and came back). Accounts are read as letters and digits, so `5010 0000 0101` and `501000000101` are one account, and an account with hidden digits is refused: a few digits cannot show where the money went. The templates are ArthTrace's own; a company's own ERP export and its bank's own report are read through maps a CA of the firm makes once (Statement maps, below). The workflow only reads: it checks what happened from the files and holds, stops or changes no payment, so it is not a control at the bank. Its consent purpose is `payment_assurance`.

A payment approved by the person who prepared it raises E24. Each line of the bank's report then pairs with the approved payment whose payment id it gives back. A paid line with no payment id the list approved, such as a payment made from the bank's portal, pairs with the one approved payment, not yet paid by its id, to the same account and bank code, of exactly its amount, on a day its approval covers: the kernel's matcher now takes a span of dates on one side, so with a window of 0 days a bank line pairs only on a day the approval covers. Each paid line is checked against its approval: another account or bank code paid raises E26, another amount E27, another of the company's accounts paid from E32, a payment made before it was approved E31, and one made after its approval but outside its window E30. A payment paid more than once raises E28, an approved payment with no paid line once its window has closed E29 (with the bank's reason for a rejection or a return), a paid line no approval covers E25 (naming the approval it may repeat, when a payment already paid fits it), and a pairing that could go more than one way E16. The working paper shows how the approved total became what the bank paid, every approval with its paid amount and every bank line, all as formulas.

```bash
python3 testpack/payment_samples.py
cd engine && uv run arth run ../testpack/out/payments --pack payment_execution --out ../runs/payments
```

`payments-problems`, in its own case, has one problem of each kind: E24 to E32 and E16. The service ships it as the workflow's sample case.

## The AIS against the tradebooks

`arth run CASE --pack ais_trades` checks the client's AIS, the Annual Information Statement in which the Income Tax Department lists what it has been told about the year, against the client's tradebooks. It reads the tradebooks as the ITR-3 workflow does, and the AIS's sales of securities: in ArthTrace's AIS sales template (`sold_on,isin,security,security_class,quantity,sale_consideration,cost_of_acquisition,information_code,reported_by`) as a CSV file or an Excel workbook, or the AIS's own download through a map a CA of the firm makes once (Statement maps, below). The department publishes no layout for that download, so ArthTrace ships no guess at one: the map is made on a real file. An ISIN is checked with its check digit, and a quantity may have decimals, since a mutual fund's units come in parts.

A share bought and sold on the same day never leaves the demat account, so the AIS, whose sales come from depositories and the registrars of mutual funds, lists only what was delivered out of it. The engine finds those delivery sales in the tradebooks as PNL-FIFO does, per ISIN and day, and pairs each AIS sale with the one of its ISIN and exactly its quantity within five days, since a depository records a sale when the shares leave the account, a day or more after the trade (MATCH-AIS-TRADES). A sale the AIS records that no tradebook shows raises E33: the shares may have been sold through another broker or from another demat account, or the AIS may be wrong, which the client can tell the department through its feedback; a mutual fund's units (an ISIN that starts INF) bought from the fund itself are never in a tradebook, so their sale is raised at medium severity. A delivery sale the AIS does not list raises E34, at low severity, and a pairing that could go more than one way E16. Values never decide a pairing: the department's handbook says the AIS's sale value is an estimate at the best price it has, such as the day's close, so the difference from what the trades sold for is shown beside each pair, never raised (AIS-TRADES-TOTALS). The ITR-3 run is unchanged by it, and a duplicate row in a tradebook is set aside as the ITR-3 run sets it aside (E4).

```bash
python3 testpack/make_pack.py --out testpack/out
python3 testpack/ais_samples.py
cd engine && uv run arth run ../testpack/out/ais --pack ais_trades --out ../runs/ais
```

`testpack/out/ais` holds the seeded case's tradebooks and a made-up client's AIS sales: four of the year's five delivery sales, each dated the next trading day and valued at its trade day's NSE close, a sale of TCS shares through a broker whose tradebook the case does not have (E33), a sale of a made-up fund's units (E33, medium), and the INFY delivery sale of 25 February 2026 left out (E34). The service ships it as the workflow's sample case.

## Tax deducted against the bank

`arth run CASE --pack tds_bank` checks the tax deducted at source that Form 26AS shows for the client against the client's bank statements. Form 26AS is the department's annual tax statement on TRACES (Form No. 168 from Tax Year 2026-27, under the Income-tax Act, 2025), and the AIS repeats its lines of tax deducted in its part on TDS and TCS. Through the e-filing portal a taxpayer views the statement on TRACES as a web page or downloads it as a text file, and the department publishes no layout for either. The workflow reads both as downloaded (`tds/adapters/download.py`): the text file, its columns split at `^`, or the web page saved from the browser. It finds Part I, the details of tax deducted at source, by the titles its tables print, never by fixed positions: each deductor's row (Name of Deductor, TAN of Deductor and its totals), then the lines under it (Section, Transaction Date, Status of Booking, Date of Booking, Remarks, Amount Paid / Credited, Tax Deducted, TDS Deposited); every other part, such as PART-II for 15G/15H or PART-VI for TCS, is passed over. Each deductor's lines must add up to the totals Form 26AS prints above them, or the file is refused at the deductor's row, since a line could have been missed. The reader is built from public descriptions of the statement and tested on made-up files only, so a real download is checked once with `arth layout` (below). It also reads ArthTrace's tax deducted template (`deductor,tan,section,transaction_date,booking_status,booking_date,amount_paid,tax_deducted,tds_deposited,remarks`) as a CSV file or an Excel workbook, for lines copied from the statement with the deductor's name and TAN on every line, or a download whose rows each name the deductor through a map a CA of the firm makes once (Statement maps, below). A TAN must have four letters, five digits and a letter. The status of booking is F, U, P or O as Form 26AS prints it, or empty, since the AIS's lines give none. The bank statements are read as the ledger against the bank reads them.

The department's FAQ says that the tax credit claimed in the return is restricted to the amount Form 26AS reflects, so stage 4 raises each line Form 26AS does not mark final (TDS-CREDIT, E35): unmatched (U: the deductor has not deposited the tax, or gave wrong details of the payment) and overbooked (O: the payment matched, but the deductor's statement claims more against it than was deposited) at high severity, and provisional (P: a government deductor's statement, final once its Pay and Accounts Officer verifies the payment) at medium. Interest and dividends reach the client's bank net of the tax, so MATCH-TDS-BANK pairs each line of a section for interest or dividends with the one bank credit of exactly its amount paid less its tax deducted, within three days of its date of payment or credit. Those sections are 193, 194A and 194 under the Income-tax Act, 1961, and, under the Income-tax Act, 2025, the section codes Form No. 140 lists (1019 to 1022 for interest, 1029 for dividend) or their references (393(1) [Table: Sl. No. 5] and Sl. No. 7). A line with no bank credit raises E36: the interest may have been added to the deposit itself, as a cumulative deposit's is, or accrued and not yet paid, or paid into an account whose statement the case does not have. A pairing that could go more than one way raises E16, and the CA decides from the bank's narration. Lines of any other section, such as salary, reach the bank net of other deductions too, so they are listed and not compared. TDS-BANK-TOTALS adds up the amount paid, the tax deducted and the TDS deposited by status of booking, by kind of income and by deductor, as the return's schedules of tax deducted list them by TAN, and the tax Form 26AS does not show as deposited. The working paper shows every line, every deductor and every bank line, with formulas.

```bash
python3 testpack/tds_samples.py
cd engine && uv run arth run ../testpack/out/tds --pack tds_bank --out ../runs/tds
```

`testpack/out/tds` holds a made-up client's Form 26AS lines for FY 2025-26 and bank statement for the year: a made-up employer's salary each quarter, not compared, a made-up bank's interest on a deposit each quarter, credited net of the tax, and the planted problems: interest accrued on a cumulative deposit with no bank credit (E36), a dividend whose tax Form 26AS marks unmatched and shows none of as deposited (E35, high), interest on bonds marked overbooked (E35, high), a government body's interest marked provisional (E35, medium), and two dividends of the same net paid a day apart (E16). The service ships it as the workflow's sample case.

`testpack/out/tds-download` holds the same statement as Form 26AS's text download and as its saved web page, laid out from public descriptions (made up, like every value in it), with the bank statement. The run on the text download gives the template's lines, figures and findings exactly, and each line cites its own row of the text file:

```bash
cd engine && uv run arth run ../testpack/out/tds-download --pack tds_bank --out ../runs/tds-download
```

## Excel workbooks

ArthTrace's templates (the bank statement and the dividend schedule) can be kept in Excel and uploaded as `.xlsx`, or as an Excel 97-2003 `.xls` file, with the same columns as the CSV; so can a bank's or a broker's own download a CA has mapped. `kernel/xlsx.py` reads an `.xlsx` workbook itself, without Excel and without running anything in it. `kernel/xls.py` has xlrd, an open-source reader of the older binary format, take an `.xls` file apart, then reads each cell by the same rules. Either way, every cell becomes text the way Excel shows it in its formula bar:

| In the cell | Read as |
|---|---|
| Text | As stored |
| A number | As typed, when it has up to 15 significant digits; to 15 digits, as Excel shows it, when binary arithmetic left more. 2,350.40 is read 2350.4: a number format changes how Excel shows a number, not the number |
| A date | `2025-04-01`, whatever date format the cell shows, in Excel's 1900 and 1904 date systems; with its time when it has one |
| A formula | The result Excel saved with it |

Reading the workbook is more exact than exporting a CSV from it. Excel's own CSV export writes what each cell shows rather than what it holds: an amount as rounded on screen, a date in the computer's date order (04/01/2025 is 1 April or 4 January), a long number as 1.23E+15.

A template workbook holds its rows on one sheet, with the header in row 1, so a line's place is its row, as in a CSV. Refused, each with what to do: a second sheet that holds cells (it could hold lines meant for the run), a hidden sheet, a formula with no saved result (a program wrote the file without calculating it: open it in Excel or LibreOffice and save it), a number that falls exactly halfway at the 15th digit, a date Excel's calendar does not have, a workbook locked with a password, `.xlsb` and `.ods` files, a web page saved under a spreadsheet's name (a map reads it, below), and an Excel 2003 XML file saved that way. So is any workbook over 20 MB, over 2,000,000 cells, or with a part that declares a document type, the way entity tricks hide in XML.

Some banks' "Excel" download is a web page saved under an `.xls` name, which Excel opens after warning that the file's format and its name do not match. A map reads it as it reads a workbook (`kernel/webpage.py`). Each table row is a row, and each cell a column from A; a cell spanning columns or rows keeps its text in the first, as a merged cell does. Text between tables, such as the bank's name in a heading, is a row of its own. Rows are numbered down the page, empty ones counted, so a line keeps its number in the panel that teaches a map, in a tried map and in its evidence. Scripts, styles and comments are never read, and nothing on the page is run or fetched. The text is read in the encoding the page names, UTF-8 or Windows-1252, or as UTF-8 (else Windows-1252) when it names none; a page in another encoding is refused, as is one past Excel's limits. ArthTrace's own templates are never web pages.

```bash
python3 testpack/bank_samples.py
```

writes `bank.xlsx` next to `bank.csv` in `testpack/out/bank`: the same statement as a CA might keep it, with date cells, empty cells for no debit or credit, and each balance a formula on the one above. Put `bank.xlsx` in place of `bank.csv` in that folder's `case.json`, and `arth run` gives the same lines, pairings and figures; `bank.xls`, the same statement as an Excel 97-2003 workbook, does too. `fsi_samples.py` writes the dividend schedule as `dividends.xlsx` and `dividends.xls` the same way, and the mapped downloads come as `.xls` files as well.

## Statement maps

A bank's own download or PDF statement, a list of dividends such as a broker's report or a firm's own register, a company's approved payments as its ERP exports them and its bank's report of the payments it made, a payment gateway's settlement report as its dashboard exports it, the AIS's download of a client's sales of securities, or a download of Form 26AS's tax deducted whose rows each name the deductor, in a layout no adapter reads, can be read once a CA of the firm maps it: a JSON file that names the header row the bank prints, the column holding each field, and how the bank writes dates and numbers (`kernel/maps.py`). Nothing is guessed. The file must print that header exactly, spaces and capitals aside, and a row that does not fit is refused at its row, naming the bank's own column. A map never changes: a changed map is a new version. Each run records every map that read one of its files, with its hash and the CA who confirmed it, so a new version gives a new run and earlier runs stay as they were.

```json
{
  "format": "arthtrace.statement_map/v1",
  "id": "example-bank-savings", "version": 1, "kind": "bank.statement",
  "title": "Example Bank (made up): savings account download", "currency": "INR",
  "header": ["Txn Date", "Value Date", "Description", "Ref No./Cheque No.", "Debit", "Credit", "Balance"],
  "columns": {"date": "Txn Date", "value_date": "Value Date", "narration": "Description",
              "reference": "Ref No./Cheque No.", "debit": "Debit", "credit": "Credit", "balance": "Balance"},
  "dates": "DD/MM/YYYY", "numbers": "1,23,456.78", "order": "oldest first",
  "end": ["Statement Summary"], "balance_marks": {"Cr": "plus", "Dr": "minus"},
  "confirmed_by": "CA-01", "confirmed_on": "2026-12-23"
}
```

| Part | What it says |
|---|---|
| `header` | The column titles the bank prints, in order, within the file's first 30 rows. The rows above it, such as the bank's name, the account and the period, are not read. In a PDF, the header may take two lines and be printed on any page: a page that prints it again starts its lines under it, and a page that does not goes on under the columns before, so no line is left unread |
| `columns` | The column for each field: `date`, `narration` and `balance` always; `value_date` and `reference` where printed; `debit` and `credit`, or `amount` and a `side` column whose markers `sides` gives, such as `{"DR": "debit", "CR": "credit"}`. A dividend list's map names `pay_date`, `payer`, `isin`, `country`, `gross` and `tax_withheld`, and `currency` where the file prints it. A list of approved payments names `payment_id`, `beneficiary`, `beneficiary_account`, `beneficiary_bank_code`, `amount`, `pay_from`, `approved_by` and `approved_on`, and `batch_id`, `source_account`, `pay_until`, `prepared_by` and `currency` where the file has them; a bank's payment report names `beneficiary_account`, `beneficiary_bank_code`, `amount` and `executed_on`, and `payment_id`, `bank_reference`, `debit_account`, `beneficiary`, `status`, `reason` and `currency` where printed. A settlement report names `entity_id`, `created_on`, `amount`, `fee`, `settlement_id` and `settled_on`; what each line gave its settlement or took from it, as `debit` and `credit`, or one `net` column written below zero for what a line took; and `type`, `order_id`, `tax`, `settlement_utr` and `currency` where printed. Its amounts, fees and taxes are zero or more, as in the template, and a gateway whose fee includes its tax maps no tax column. A map of the AIS's sales names `sold_on`, `isin`, `quantity` and `sale_consideration`, and `security`, `security_class`, `cost_of_acquisition`, `information_code` and `reported_by` where printed. A map of Form 26AS's tax deducted names `deductor`, `tan`, `section`, `transaction_date`, `amount_paid` and `tax_deducted`, and `booking_status`, `booking_date`, `tds_deposited` and `remarks` where printed |
| `dates` | One of DD/MM/YYYY, DD-MM-YYYY, DD.MM.YYYY, DD/MM/YY, DD-MM-YY, DD-MMM-YYYY, DD-MMM-YY, DD MMM YYYY, YYYY-MM-DD and MM/DD/YYYY. YY is read as 20YY, and a workbook's date cells read as dates whatever the format |
| `numbers` | 1,23,456.78, 123,456.78 or 123456.78. Commas must sit where that grouping puts them, so 1,234,567.00 is refused under 1,23,456.78. A number without commas reads in every style |
| `order` | `oldest first` or `newest first`, for a bank statement. A dividend list's map has none, nor has a payment file's, a settlement report's, the AIS's sales' or Form 26AS's |
| `currency` | A bank statement's: the account's currency. A dividend list's, a payment file's or a settlement report's: the one currency every dividend, payment or line is in, given only when the file prints no currency column. A map of the AIS's sales or of Form 26AS gives `INR` or none: both give rupees |
| `end` | The texts that start the rows after the lines, such as Statement Summary; without one, every row under the header must be a line |
| `balance_marks` | The letters printed after a balance, and their sign |
| `form` | `pdf` for a PDF's map. A map without one reads a CSV file, an Excel workbook or a web page saved as one, so a download's map never reads a PDF printing the same titles, nor a PDF's map a download |
| `skip` | The texts that start the lines to pass over, such as a page footer, Opening Balance or Balance carried forward. A tried map lists each line it passed over; any other line that does not fit is refused at its place |
| `types`, `tax_sign` | A dividend report that lists each dividend's tax on a row of its own, as some brokers' activity reports do: the map names an `amount` and a `type` column in place of `gross` and `tax_withheld`; `types` gives each marker in the type column its meaning (`dividend`, `tax`, or `other` to pass over), and `tax_sign` says whether a tax row prints the tax as a negative amount (`minus`) or a positive one (`plus`). Each tax row pairs with the one dividend of the same date, ISIN and currency, and the dividend records the row that gave its tax, which its evidence shows beside the dividend's own row; a dividend with no tax row had none withheld. A tax with no dividend or with two, a second tax for one dividend, a tax larger than its dividend and a tax of the other sign (a refund or a reversal) are each refused at their row. A bank's payment report with a status column names in `types` what each of its markers means: `paid`, `rejected` or `returned`, with `paid` among them, and a marker the map does not name is refused at its row; a report without a status column has no `types`, and every line is paid. A settlement report's type column works the same way: `payment`, `refund`, `chargeback` or `adjustment`, with `payment` among them; without one, every line is a payment. A map of the AIS's sales has no `types`: every row is a sale. Nor has a map of Form 26AS: its status of booking is F, U, P or O as printed |
| `wraps` | A PDF map's columns whose values may wrap onto the lines below, such as a long description. A line with text in those columns alone joins the row above it, and the field reads as one line. Only text may wrap: a statement's narration and reference, a dividend's payer, a payment's beneficiary and a bank's reason, an AIS sale's security and who reported it, and a line of tax deducted's deductor and remarks; nothing in a settlement report |
| `confirmed_by`, `confirmed_on` | The CA's reference, never a name, and the day. Outside the hash, which covers how the map reads. `form`, `skip`, `wraps`, `types` and `tax_sign` enter the hash only when a map gives them, so the maps written before them keep their hashes |

Try a map on a file before anyone confirms it: `uv run arth map check example-bank.csv example-bank.map.json` prints the lines it reads and whether their balances follow (for a dividend list, the gross and tax by currency), or why it does not fit, or the first row it refuses. A case lists its maps in `case.json`, as `"maps": ["example-bank.map.json"]`, beside the files.

```bash
python3 testpack/bank_samples.py
cd engine && uv run arth run ../testpack/out/bank-mapped --pack ledger_bank --out ../runs/recon-mapped
```

```bash
python3 testpack/fsi_samples.py
cd engine && uv run arth run ../testpack/out/fsi-mapped --pack fsi_dividends --out ../runs/fsi-mapped
```

`testpack/out/fsi-mapped` holds the report of Example Broker (a broker made up for the test pack, layout and all), its map and SBI's rates. The run gives the dividend schedule's figures exactly: US ₹13,261.18, GB ₹8,420.00 and a credit of ₹3,315.09. A report that lists the tax on a row of its own, as some brokers' activity reports do, reads through a map with an amount and a type column (`types` and `tax_sign`, above), and each dividend's evidence shows the row that gave its tax beside its own row.

```bash
python3 testpack/payment_samples.py
cd engine && uv run arth run ../testpack/out/payments-mapped --pack payment_execution --out ../runs/payments-mapped
```

`testpack/out/payments-mapped` holds the approved payment runs as Example ERP exports them and Example Bank's bulk payment status report (both made up for the test pack, layouts and all), with a map for each. The run gives the template case's figures exactly. An ERP that does not export who prepared each payment, or the account each is paid from, is mapped without those columns: the tried map says so, and runs on that file do not check E24 or E32.

```bash
python3 testpack/settlement_samples.py
cd engine && uv run arth run ../testpack/out/settlements-mapped --pack settlement_bank --out ../runs/settlements-mapped
```

```bash
python3 testpack/ais_samples.py
cd engine && uv run arth run ../testpack/out/ais-mapped --pack ais_trades --out ../runs/ais-mapped
```

`testpack/out/ais-mapped` holds the same sales as an AIS-style download might print them, the statement's name and year above the header, dates DD/MM/YYYY and rupees grouped the Indian way, beside the seeded tradebooks and the map. The department publishes no layout, so this one is made up too: it shows how a map reads such a file, never what the AIS prints. The run finds every sale exactly as the template's sales do. The map gives INR as its currency, or none, since the AIS gives rupees.

```bash
python3 testpack/tds_samples.py
cd engine && uv run arth run ../testpack/out/tds-mapped --pack tds_bank --out ../runs/tds-mapped
```

`testpack/out/tds-mapped` holds the same lines as a download of Form 26AS might give them, one row per line naming its deductor under the statement's own column titles, the statement's name above the header, dates DD-MMM-YYYY and rupees grouped the Indian way, beside the sample bank statement and the map. The department publishes no layout, so this one is made up: it shows how a map reads such a file, never what TRACES gives. The run finds every line exactly as the template's lines do. Form 26AS as a PDF prints each deductor once, above its lines; a download laid out that way needs ArthTrace to learn that shape from a real file first.

`testpack/out/settlements-mapped` holds Example Gateway's settlement report as its dashboard exports it (made up, layout and all), with the gateway's own words for each type, one net column, dates DD-MM-YYYY and amounts grouped the Indian way, beside the sample bank statement and the map. The run pairs every settlement exactly as the template's report does. A tried map gives the lines of each type, the settlements and their net, the lines not settled yet, and how many settlements give a UTR: one without pairs with the bank by amount and date.

`testpack/out/bank-mapped` holds the sample ledger, the download of Example Bank (a bank made up for the test pack, layout and all) and its map. The run pairs it exactly as the template's statement pairs, and the working paper's Sources tab names the map. In the service, a CA records a map for the firm once (`POST /firms/{firm}/maps`), and the firm's uploads and runs read files in that layout from then on. On screen, the map is made from the file a case refused: the uploader offers "Teach ArthTrace this layout", which shows the file's rows, asks for the header row, each column and each format, tries the map on the file as a run would, and records it once a CA confirms. The Maps page lists the firm's maps and every version.

A bank's PDF statement reads the same way. `testpack/out/bank-mapped` also holds `example-bank.pdf`, Example Bank's statement on two PDF pages, and its map, `example-bank-pdf.map.json`:

```bash
cd engine && uv run arth map check ../testpack/out/bank-mapped/example-bank.pdf ../testpack/out/bank-mapped/example-bank-pdf.map.json
```

Each line is named by its page and its line on the page: the header at page 1, line 6, 24 lines from page 1, line 9 to page 2, and the four lines the map passed over (the opening balance, the balance carried forward and brought forward, and a page footer). Run with that map, the PDF gives the CSV's lines and pairings exactly. Text drawn at an angle, such as a watermark, is not read, and a scanned PDF, which has no text, reads through its reading (below).

A PDF's layout is taught on screen as a download's is. The panel shows the PDF's lines by page; the CA clicks the header line, ticks when its titles take the line below too, and the service then splits every line under it into its columns, as a run splits them. "Pass over" on a line, such as an opening balance or a page footer, adds its first text to the lines the map passes over, and the CA ticks the text columns whose values wrap onto the line below. Banks usually send statements locked with a password: the panel asks for it, holds it in memory for that file and sends it with each read, and the service unlocks the file in memory and keeps the password nowhere. Once a CA confirms the map, the file is sent again with that password, once.

## Scanned PDFs

A scan has no text, only pictures of its pages. ArthTrace reads one once with OCR and keeps the reading with the case, and runs read the scan through that reading, never through the pictures (`kernel/scans.py`). OCR can read one picture a little differently on two computers, so the reading, not the OCR, is the run's input, and the same case gives the same run ID everywhere.

```bash
cd engine && uv sync --extra ocr
uv run arth ocr ../testpack/out/bank-scan/example-bank-scan.pdf --out /tmp/example-bank-scan.reading.json
```

`arth ocr` draws each page at 300 dots per inch (pypdfium2, in the `ocr` extra) and has Tesseract read it word by word: each word's text, its box on the page, and how sure Tesseract was of it, from 0 to 100. It needs Tesseract with its English data: `brew install tesseract` on a Mac, `apt install tesseract-ocr tesseract-ocr-eng` on Linux, or on Windows the installer from [UB Mannheim](https://github.com/UB-Mannheim/tesseract/wiki), which Tesseract's own documentation lists. ArthTrace takes the Tesseract that `ARTH_TESSERACT` names, else the one on the PATH, else, on Windows, the one where its installer puts it (`Program Files\Tesseract-OCR`, or `AppData\Local\Programs\Tesseract-OCR` for one user), so a firm need not change the PATH. Settings on the screens says whether scans can be read on that computer, by which Tesseract, and how to install it if not (`GET /ocr`, and with LibreOffice `GET /about`). The page pictures go to a private temporary folder and are deleted after. A case lists its readings in `case.json` as it lists its maps, `"readings": ["example-bank-scan.reading.json"]`, and refuses a reading of a file not in the case, a reading of a PDF with text of its own, and a second reading of one scan.

A reading's lines are built from its words as a PDF's lines are built from its characters, so a statement map reads a scan as it reads a PDF with text, each line cited by its page and line. OCR misreads, so a CA checks the reading against the scan and corrects it. Each correction names the page, the words by their places on it (from 0), what they say and the CA's reference; `""` drops the words. The words as read stay beside the corrections, and a corrected reading has a new hash. `testpack/out/bank-scan` holds Example Bank's statement scanned in black and white, its reading as Tesseract read it, and the case that reads it. Tesseract read three balances as two words each ("2,31" and ",649.60") and "No./" as "No/" in both headers; with the CA's five corrections, the scan reads as the PDF with text, the same 24 lines at the same pages and lines.

A run that reads a scan raises E19 (check SCAN-READ): its figures came from OCR, so a CA checks them against the scan. Accepted, they count; rejected, every record read from the scan is set aside. The finding names the engine, how many words it read, the lines holding a word read with confidence under 80, and each correction's line and CA, never a word's text. The manifest records each reading's hash, its engine and who corrected it; a run that reads no scan has no readings section.

```bash
cd engine && uv run arth run ../testpack/out/bank-scan --pack ledger_bank
uv run arth map check ../testpack/out/bank-scan/example-bank-scan.pdf ../testpack/out/bank-scan/example-bank-pdf.map.json --reading ../testpack/out/bank-scan/example-bank-scan.reading.json
```

On the screens, a scan uploaded to a case is read by OCR there and then, on a computer with Tesseract, and the case keeps the reading and the scan whether or not the file is added. A scan that no reader or map takes is refused with a button to check its reading: each line of the scan is shown as scanned, with the words OCR read in it set under their boxes, the ones it was unsure of marked. The CA corrects a word, takes in the next word to join two that OCR split, or drops one, and saves with their CA reference; the service checks every correction, and the scan is sent again and read through the corrected reading. On a computer without Tesseract, the refusal offers to take a reading made with `arth ocr` elsewhere.

## Your own files

Put a real download in a folder outside the repo with a `case.json` like the one in `testpack/out/clean/`, then run `arth run` on that folder. If `documents` is left out of `case.json`, every file in the folder is read, except hidden files and the lock file Excel keeps beside a workbook it has open (`~$bank.xlsx`).

A password-protected PDF (an AIS, a 26AS or a broker's contract note, say): `uv run arth unlock locked.pdf copy.pdf` asks for the password, writes an unlocked copy and keeps the password nowhere. Put the copy in the case folder; both files stay outside the repo.

Download the tradebook from Console as CSV; the XLSX export has a different layout. The F&O header row in `engine/arth_engine/packs/capital_markets/adapters/zerodha_tradebook.py` matches the one the open-source project [fo-wrapped](https://github.com/vikaspal1704/fo-wrapped) confirmed against a real Console F&O CSV export in September 2026, and the equity layout is the same without `expiry_date`. If a file is refused, the message names the missing and unexpected columns: add the new layout as a new version rather than loosening the check.

## Showing a new layout without its values

A layout ArthTrace does not read yet, such as a real AIS or Form 26AS download, reaches its maintainers as its shape, never as the file: `arth layout` prints the column titles and the kind of each value, and nothing else (`kernel/layout.py`). Give it a file, or a folder whose files it checks one by one; like any real file, the folder stays outside the repo.

```bash
cd engine && uv run arth layout ~/Desktop/arth-check
```

A row with no digit in it is a title row: a cell made only of the words column titles are written in (Date, Amount, Section, Name of Deductor and the like) shows as it is, and any other, such as a name, shows as `[other words]`. Every other row shows each value as its kind: `[number, 2 decimals, commas]`, `[date ##-Mon-####]`, `[PAN-shaped]`, `[TAN-shaped]`, `[code]`, `[letter]`, `[text]`, or `[ ]` for an empty cell. Rows that show alike, one after another, show once with their count, so a table under its header shows as two lines:

```
File 1 of 1, named like *#*-#.zip
  File 1 of 1 in the zip, named like *#*.txt: a text file, columns split at ^, 14 lines with text
    line 4: Name of Assessee | [other words]
    line 9: [ ] | Sr. No. | Section | Transaction Date | Status of Booking | Date of Booking | Remarks** | ...
    lines 10 to 13, 4 alike: [ ] | [number] | [code] | [date ##-Mon-####] | [letter] | [date ##-Mon-####] | - | ...
```

A file's name shows only as its listed words, with `*` for any other word and `#` for a number, so a name made of a PAN and a year shows as `*#*-#.zip`; neither the folder nor a sheet's name is printed, and no single letter of a name shows. It reads a CSV or text file split at the separator most of its lines use (`^`, a tab, `|`, `;` or a comma), every sheet of an Excel workbook, a saved web page, a PDF's lines split into columns, and each file in a zip. A locked PDF or zip asks for its password at a prompt; the file opens in memory, the password is kept nowhere, and nothing unlocked or unpacked is written anywhere. The words it lists hold no name of a person, a company or a bank (`test_layout.py` checks it). Read what it prints before sending it on: it holds no name, no PAN and no amount.

## Next

Done early: FIFO P&L and ICAI turnover (week 2), the BP and CG figures with the Excel working paper and its formula check (week 3), the service API with CA decisions as inputs, and the screens with two-click evidence (week 4). Run `./demo.sh`: ArthTrace opens in your browser.

Still to come in week 2 (17–23 Dec): contract-note XML (Annexure A and the weighted-average table) and checks R1 and R8, which need a real contract note to build against, then matching the funds ledger's settlement bills to the contract notes, and checks R5 and R6, which compare with the Tax P&L.
