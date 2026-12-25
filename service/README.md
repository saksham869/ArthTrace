# ArthTrace service

A small API around the engine, for the demo screens and for other systems. The calls follow the Engine Spec's internal API. It runs every workflow the engine has: ITR-3 for an F&O trader (the default), Schedule FSI for dividends from abroad, the funds ledger, the funds ledger against the bank, a payment gateway's settlements against the bank, and a company's approved payments against its bank's payment report.

```bash
cd service
uv run arth-service        # http://127.0.0.1:8000, with interactive docs at /docs
uv run arthtrace           # the screens and the service as one program, opened in the browser (below)
uv run pytest -q           # the API end to end, on the test pack
```

`arthtrace` is ArthTrace as one program on a CA firm's own computer: the service's API under `/api` and the screens at `/`, built as plain files (`ARTH_EXPORT=1 npm run build` in `web/`), on one address that listens on that computer only (`127.0.0.1`, port 8710 or the next free one). It opens the browser once it answers, and keeps cases in `--data` (default: `ARTH_DATA`, else `~/arth-private/service`); `--screens` names the built screens' folder (default: `ARTH_SCREENS`, else `web/out`), and `--no-browser` starts it without the browser. Without built screens it says how to build them and stops. On Windows, CI builds a zip a CA firm unzips and starts with a double-click, holding its own Python, ArthTrace and the screens (`packaging/README.md`).

Only ArthTrace's own pages use the service, whether it runs alone or as `arthtrace` (`arth_service/guard.py`). A request must name this computer as its host (`127.0.0.1`, `localhost` or `::1`), so a website that points a name of its own at this computer (DNS rebinding) is refused (403) and reads nothing. A change (`POST`, `PUT`, `PATCH` or `DELETE`) must come from ArthTrace's own address, from the screens' dev server (`localhost:3000`) or from no page at all, as a script on this computer sends it, so a form or script on another website's page changes nothing (403); a page's `Origin` says where it came from, and `Sec-Fetch-Site` when it names none. Every answer carries `X-Frame-Options: SAMEORIGIN` and `Content-Security-Policy: frame-ancestors 'self'`, so no other website can show ArthTrace's pages inside its own under a decoy. Whether another page may read an answer is left to CORS, which allows the dev server alone.

Cases and runs live in `~/arth-private/service`, or wherever `ARTH_DATA` points. The service refuses a data folder inside the repository, because client files never go there.

| Call | Does |
|---|---|
| `GET /workflows` | The workflows this engine runs: what each reads, the purpose a case's consent must cover (`tax_working_paper`, `payment_reconciliation` for settlements against the bank, or `payment_assurance` for approved payments against the bank's payment report), the reference data it needs and the CA inputs it takes |
| `GET /settings` | What this copy keeps for the firm that uses it: `firm_ref`, the firm's own reference (`null` until one is saved), and `data_dir`, the folder its cases are kept in |
| `PUT /settings` | Save the firm's reference, `{"firm_ref": "FIRM-001"}`, in `settings.json` in the data folder, where it stays after a restart; the screens start each new case with it. Refused unless it is 2 to 40 letters, digits, dots, dashes or underscores starting with a letter or digit (so never a name, which has a space), and when it looks like a PAN or is `SAMPLE` |
| `POST /samples/{workflow}` | The workflow's sample case, for a firm to look at before it gives ArthTrace a real file: made the first time under the firm reference `SAMPLE`, never the firm's own, with synthetic consent and the made-up files shipped inside the service (for `itr3_fno`, the test pack's seeded tradebooks; for `settlement_bank`, the test pack's problem month of a made-up gateway's settlements; for `payment_execution`, the test pack's problem month of a made-up company's approved payments and its bank's report; for `ais_trades`, the seeded tradebooks with a made-up client's AIS sales; for `tds_bank`, a made-up client's Form 26AS lines and bank statement), and run. Asked again, it answers with the same case as it stands. Returns the case, `run_id` and whether this call `made` the run |
| `GET /cases` | Every case in the data folder, the one changed last first: its references, workflow, origin, `created_at` and `updated_at`, whether consent is recorded, how many files and runs it has, its `latest_run`, and that run's `exceptions` and `open_exceptions` (those with no decision in that run). `?firm=` keeps one firm's cases. A case made before its times were kept has `created_at` null and the time its file last changed |
| `POST /cases` | Create a case for a client reference, year and `workflow` (default `itr3_fno`), marked `real` or `synthetic` |
| `GET /ocr` | Whether a scan can be read on this computer, asked of Tesseract each time so an install shows at once: `available`, the `tesseract` program found (named by `ARTH_TESSERACT`, on the PATH, or on Windows where its installer puts it), its `engine` version and `languages`, and when it cannot, the `problem` and how to `install` it, with the Windows installer's page as `installer` on Windows |
| `GET /about` | This copy, asked each time: `arthtrace`, its version, and `commit`, from the first line of `BUILD.txt` in the folder it was unzipped to (both null when it runs from the code), the `engine` and `python` versions, the computer's `system`, `platform` and `machine`, the `data_dir` and its `counts` of cases, runs and firms with sign-offs or maps, whether a firm reference is saved (`firm_ref_saved`, never the reference), the `workflows`, the `tools` found (`ocr` as `GET /ocr` gives it, and `formula_check`: the LibreOffice `program` found, named by `ARTH_LIBREOFFICE`, on the PATH, or where its installer puts it, or the `problem` and how to `install` it), and the support `report` made from them |
| `GET /about/report` | The support report alone, as plain text: a line a fact, with no client's name, reference or file, not the firm's reference, and each path inside the user's own folder written from `~`, so the computer's user name is not in it. Nor is the computer's network name |
| `GET /backup` | A backup of the data folder, made now: one zip (`arthtrace-backup-YYYY-MM-DD-HHMM.zip`) of every case with its files and readings, every run, every firm's sign-offs and maps, and `settings.json`, each under its path in the data folder, with `backup.json` listing each file's SHA-256 and size (format `arthtrace.backup/v1`). Hidden files are left out. Its entries carry a fixed date, so the same files give the same zip |
| `POST /restore/check` | Upload a backup as `file`: every file is checked against its `backup.json` and every path against the places a data folder has, and the answer says what restoring it here would `add` (files, cases, runs, firms, settings), what is here already the `same`, what is `kept` as it is here (this copy's settings, its sample cases and its runs, where they differ) and each `clash`: a case, or a firm's sign-offs or maps, here with other contents. Nothing is written. A file that is not a sound backup is refused (422) with its reason |
| `POST /restore` | Restore it: what the data folder lacks is added, each file written whole, runs before the cases that list them, and nothing here is changed. With any clash nothing is restored (409, naming each clash) |
| `POST /cases/{id}/consent` | Record consent; runs are refused without it |
| `DELETE /cases/{id}?confirm=` | Delete the case from the data folder, with its files, readings and every run made of it, once `confirm` names its client reference (else 422). Each folder is first renamed to a hidden name beside it, so a file another program holds open, as a working paper open in Excel on Windows, stops the delete with nothing gone (409); then the hidden folders are removed, and one left by a stop part way is removed at the next start. A backup made before keeps its copy. Returns what went: the case's references and how many `documents` and `runs` |
| `POST /cases/{id}/documents` | Upload files; each keeps the name it came with, commas and all. A file the case's workflow cannot read, the same file twice, or a name some systems do not allow (one starting with a dot, or holding / \ : * ? " < > \|) is refused, with the reason. A password-protected PDF comes with a `password` field: the service keeps an unlocked copy and the locked file's hash, and never stores the password |
| `GET /cases/{id}/readings/{sha}` | A scan's reading as the case keeps it, page by page and line by line: each word's place, text, box in pixels and confidence, what OCR read where a CA corrected it, every correction, and whether the case keeps the scan to show its pages (`pictures`). A scan uploaded is read by OCR when the service's computer has Tesseract; the case keeps its reading and the scan, by the scan's SHA-256, whether or not the file is added, and `GET /cases/{id}` lists them under `readings` |
| `PUT /cases/{id}/readings/{sha}/corrections` | All of the reading's corrections, each `{"page": 1, "words": [105, 106], "text": "2,31,649.60", "by": "CA-01"}`: consecutive words by their places on the page, from 0, and `""` drops them. Each is checked as a run checks it; the words as read stay, and the case's next run reads the corrected words |
| `GET /cases/{id}/readings/{sha}/pages/{n}` | Page n of the scan as a grey PNG, drawn at `dpi` dots per inch (50 to 200; 100 if not given), to check the reading against |
| `PUT /cases/{id}/readings` | A reading made with `arth ocr` on another computer (`-F file=@...reading.json`), for a scan this one cannot read; the scan then reads through it |
| `DELETE /cases/{id}/readings/{sha}` | Forget the reading of a scan that is not one of the case's files. Refused (409) while it is: removing the file removes its reading |
| `PUT /cases/{id}/references/{kind}` | Upload the case's reference file of that kind, such as `sbi.tt_buying_rates`; it is read before it is kept, and replaces any earlier one |
| `DELETE /cases/{id}/references/{kind}` | Take it out again |
| `PUT /cases/{id}/ca_inputs` | The CA's inputs the case's workflow takes, such as `{"ca_inputs": {"indian_tax_rate": "31.2", "treaty_rate.US": "25"}}` for the foreign tax credit. Checked as a run checks them, and they replace any earlier ones; `GET /workflows` lists what each workflow takes. A run records them in its manifest |
| `POST /cases/{id}/runs` | Run the engine; returns counts, figures and the formula check |
| `GET /runs/{id}` | The same summary for a finished run. Its `holders` is the holder check: whether the files that name their holder name one person (`verdict`: none, single, same, different or unsure), how they are linked, and where each file prints its holder, by page and line, never the value |
| `GET /runs/{id}/exceptions` | The exception list, each open or decided, with the records it sets aside in this run (`set_aside`) |
| `GET /values/{id}/evidence` | The trail behind a figure (its matches, conversions, ledger entries or statement lines, and its rules), or behind one of those (its trades, dividend or entry, their file rows or page and line, for a dividend whose tax the statement lists on a row of its own that row too (`tax_source`), the rate file's row, for a ledger entry how its balance follows from the one before, and for a reconciled line the line it paired with) |
| `POST /runs/{id}/exceptions/{exception}/decisions` | Record the CA's decision on an exception as that run shows it, in that run's case; it is an input, so it starts the case's next run. Accepted and noted leave the engine's treatment as it is; rejected reverses it, so a duplicate the check set aside is counted (or lines repeated inside one file are counted once). An exception's id comes from the records it is about, so two cases holding the same files share ids: the run says which case the decision is for |
| `POST /exceptions/{id}/decisions` | The same, found by the exception id alone. Refused (409, nothing recorded) when runs of more than one case hold that id |
| `POST /runs/{id}/export` | The evidence pack: working paper, manifest, its hash and the records |
| `GET /rules` | Every rule version the workflows apply: its basis in words, its parameters and their hash, its jurisdiction and dates, and the workflows that apply it |
| `GET /firms/{firm}/rules` | The same, with the firm's sign-off on each version, and every sign-off the firm has recorded, withdrawn ones included |
| `POST /firms/{firm}/rule_confirmations` | A CA of the firm signs off one rule version: `{"rule_id": "PNL-FIFO", "version": "0.1.0", "params_sha256": "…", "confirmed_by": "CA-01", "note": "", "reviewed": true}`. The day is the service's, never the caller's. Refused without `"reviewed": true`, with a name (or anything with a space) in `confirmed_by`, for a version and hash the engine does not apply, or, with 409, when that version is already signed off. Each later run of the firm's cases records it |
| `DELETE /firms/{firm}/rule_confirmations/{rule}/{version}/{params_sha256}` | Withdraw it. The record stays, with the time it was withdrawn; runs made before keep the sign-off they recorded |

A run's ID is the first 16 characters of its manifest hash: the same inputs give the same run, and a run never changes once written. Every figure says whether its rule is awaiting CA confirmation, and the run lists each rule it applied under `rules`, with who confirmed it and when. A case's `runs` are in the order they were first made; its `latest_run` is the run its inputs gave last, which is an earlier run again when a decision or a sign-off is taken back.

## Try it on the test pack

With the service running, in a second Terminal, from the repo folder:

```bash
curl -s -X POST localhost:8000/cases -H 'content-type: application/json' -d '{"firm_ref":"FIRM-DEMO","case_ref":"SYN-001","tax_year":"2025-26","origin":"synthetic"}'
curl -s -X POST localhost:8000/cases/38873fcc8f3073f7/consent -H 'content-type: application/json' -d '{"notice_version":"synthetic-v1","purposes":["tax_working_paper"],"data_categories":["broker_statements"],"given_at":"2026-12-12T10:00:00+05:30","channel":"synthetic test pack"}'
curl -s -X POST localhost:8000/cases/38873fcc8f3073f7/documents -F files=@testpack/out/seeded/tradebook-EQ-2025-26.csv -F files=@testpack/out/seeded/tradebook-FO-2025-26.csv
curl -s -X POST localhost:8000/cases/38873fcc8f3073f7/runs
```

The case ID is the same every time for that firm, client reference and year. The last call prints the run, with its figures and their evidence IDs.

## A CA's sign-off

A firm's sign-offs sit in `firms/` under the data folder, one file per firm. With the test pack's case above already run:

```bash
curl -s localhost:8000/rules
curl -s -X POST localhost:8000/firms/FIRM-DEMO/rule_confirmations -H 'content-type: application/json' -d '{"rule_id":"PNL-FIFO","version":"0.1.0","params_sha256":"af1068a99ed399421e2c2f3a71fb18873a938a854488249bf932dd843176f26d","confirmed_by":"CA-01","reviewed":true}'
curl -s -X POST localhost:8000/cases/38873fcc8f3073f7/runs
```

The new run has a new ID. Its PNL-FIFO figures are no longer awaiting CA confirmation, its `rules` say who confirmed PNL-FIFO and when, and TURNOVER-ICAI still waits. The run before it is unchanged. Withdraw the sign-off with `DELETE /firms/FIRM-DEMO/rule_confirmations/PNL-FIFO/0.1.0/af1068a9…` (the full hash) and run again: the case's first run comes back, because its inputs are the same again.

Until logins exist, anyone who can reach the service can record or withdraw a sign-off. It listens on this computer only.

## The dividend workflow, on made-up files

```bash
python3 testpack/fsi_samples.py
curl -s -X POST localhost:8000/cases -H 'content-type: application/json' -d '{"firm_ref":"FIRM-DEMO","case_ref":"SYN-FSI-001","tax_year":"2025-26","origin":"synthetic","workflow":"fsi_dividends"}'
curl -s -X POST localhost:8000/cases/0ce8b3b371eb48a7/consent -H 'content-type: application/json' -d '{"notice_version":"synthetic-v1","purposes":["tax_working_paper"],"data_categories":["foreign_income_statements"],"given_at":"2026-12-17T10:00:00+05:30","channel":"synthetic test case"}'
curl -s -X POST localhost:8000/cases/0ce8b3b371eb48a7/documents -F files=@testpack/out/fsi/dividends.csv
curl -s -X PUT localhost:8000/cases/0ce8b3b371eb48a7/references/sbi.tt_buying_rates -F file=@testpack/out/fsi/sbi-tt-rates.csv
curl -s -X PUT localhost:8000/cases/0ce8b3b371eb48a7/ca_inputs -H 'content-type: application/json' -d '{"ca_inputs":{"indian_tax_rate":"31.2","treaty_rate.US":"25"}}'
curl -s -X POST localhost:8000/cases/0ce8b3b371eb48a7/runs
```

The run's figures are the rupee dividends by source country (US 13,261.18, GB 8,420.00, total 21,681.18). Each figure's evidence lists its conversions, and each conversion leads to its row in the dividend schedule and its row in the rate file.

The run also holds the credit for the US tax (the UK withheld none) under `foreign_tax`: 3,315.09 of foreign tax, all within the treaty's 25%, against Indian tax of 4,137.49 at 31.2%, so a credit of 3,315.09, claimed in Form 67 by 31 March 2027. The figure `foreign_tax.country.US` leads to each dividend's tax, and each tax to its statement row, its SBI rate (for the last day of the month before it was withheld) and the treaty's limit. Run it before the `ca_inputs` call and the credit waits, with two E14 exceptions that name the inputs to give.

The same dividends also come as a PDF statement in a made-up layout. In a case of its own, so nothing is counted twice:

```bash
python3 testpack/pdf_samples.py
curl -s -X POST localhost:8000/cases -H 'content-type: application/json' -d '{"firm_ref":"FIRM-DEMO","case_ref":"SYN-FSI-PDF","tax_year":"2025-26","origin":"synthetic","workflow":"fsi_dividends"}'
curl -s -X POST localhost:8000/cases/d21a7ee4bcc0e5fa/consent -H 'content-type: application/json' -d '{"notice_version":"synthetic-v1","purposes":["tax_working_paper"],"data_categories":["foreign_income_statements"],"given_at":"2026-12-17T10:00:00+05:30","channel":"synthetic test case"}'
curl -s -X POST localhost:8000/cases/d21a7ee4bcc0e5fa/documents -F files=@testpack/out/pdf/statement.pdf
curl -s -X PUT localhost:8000/cases/d21a7ee4bcc0e5fa/references/sbi.tt_buying_rates -F file=@testpack/out/fsi/sbi-tt-rates.csv
curl -s -X POST localhost:8000/cases/d21a7ee4bcc0e5fa/runs
```

The figures are the same, and each dividend's evidence names its page and line on the statement. `scanned.pdf` is refused with the reason. `statement-locked.pdf` is refused without its password; with it, the case keeps an unlocked copy, and its entry records the locked file's hash under `unlocked_from`:

```bash
curl -s -X POST localhost:8000/cases/d21a7ee4bcc0e5fa/documents -F files=@testpack/out/pdf/statement-locked.pdf -F password=1234
```

A password typed into a command stays in the shell's history, so for a real client's file, unlock it with `arth unlock`, which asks for the password at a prompt.

A dividend given in two files (the schedule and a statement, or a statement and its unlocked copy) is counted once. The run raises exception E4 for it, listing every copy with its file, page and line and which copy counts; the run's counts say how many were `set_aside`, and the working paper's Exceptions tab shows the same. Two identical lines inside one file both count until a CA confirms they are separate payments.

## The funds ledger, on a made-up statement

```bash
python3 testpack/ledger_samples.py
curl -s -X POST localhost:8000/cases -H 'content-type: application/json' -d '{"firm_ref":"FIRM-DEMO","case_ref":"SYN-LEDGER-001","tax_year":"2025-26","origin":"synthetic","workflow":"funds_ledger"}'
curl -s -X POST localhost:8000/cases/e6a06111a782de39/consent -H 'content-type: application/json' -d '{"notice_version":"synthetic-v1","purposes":["tax_working_paper"],"data_categories":["broker_statements"],"given_at":"2026-12-18T10:00:00+05:30","channel":"synthetic test case"}'
curl -s -X POST localhost:8000/cases/e6a06111a782de39/documents -F files=@testpack/out/ledger/ledger.pdf
curl -s -X POST localhost:8000/cases/e6a06111a782de39/runs
```

The run's figures, in the order a CA reads a statement: opening balance 2,500.00, deposits 40,000.00, withdrawals 37,000.00, settlement bills 1,249.50 net, other entries 0.00, closing balance 6,749.50 and a difference of 0.00, each with the number of entries behind it. The run also says the statement's period (`statement`). Each figure's evidence lists its entries, oldest first, with the balance printed and the balance the entries give; each entry leads to its page and line, with the wrapped references and voucher numbers kept as printed. The difference's evidence lists the entries whose balance does not follow from the one before.

`ledger-broken.pdf`, in a case of its own, raises exception E3 where its balance breaks, naming both lines. A decision on E3 records the review and changes no figure, because the check sets nothing aside. A case with two statements is refused at the run: one statement per case.

## The funds ledger against the bank, on made-up files

```bash
python3 testpack/bank_samples.py
curl -s -X POST localhost:8000/cases -H 'content-type: application/json' -d '{"firm_ref":"FIRM-DEMO","case_ref":"SYN-RECON-001","tax_year":"2025-26","origin":"synthetic","workflow":"ledger_bank"}'
curl -s -X POST localhost:8000/cases/d36c61a66033b7e8/consent -H 'content-type: application/json' -d '{"notice_version":"synthetic-v1","purposes":["tax_working_paper"],"data_categories":["broker_statements","bank_statements"],"given_at":"2026-12-18T10:00:00+05:30","channel":"synthetic test case"}'
curl -s -X POST localhost:8000/cases/d36c61a66033b7e8/documents -F files=@testpack/out/bank/ledger.pdf -F files=@testpack/out/bank/bank.csv
curl -s -X POST localhost:8000/cases/d36c61a66033b7e8/runs
```

The figures, for deposits and for withdrawals: what the ledger shows, what matched the bank, what has no bank line (E15) and what could pair more than one way (E16), each with how many lines; then the bank's money out and money in that paired with nothing. Each figure's evidence lists its lines, and each line leads to the line it paired with (or the candidates, or none), each with its page and line or row as its statement has it. With `bank-problems.csv` instead, in a case of its own, the run raises one E15 and one E16. A decision on either records the review and changes no figure.

## Approved payments against the bank's payment report, on made-up files

```bash
python3 testpack/payment_samples.py
curl -s -X POST localhost:8000/samples/payment_execution
```

The sample is the test pack's problem month for payments (`testpack/out/payments-problems`): a made-up company's approved payments, each in ArthTrace's approved payments template, and its made-up bank's report of the payments it made, in the bank payment report template, with one problem of each kind planted. The run raises E24 to E32 and E16 once each. The figures run from the approved total to what the bank paid: approved, less what is not paid (E29), not due yet or held as ambiguous (E16), plus the approved amount again for a payment paid twice (E28), what paid lines differ from their approvals (E27) and paid lines no approval covers (E25), to what the bank paid; then the payments paid as approved, paid with a difference and paid more than once, and the lines the bank rejected or returned. Each figure's evidence lists its approved payments or bank lines, and each leads to the approved payment and every line the bank's report gives for it, or the approvals a line could pair with, or none, each at its row in its own file, with what differs in words. A case's consent must cover `payment_assurance`. The workflow only reads the files: it holds, stops or changes no payment.

## The AIS against the tradebooks, on made-up files

```bash
python3 testpack/make_pack.py --out testpack/out && python3 testpack/ais_samples.py
curl -s -X POST localhost:8000/samples/ais_trades
```

The sample is the seeded case's tradebooks with the test pack's AIS sales (`testpack/out/ais`): a made-up client's sales of securities as the AIS would list them, in ArthTrace's AIS sales template, with a sale through another broker, a fund's units and a delivery sale left out planted. The run raises E33 twice (the fund's units at medium severity), E34 once and the seeded case's E4. The counts: the AIS's sales, the tradebooks' delivery sales, the sales found on both sides, and the AIS's sales of a fund's units. The figures: what the AIS records, at its values, then found in the tradebooks, not in any file of the case (E33) and ambiguous (E16); the delivery sales at the prices they sold for, then found in the AIS and not in it (E34); and, for the sales found on both sides, the AIS's values less the trades', shown and never raised, since the AIS's value is often an estimate. Each figure's evidence lists its sales, and each leads to the AIS's row and the sale trades it was found as, each at its row in its own file. The AIS's own download is read through a map the firm records once (`POST /firms/{firm}/maps`, kind `ais.sale_of_securities`); a case's consent covers `tax_working_paper`, with `broker_statements` and `tax_statements`.

## Tax deducted against the bank, on made-up files

```bash
python3 testpack/tds_samples.py
curl -s -X POST localhost:8000/samples/tds_bank
```

The sample is the test pack's Form 26AS lines and bank statement (`testpack/out/tds`): a made-up client's year, with lines Form 26AS does not mark final, interest with no bank credit and two dividends that could pair either way planted. The run raises E35 three times (unmatched and overbooked at high severity, provisional at medium), E36 once and E16 once. The counts: the lines of tax deducted, the deductors, the interest and dividend lines compared with the bank and those found there, and each kind of exception. The figures: the tax deducted and the TDS deposited, as Form 26AS gives them; the TDS deposited on lines marked final; the tax deducted on lines not marked final (E35); the tax Form 26AS does not show as deposited; the interest, dividends and other payments with tax deducted, before the tax; and the interest and dividends found in the bank, with no bank credit (E36) and ambiguous (E16), at their net. Each figure's evidence lists its lines, and each leads to the line of Form 26AS and the bank credit it was found as, each at its row in its own file. A download of Form 26AS whose rows each name the deductor is read through a map the firm records once (`POST /firms/{firm}/maps`, kind `tax.tds_lines`); a case's consent covers `tax_working_paper`, with `tax_statements` and `bank_statements`.

Form 26AS as TRACES gives it is uploaded as downloaded: the text file, unzipped, or the HTML view saved from the browser. The upload recognises it with the same reader the run uses (`tds/adapters/download.py`), and the run reads Part I and refuses, at its row, a row it cannot place or a deductor whose lines do not add up to its totals. `testpack/out/tds-download` holds the made-up statement in both forms.

## A firm's map of a bank's download

```bash
python3 testpack/bank_samples.py
curl -s -X POST localhost:8000/firms/FIRM-DEMO/maps/preview -F file=@testpack/out/bank-mapped/example-bank.csv
curl -s -X POST localhost:8000/firms/FIRM-DEMO/maps/check -F file=@testpack/out/bank-mapped/example-bank.csv -F "map=<testpack/out/bank-mapped/example-bank.map.json"
curl -s -X POST localhost:8000/firms/FIRM-DEMO/maps -H 'content-type: application/json' -d "{\"map\": $(cat testpack/out/bank-mapped/example-bank.map.json), \"confirmed_by\": \"CA-01\"}"
curl -s localhost:8000/firms/FIRM-DEMO/maps
```

The check tries the map on the file and keeps nothing: the lines it reads and whether their balances follow, or why it does not fit, or the first row it refuses. Recording it makes it the firm's: from then on, a ledger-against-the-bank case of FIRM-DEMO takes `example-bank.csv` at upload, and its run reads the file by the map and records the map's version and hash. The service records the day; the CA is named by a reference, never a name. A map's next version must be one more than its newest, and `DELETE /firms/FIRM-DEMO/maps/example-bank-savings` withdraws the newest version, so the firm's uploads and runs stop reading that layout. Every version stays on record, and runs made before keep the map that read them.

A bank's PDF statement takes a map of its own, which says `"form": "pdf"` (`example-bank-pdf.map.json`, beside `example-bank.pdf`):

```bash
curl -s -X POST localhost:8000/firms/FIRM-DEMO/maps/check -F file=@testpack/out/bank-mapped/example-bank.pdf -F "map=<testpack/out/bank-mapped/example-bank-pdf.map.json"
```

For a PDF, the check names pages: `form` is `pdf`, `header_page` and `end_page` give the pages of the header and of the line that ends the table, `pages` gives the first and last lines' pages beside `rows`, and every line carries its `page`. `skipped` lists each line the map's skip texts passed over, with its page and text, for a CSV file too. Recorded for the firm, the map lets a case take the PDF at upload, and its run cites each line by its page and its line on the page.

A company's approved payments and its bank's payment report take maps the same way, in the layouts its ERP exports and its bank downloads:

```bash
python3 testpack/payment_samples.py
curl -s -X POST localhost:8000/firms/FIRM-DEMO/maps/check -F file=@testpack/out/payments-mapped/example-erp-payments.csv -F "map=<testpack/out/payments-mapped/example-erp.map.json"
curl -s -X POST localhost:8000/firms/FIRM-DEMO/maps/check -F file=@testpack/out/payments-mapped/example-bank-payments.csv -F "map=<testpack/out/payments-mapped/example-bank-payments.map.json"
```

For a list of approved payments, the check gives the payments it reads, their currency and `approved_total`, the first and last days they are to be paid on (`window_first`, `window_last`), and whether the file names who prepared each payment and the account it is paid from (`names_preparer`, `names_source_account`): a map may leave those columns out when the ERP does not export them, and runs on that file then do not check E24 or E32. For a bank's payment report, it gives the lines, how many give a payment id (`with_payment_id`), whether the file names the account debited (`names_debit_account`), and the count and amount `paid`, `rejected` and `returned`. A status the map's `types` does not name is refused at its row. `GET /workflows` lists both kinds under the payment workflow's `maps`.

A payment gateway's own settlement report takes a map too, for the settlements workflow:

```bash
python3 testpack/settlement_samples.py
curl -s -X POST localhost:8000/firms/FIRM-DEMO/maps/check -F file=@testpack/out/settlements-mapped/example-gateway-settlements.csv -F "map=<testpack/out/settlements-mapped/example-gateway.map.json"
```

The check gives the lines it reads, the count and amount of each type (`payment`, `refund`, `chargeback`, `adjustment`), how many settlements the lines were paid out in and their net (`settlements`, `settled_net`), the lines not settled yet (`not_settled`), and how many settlements give a UTR (`with_utr`): one without pairs with the bank by amount and date. A type the map's `types` does not name is refused at its row, and so is a payment whose net is below zero. Recorded for the firm, the map lets a settlements case take the gateway's export at upload, and its run pairs the settlements as the template's report does. `GET /workflows` lists `gateway.settlement_report` first among the settlements workflow's `maps`, then `bank.statement`.

A Schedule FSI case reads a list of dividends the same way, once the firm has its map (`testpack/out/fsi-mapped/example-broker.map.json`, for the made-up report of Example Broker beside it). The check names the map's `kind` and says what that kind's records come to, with `summary` in a sentence: for a bank statement, the opening and closing balances and whether every balance follows; for a dividend list, `totals`, the gross and tax by currency.

The preview shows a file's rows as a map reads them, to write a map from, and keeps nothing: the first 60 rows with text, where a header must be among the first 30, then the last 20, each with its row number (`gap_after` says where rows are left out). A web page saved under a spreadsheet's name comes as `form` `html`, with no sheet, its rows numbered down the page. A PDF's lines come by page and line, each split where its columns are, with `below` on a line whose titles could take the line below too. Sent again with `header_page`, `header_line` and `header_below`, the preview splits every line under that header into its columns, as a run does, and marks the header (`"header": true`); `titles` gives its titles. A password-protected PDF comes with `password` to the preview and to the check alike: the service unlocks it in memory and keeps the password nowhere, and without it says the file is password-protected. A web page saved under a spreadsheet's name is refused as what it is. The check also gives the rows its lines span and the opening and closing balances, as `arth map check` prints them. `GET /firms/{firm}/maps` lists what a map may declare (`formats`: the date formats, number styles and orders the engine reads), and `GET /workflows` names, for each workflow, the kinds of file a CA can map (`maps`). The screens build a map from these alone.

`bank.xlsx` is the same statement as an Excel workbook: upload it in place of `bank.csv` and the figures are the same, while each bank line's cells show what the workbook holds (5000 where the CSV writes 5000.00). A workbook the service cannot read, such as one locked with a password or with lines on two sheets, is refused at upload with what to do.
