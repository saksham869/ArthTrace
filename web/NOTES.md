# Web app notes: update 24

What the web app was before this update, what changed and why, how the colours were checked, and what is still missing. The engine, the service and the test pack are unchanged; every screen works against the service as it is.

## Baseline (before update 24)

The app ran every workflow, but as thin demo pages:

- One long form for a new case. Consent fields were free text even for synthetic data, and nothing stopped files going up before consent was recorded.
- Uploads went in one all-or-nothing request: one bad file refused all of them, with no progress, no drag and drop, and no way to remove a file. The password field for a locked PDF was always on screen.
- No application shell, no dark theme, fonts from the system only.
- The run page was one file of 1,046 lines. Evidence opened as panels further down the page, with no breadcrumb, no way back and no Escape. Exceptions had no keyboard shortcuts. The reviewer reference was prefilled as "CA-1" and a decision's note was never sent.
- The evidence pack downloaded under a fixed name, and a failure said only that it failed.
- No list of recent cases. A hard-coded workflow list was used when the service did not answer.
- `inr()` converted amounts with `Number()`, so very large amounts could lose digits, and FastAPI's list-style errors were shown as raw JSON.
- No web tests.

## What changed

**Shell and design.** A collapsible sidebar (the logo's mark and ArthTrace, "Financial evidence infrastructure"; New case, Cases, Workflows, and the workflows the service lists), a top bar (workspace, page, firm reference, service status with retry, theme toggle) and one page header pattern. Flat surfaces with fine borders, one level of surface (no cards in cards), 6px radius, a 4px spacing scale, text from 12 to 24px, 150ms transitions, and `prefers-reduced-motion` respected. Since update 52 the screens wear the website's brand: ultramarine for the brand and every action, teal for what is checked and done, ink on paper, and an ultramarine sidebar in both themes. Instrument Sans (text), Unbounded (page titles and the name) and JetBrains Mono (figures) are self-hosted through `next/font/local`; neither text face has ₹, so ₹ alone comes from Inter and IBM Plex Mono, each file as published. Icons are lucide-react only. Light and dark themes; the choice is kept on this computer and applied before the first paint.

**New case.** A stepper that opens each step only when the one before is complete: workflow (from `GET /workflows`, F&O first), case details, consent, documents, reference files (only for workflows that read them), CA inputs (only for workflows that take them), review and run. The tax year shows as "FY 2025-26" and goes to the service as "2025-26". The same firm, client reference and year give the same case id, so an existing case is continued, with a notice saying so and keeping its own origin; buttons are disabled while a request is in flight, so nothing is submitted twice.

**Consent.** Synthetic cases record the test consent the service's own examples use (`synthetic-v1`, purpose `tax_working_paper`, the workflow's data categories, channel "synthetic test data"), after the CA ticks a box. Real cases need the notice version, the channel and a ticked statement; nothing is preselected.

**Uploads.** Drag and drop or browse; several files at once. Each file goes in its own request, so each gets its own progress bar and its own outcome: added, or refused with the service's exact reason. A locked PDF is refused by the service with words about its password; only then does a password field appear, labelled "Used once to unlock, never stored.". The field is cleared as soon as the attempt is sent and is never kept anywhere. Removing a file calls `DELETE` and updates the list only after the service confirms.

**Reference files and CA inputs.** One slot per reference kind the workflow reads (`PUT`/`DELETE`). CA inputs are laid out from the specs `GET /workflows` returns, including per-country families such as `treaty_rate.<country>`. An empty field means "not given", never zero. Names are checked before sending; values are checked by the service, whose refusal is shown as it is.

**Run workspace.** The header shows the workflow, client reference, tax year, real or synthetic, when the run was made, the engine, the run id and the full manifest SHA-256 (both with copy buttons) and the formula check as "Working paper formulas checked: N of N match" (or that it was skipped, or failed). Figures sit under their schedule headings with the amount (Indian grouping, exact value in the title, negatives in red), the rule, and a visible "Awaiting CA confirmation" badge. Below them, the workflow's own counts: trades, dividends, ledger entries, pairings. Dividends add the foreign tax credit by country, with "Waiting for CA input" until the CA gives the rates, and a CA inputs form that saves and runs again.

**Evidence drawer.** Any figure opens a drawer: figure (its records), record (one record worked through, such as a conversion or a balance), source (the line as the file has it, every cell shown, the values the engine read highlighted). A breadcrumb and Back move up; Escape and Close shut it; focus goes back to the figure. Loading, not-found and failed states each say what happened. Every evidence shape the service returns has its own view (F&O matches and trades, dividends and conversions, the credit and each tax line, ledger entries and balances, recon lines and pairings); a shape it does not know is reported, not guessed.

**Exceptions and decisions.** A table with plain words for E3, E4, E13, E14, E15 and E16, and the service's own words for anything else. J and K move, Enter opens, Escape closes; none of them fire while typing. The detail drawer shows the check, the lines it points at (file, page and line), what it sets aside now, while open, and if rejected. Accept, Reject or Note need a reviewer reference ("Reviewer reference, for example CA-01. Do not enter a person's name."; letters, digits, dot, dash or underscore only) and take an optional note. The decision makes a new run; the app moves to it with "Run updated after your decision" and both run ids, and the old run stays open at its own address, marked as an earlier run.

**Evidence pack.** The file list the service builds for the workflow, a warning when exceptions are still open ("Open exceptions are included as open."), and a download named `arthtrace-evidence-{run_id}.zip`. The pack is described as what it is: a zip file, not encrypted.

**Recent cases.** Kept in this browser under "On this computer": case id, firm reference, client reference, tax year, workflow and last run id, nothing else. Open the case, open its last run, or remove it from the list (the service keeps the case).

**States.** Every screen has its loading, empty, refused (the service's words), network ("The ArthTrace service could not be reached at …" with Try again), server and stale states (an earlier run says a newer one exists). A screen that fails to draw shows an in-app error with Try again rather than a blank page.

**Security and privacy.** No document contents, passwords, names or figures in browser storage; the URL holds only case and run ids. Service text is rendered as text, never as HTML. No document content is logged. All demo paths use synthetic files from the test pack.

## Colour contrast (WCAG 2.1 AA)

The brand palette of update 52. Every text and background pair the screens use, both themes, is at least 4.5:1; the ratios below were worked out from the tokens in `app/globals.css`:

| Theme | Text | Background | Ratio |
|---|---|---|---|
| Light | `--text` #0A1033 | `--bg` / `--surface` / `--surface-2` / `--accent-weak` | 17.16 / 18.51 / 16.27 / 15.49 |
| Light | `--text-2` #4A5384 | `--bg` / `--surface` / `--surface-2` / `--accent-weak` | 6.80 / 7.34 / 6.45 / 6.14 |
| Light | `--text-3` #5B6390 | `--bg` / `--surface` / `--surface-2` / `--accent-weak` | 5.36 / 5.78 / 5.08 / 4.84 |
| Light | `--accent` #1733D1 | `--bg` / `--surface` / `--surface-2` / `--accent-weak` | 8.01 / 8.64 / 7.59 / 7.23 (white on it 8.64) |
| Light | `--good` #08676D | `--surface` / `--surface-2` / `--good-weak` / `--accent-weak` | 6.62 / 5.82 / 5.80 / 5.54 |
| Light | `--bad` #B42F10 | `--surface` / `--surface-2` / `--bad-weak` / `--accent-weak` | 6.26 / 5.50 / 5.37 / 5.24 |
| Light | `--warn` #7A4A00 | `--surface` / `--surface-2` / `--warn-weak` / `--accent-weak` | 7.48 / 6.58 / 6.65 / 6.26 |
| Light | `--info` #2A3592 | `--surface` / `--surface-2` / `--info-weak` / `--accent-weak` | 10.38 / 9.13 / 8.72 / 8.69 |
| Light | sidebar: white / `--side-text-2` #C9D2FF | `--side` #1733D1, and `--side-hover` #2E48DA | 8.64 / 5.82, and 6.87 / 4.63 |
| Dark | `--text` #EEF1FF | `--bg` / `--surface` / `--surface-2` / `--accent-weak` | 17.02 / 15.87 / 14.41 / 12.47 |
| Dark | `--text-2` #B6BFE9 | `--bg` / `--surface` / `--surface-2` / `--accent-weak` | 10.60 / 9.88 / 8.97 / 7.77 |
| Dark | `--text-3` #99A3D6 | `--bg` / `--surface` / `--surface-2` / `--accent-weak` | 7.81 / 7.28 / 6.61 / 5.72 |
| Dark | `--accent` #8FA0FF | `--bg` / `--surface` / `--surface-2` / `--accent-weak` | 7.88 / 7.35 / 6.67 / 5.77 (#070B2E on it 7.88) |
| Dark | `--good` #19E0CC | `--surface` / `--surface-2` / `--good-weak` / `--accent-weak` | 10.69 / 9.71 / 7.87 / 8.41 |
| Dark | `--bad` #FF8A6E | `--surface` / `--surface-2` / `--bad-weak` / `--accent-weak` | 7.75 / 7.03 / 6.94 / 6.09 |
| Dark | `--warn` #FFC861 | `--surface` / `--surface-2` / `--warn-weak` / `--accent-weak` | 11.64 / 10.57 / 9.62 / 9.15 |
| Dark | `--info` #8FA0FF | `--surface` / `--surface-2` / `--info-weak` / `--accent-weak` | 7.35 / 6.67 / 6.05 / 5.77 |
| Dark | sidebar: white / `--side-text-2` #C9D2FF | `--side` #0B1C97, and `--side-hover` #1A2BA6 | 12.91 / 8.69, and 10.82 / 7.29 |

The page a sidebar link opens is marked white with the sidebar's colour on it (8.64 light, 12.91 dark), and a focus ring in the sidebar is white. A form field's border, all that shows where the field is, takes `--border-control` (WCAG 1.4.11, at least 3:1): light #7880A8 is 3.57 / 3.85 / 3.39 on `--bg` / `--surface` / `--surface-2`, dark #6B77C0 is 4.58 / 4.27 / 3.88.

Status is never shown by colour alone: every badge carries its words.

## Where things are

| Path | What |
|---|---|
| `lib/api.ts` | The service API: every type and call the screens use (existing types kept) |
| `lib/format.ts` | Amounts, dates and hashes for people; decimal strings rounded on their digits |
| `lib/workflow.ts` | Consent bodies, readiness, CA input checks, plain words for codes, figure groups, pack files |
| `lib/evidence.ts` | Names the shape of an evidence answer |
| `lib/navigation.ts` | Where to go after a decision, new inputs or a change in sign-offs, and the banner on the new run |
| `lib/rules.ts` | Rule versions and sign-offs: keys, dates, the CA reference check, rules by workflow, and what changed at the firm since a run |
| `lib/holders.ts` | The holder check in words, and where each file prints its holder |
| `lib/storage.ts` | Cases opened in this browser (the Rules and Maps pages' fallback firm) and the theme |
| `lib/uploads.ts`, `lib/download.ts` | Reading an upload refusal; saving the evidence pack |
| `components/shell` | Sidebar, top bar, toasts |
| `components/cases` | The new case stepper, consent, uploads, references, CA inputs, review, the case page, the list of every case, workflows |
| `components/run` | The run workspace, header, figures, workflow counts, credit, evidence pack |
| `components/evidence` | The evidence drawer and one view per evidence shape |
| `components/exceptions` | The exceptions table and the decision drawer |
| `components/rules` | The Rules page and one card per rule version, with its sign-off form |
| `tests/` | Vitest unit tests |

## Verified

- `npm test`: 88 tests in 10 files pass (after update 27) (API parsing and errors, upload refusals and the password rule, null and Indian formatting, consent gating, CA input checks, reviewer references, decision navigation (including a decision the service records in another case), the old run's address, recent-case storage, export download, the rule sign-off calls, the CA reference check, rules by workflow, what changed at the firm since a run, a case's latest run, and the holder check's words and places).
- `npm run build`: compiles and type-checks every page and test.
- In a browser against the service, on synthetic files: all four workflows from a new case to the run; a locked PDF (wrong then right password) and a scanned PDF refused with its reason; the dividend figures (US ₹13,261.18, GB ₹8,420.00, total ₹21,681.18), the credit waiting, a bad input refused, then 31.2 and 25 giving the US credit ₹3,315.09 in a new run; an F&O decision moving to a new run with both ids while the old run stays as it was; the evidence pack downloaded as `arthtrace-evidence-{run_id}.zip`; the funds ledger closing at ₹6,749.50 with a difference of ₹0.00, and the broken ledger's E3 naming page 1, lines 20 and 22; the ledger against the bank with E15 and E16; both themes; 390, 820, 1280, 1440 and 1920 pixels wide, with no sideways scrolling; and every screen with the service stopped.

## Known limitations

- The Cases page reads every case at once and filters in the browser: quick for a firm's cases on one computer, but a service holding many thousands of cases would want the service to filter and page them.
- The download name is the service's naming rebuilt in the browser, because the service does not expose its `Content-Disposition` header to other origins.
- A locked PDF is recognised by the words of the service's refusal; a machine-readable reason would be sturdier.
- Uploading one file per request means N requests for N files.
- The figures table shows each figure's rule id; its version and legal basis appear in the evidence drawer.
- Plain-language titles exist for the exception codes the engine raises today; a new code shows the service's sentence until it is added.
- The app has no sign-in: it is meant for one CA's machine, next to the service. So a rule sign-off names its CA by the reference typed in, and anyone at that machine can record or withdraw one.
- The firm is a typed reference: a typo shows another firm, with no sign-offs.

## Update 25

A decision is recorded on the run it was made on. Exception ids come from the records an exception is about, so two cases holding the same files share them, and the service used to record a decision in whichever case's run it found first. The app now calls `POST /runs/{id}/exceptions/{exception}/decisions`, so the decision goes to that run's case; the old call refuses, and records nothing, when an id is in more than one case. The app still checks the case of the run that comes back and says so if it is ever another case.

## Update 26

A CA can sign off the rules. The new Rules page lists every rule version the engine applies, by workflow, with its basis in words, its parameters and the hash of those parameters. A CA of the firm signs off a version with a reference (never a name) and a tick that the basis and parameters were read; the service records the day. Each of the firm's cases records the sign-off from its next run, so the run hash changes and the rule's figures stop saying "Awaiting CA confirmation"; a run made before keeps what it had. Withdrawing asks first, and the firm's list of sign-offs keeps the withdrawn one.

The run page says which of its rules await a sign-off and links to them. When the firm's sign-offs have changed since the run (confirmed, withdrawn, or confirmed again by another CA), it says so and offers to run the case again; the new run's banner says why it was made. The evidence drawer names who confirmed each rule.

A case's latest run is now the run its inputs gave last (`latest_run` from the service), not the last one made: withdrawing a sign-off or a decision gives an earlier run again, and that run is then the latest.

Checked in a browser against the service on the synthetic F&O case: the notice and its link landing on PNL-FIFO; a name refused as the CA reference and the review tick required; the sign-off recorded; the run offering a new run, which showed PNL-FIFO confirmed by CA-01 and TURNOVER-ICAI still waiting; the evidence drawer naming CA-01; withdrawal kept in the list; running again giving the first run back, marked Latest on the case page; both themes; 390 and 1280 pixels wide, with no sideways scrolling.

## Update 27

Every run now checks that the case's files are one person's. Under the figures, a Holder line says what the check found: every file that names its holder names the same one (with how they are linked, such as by name or PAN), the files name different holders (E17), or ArthTrace could not confirm one holder (E18, or nothing to compare). "Where each file names its holder" lists each file's places, such as PAN (page 1, line 2), and never a value: the engine keeps none, so the CA reads the value in the file. The two new exceptions open in the drawer like the others, pointing at the lines that differ.

Checked in a browser against the service: a ledger with its client's bank statement (one holder, linked by name), and with another made-up client's (E17 at both name lines, with a note recorded on it); both themes; 390 pixels wide, with no sideways scrolling.

## Update 28

A bank statement or a dividend schedule in ArthTrace's template can be uploaded as an Excel workbook (`.xlsx`). The service reads it, and the screens show it as they show a CSV: each line at its row, with its cells as the workbook holds them (5000 where the CSV writes 5000.00). A workbook locked with a password is refused with the service's words, and no password is asked for, since ArthTrace does not unlock workbooks: the refusal says to save a copy without one (`tests/uploads.test.ts`). No screen changed.

## Update 29

A firm can read a bank's own download once a CA has mapped its layout (`POST /firms/{firm}/maps` in the service). The uploader then accepts the bank's file, as every file is checked as a run reads it, and a bank line's evidence shows its row with the cells under the bank's own titles, as printed (5,000.00, 2,05,000.00 Cr). A run's response lists the maps that read its files (`maps`). No screen changed: the screen where a CA builds a map from a refused upload comes next.

## Update 30

A CA builds a map on screen, from the file the uploader refused. In a ledger-against-the-bank case, a bank's CSV file or workbook that no reader knows is refused as before, now with "Teach ArthTrace this layout". The panel shows the file's rows as the engine reads them (`POST /firms/{firm}/maps/preview`). The CA clicks the row with the column titles, picks the column for each field, with the first values under each pick shown beside it, then the date format, the number style, the order of the lines and the row the table ends at, and names the map. Nothing is chosen for the CA, and the formats offered are the engine's own (`formats` in `GET /firms/{firm}/maps`).

"Try the map" reads the file as a run would (`POST /firms/{firm}/maps/check`): each line's date, amounts and balance, the opening and closing balances, and whether every balance follows from the one before; or why the map does not fit; or the first row it refuses, naming the bank's column. Only a map that read the file can be confirmed, with the CA's reference and a tick that the lines were compared with the statement. The file is then sent again, and the case runs with the map. A change after a try asks for a new try.

The Maps page (`/maps?firm=`) lists each map in use, part by part, with its hash and who confirmed it, every version the firm recorded, and Withdraw. `lib/maps.ts` builds the map and says what is still missing; the engine checks the rest. Not yet: a header row with an untitled column between titled ones cannot be mapped (the panel says so when such a row is chosen), and a bank's PDF statement cannot be mapped at all.

## Update 31

The panel that teaches a layout builds dividend maps too. In a Schedule FSI case, a list of dividends no reader knows, such as a broker's report or the firm's own register as a CSV file or a workbook, is refused with "Teach ArthTrace this layout", and the panel asks for the dividend's fields: payment date, payer, ISIN, country, gross amount, tax withheld and, where the file prints it, currency. Where it prints none, the panel asks for the one currency every dividend is paid in, never rupees. A dividend map has no order and no balance marks, so the panel does not ask for them. "Try the map" shows each dividend and the gross and tax by currency (`totals` and `summary` from `POST /firms/{firm}/maps/check`, which now names the map's `kind`). `lib/maps.ts` holds what each kind of map names (`KINDS`), and the uploader offers the kind its workflow reads (`teachableKind`).

## Update 32

Excel 97-2003 workbooks (`.xls`), which many banks still send, upload like `.xlsx` ones: the bank statement and dividend templates, and a bank's or a broker's own download read through a map. The panel that teaches a layout previews an `.xls` file's rows, names it an Excel 97-2003 workbook with its sheet, and the uploader offers teaching for a refused `.xls` file as for any other. A web page or an Excel 2003 XML file saved under a spreadsheet's name is refused at upload and at preview, saying what it is and to save a copy as `.xlsx` or CSV. No screen changed otherwise.

## Update 33

A bank's PDF statement, or a broker's dividend report in PDF, reads through a map that says `"form": "pdf"`, once a CA records it for the firm through the service (`POST /firms/{firm}/maps`): from then on a case takes the PDF at upload, and its run cites each line by its page and its line on the page. No screen changed. The map check (`POST /firms/{firm}/maps/check`) now says which form it read and names a PDF's pages: `header_page` and `end_page`, `pages` beside `rows` for the first and last lines, and `skipped`, each line the map's skip texts passed over, with its page and text. Every tried line carries its `page`, null for a CSV file or a workbook. The preview still refuses a PDF, saying its map is written as JSON for now: teaching a PDF's layout on screen is not built yet.

## Update 34

A bank's PDF statement is taught on screen like a download. When a case refuses a PDF no reader knows, "Teach ArthTrace this layout" opens the panel on it: the PDF's lines by page and line (`POST /firms/{firm}/maps/preview`), each split where its columns are. The CA clicks the header line and ticks "The titles take two lines" when the line below belongs to it; the service then splits every line under that header into its columns (the same preview with `header_page`, `header_line` and `header_below`), so the samples beside each field, the side markers and "Ends the table" work as for a CSV file. A row's "Pass over" adds its first text to the lines the map passes over, which can also be typed under the formats (for a CSV file or a workbook too); the CA ticks the text columns whose values wrap onto the line below, with a count of the lines that have text in that column alone. The try names pages and lines and lists the lines passed over. A password-protected PDF: the panel asks for its password, holds it in memory for that file and sends it with each read; once a CA confirms the map, the file is sent again with it, once. Nothing keeps it.

## Update 35

No screen changed. GitHub now runs the engine's and the service's tests on Windows too, beside the Linux jobs: design partners will run ArthTrace on their own machines, mostly Windows, and the same files must give the same run ID there. The Windows job reports without failing the run until it has passed once. A `.gitattributes` file keeps line endings as LF on every checkout, and the service's own records are written with LF on every machine.

## Update 36

A dividend report that lists each dividend's tax on a row of its own, as some brokers' activity reports do, is taught on screen like any other: for a dividend list, the panel's amounts switch now offers "Gross and tax columns" or "Tax on rows of its own". The second names an amount and a type column; the CA gives each marker in the type column its meaning (a dividend, the tax withheld on one, or something else to pass over) and says whether a tax row prints the tax as a negative or a positive amount, beside the amount column's values. The map sends `types` and `tax_sign`, and the Maps page describes them. Each tax row pairs with the dividend of the same date, ISIN and currency; the try shows the paired dividends and the totals by currency. The Windows test job is now required.

## Update 37

A bank's "Excel" download that is really a web page saved under an .xls name is read now, through a map of its layout, instead of being refused. The service's preview gives it as `form` `html`, with no sheet, and the panel that teaches a layout says "Web page saved as a spreadsheet". Its rows are numbered down the page, as the engine numbers them for every citation, and its columns are lettered as Excel shows them. Nothing else on the screens changes: the file uploads, is refused while no map knows its layout, and is taught, tried and confirmed like a CSV file or a workbook.

## Update 38

The engine reads a scanned PDF through a reading that OCR made once and the case keeps (`arth ocr`, with Tesseract), and a run that reads one raises E19 for a CA to check its figures against the scan. The screens do not take a scan yet: the service refuses a scanned PDF at upload, as before, and its message now says how ArthTrace reads one. Uploading a scan and checking its reading on screen come next.

## Update 39

A scan can be uploaded on the screens. The service reads it with OCR at upload, on a computer with Tesseract, and keeps the reading and the scan with the case whether or not the file is added; a refused scan offers Check the scan's reading. The panel shows each line of the scan as scanned, a strip of the page, with the words OCR read set under their boxes in the monospaced face, where a stray space or a missing dot shows; words a space apart run together as the line reads, and each column stays under its own box. Words OCR was unsure of are marked on the scan and under it, the lines holding one are shown first, and a refusal that names a page and line jumps to it. The CA corrects a word, takes in the next word to join two OCR split, drops one, or takes a saved correction back; nothing reaches the case until it is saved with the CA's reference, and the service checks every correction as a run does. A refused scan is then sent again and read through the corrected reading. On a computer without Tesseract, a refused scan offers to take a reading made with arth ocr elsewhere. The map screens read a scan through its case's reading, and E19 has its plain words on the exception list.

## Update 40

The evidence shows the row that gave a dividend's tax, where the statement lists the tax on a row of its own, as some brokers' activity reports do. The service's evidence for a dividend's conversion and for its tax gives that row as `tax_source`, beside the dividend's own row, with its file, place and cells. On screen, the tax's panel says which row of which file the tax was read from and how it was paired with the dividend (by its pay date, ISIN and currency), and Source lines and rate row shows both rows, the dividend's and the tax's, above the rate row. ISIN and type cells are highlighted with the other cells the engine reads.

## Update 41

ArthTrace runs as one program on a CA firm's computer, the first step to installing it there. Built with `ARTH_EXPORT=1`, the screens are plain files in `web/out`; the service's new command, `arthtrace`, shows them at `/` and its API under `/api` on one address that listens on that computer only (`127.0.0.1`, port 8710 or the next free one), opens the browser once it answers, and keeps cases in its data folder. A run's page moved to `/runs/?id=` and a case's to `/cases/?id=`, so no page needs a server; the old addresses move to the new ones, in the one program and under `next start`, which still works as before. The demo now starts the one program. CI's web job builds the screens as plain files and checks the one program shows every page and the API, and the uploader's scan check and the evidence drawer were tried through it in a browser.

## Update 42

The Windows zip. `packaging/build_bundle.py` builds the folder a CA firm unzips and starts: a standalone Python (python-build-standalone, as uv installs it) holding ArthTrace and the exact versions in `service/uv.lock`, the screens built as plain files, `ArthTrace.bat`, a note for the firm and `BUILD.txt`, which names the commit and every package; what it never runs (Tk, IDLE, Python's tests, pip, C headers) is left out. A double-click on `ArthTrace.bat` starts `arthtrace` with the folder's own Python, keeps cases in `ArthTrace data` in the user's folder, and opens the browser; nothing is installed, and nothing needs administrator rights. CI's new `windows-zip` job builds it on Windows, starts it through `ArthTrace.bat` as a double-click does, checks the screens, their scripts, a run's page, the service and a case kept in the data folder with `packaging/check_bundle.py`, and keeps the zip as the run's artifact for 30 days. The same build and check passed here on Linux.

## Update 43

Versions. Pushing a tag such as `v0.1` on a commit of `main` makes a version for CA firms (`.github/workflows/release.yml`): CI checks the commit is on `main`, builds the Windows zip from it, starts it as a double-click does, and keeps it on the version's release page for good, named `ArthTrace-v0.1-windows.zip`, with its SHA-256 in the page's notes. A tag with a hyphen, such as `v0.1-rc.1`, makes a pre-release to try first. The zip's build now lives in one script, `packaging/build_zip.sh`, which both the release and the `windows-zip` job on every push run; given a version, `BUILD.txt` and the zip are named for it, and a name that is not a version is refused.

## Update 44

The first start. On a copy with no firm reference yet, the new case page asks for it once: a short code, such as FIRM-001, checked as the service checks it (2 to 40 letters, digits, dots, dashes or underscores; never a name, which has a space; never a PAN or SAMPLE), with the reason in plain words when it is refused, the field focused and the reason read with it. Beside it, the one new element of the design: a filing label, in the shape of a case folder's tab, showing how each case will be filed, firm reference / client reference / tax year, the firm's part filled as it is typed. Save and start a case keeps the reference in the data folder (`settings.json`, through `PUT /settings`), where it stays after a restart, and opens the new case page with focus on it; the case form starts with that reference, and the Rules and Maps pages show that firm when the address names none. Open the sample case asks the service to make and run the sample case (`POST /samples/itr3_fno`): the test pack's seeded tradebooks, shipped inside the service, filed under the firm reference SAMPLE so a sign-off tried on it never reaches the firm's cases, then opens its run. A link that continues a case (`?case=`) skips the first start. The new Settings page, at the foot of the sidebar, changes the firm's reference, saying first that sign-offs and maps stay with the old one, and shows the data folder.

Checked through the one program on an empty data folder in a browser: errors and their focus, the sample's run, saving, the case form, Settings, keyboard order and focus ring, 720 and 390 pixel windows with no sideways scroll (720 is 1440 at 200% zoom), and the dark theme. The audit's one failure was older than this update: a form field's border, all that shows where the field is, was 1.49:1 against its surface. Fields and the segmented control now take `--border-control`, 3.35:1 in the light theme and 3.54:1 in the dark (WCAG 1.4.11). The text this update adds is 5.71:1 or more in both themes. The Windows zip's start check now also saves a firm reference and runs the sample case, so a zip whose engine cannot run in its own Python, or that lacks the sample's files, fails CI.

## Update 45

The Cases page lists every case in the data folder, from the service's new `GET /cases`, instead of the cases opened in one browser: a CA who clears the browser's history, or uses another browser, still finds every case. Each row gives the client reference and case id, the workflow, tax year, firm, when the case last changed, and its next step in the order a case is made: Needs consent, Needs source files, Not run yet, N exceptions to decide, or Every exception decided (No exceptions when the run raised none), the last two opening the latest run. Open exceptions are those with no decision in the latest run, as that run's exception list counts them. Search takes part of a client reference or the start of a case id; Firm, Workflow, Tax year, Next step and Files narrow the list, each shown only when the cases differ in it, and the filters stay in the address, so Back from a case returns to the same list. A line above the table says how many cases are shown, read out as it changes, with one click to every case that has exceptions to decide. With no cases, the page offers Start a case and Open the sample case. The sidebar's Recent cases is now Cases. Cases now keep when they were made and last changed; one made before shows when its file last changed.

Checked through the one program in a browser on eight made-up cases in every state, two firms beside the sample's, two years, two workflows and one case marked real (with no files): each filter and the search, Back from a case, the count's button, an empty data folder with the sample case opened from it, keyboard order, the dark theme, and 720 and 390 pixel windows, where the page never scrolls sideways and the table scrolls inside its own box with every value whole.

## Update 46

Backups. Settings has a Backups section: Download a backup gives one zip of the data folder (the service's `GET /backup`), every case with its files and readings, every run, every firm's sign-offs and maps, and the settings, with each file's SHA-256 in its `backup.json`; the page says it holds the clients' files, to be kept as safely as the files themselves. Restore takes a chosen backup, which the service checks whole before anything is written: each file against its SHA-256, and each path against the places a data folder has, so a damaged zip, a zip that is not a backup, or one naming a path outside the data folder is refused with its reason. The page then says when the backup was made and what it holds, what restoring adds, what is here already, and what stays as it is: this computer's own firm reference, sample case and runs. A case, or a firm's sign-offs or maps, that is here with other contents is a clash: the page names each one, restores nothing, and says how to restore into a new data folder instead. Restoring writes each file whole, never changes one already here, and restoring the same backup again changes nothing. The first start links to Restore, for a firm moving ArthTrace to a new computer. The Windows zip's start check now also makes a backup and checks it against the same folder.

Checked through the one program in a browser: a backup downloaded from Settings on eight made-up cases, checked against the same folder (nothing to restore), a file that is not a zip refused, then on a new, empty data folder Restore a backup from the first start, the check, Restore 8 cases, the Cases page listing all eight and the first start gone (the backup's firm reference came with it), and a clash once one case had consent recorded on the new computer; keyboard order, the dark theme, and a 390 pixel window.

## Update 48

Scans on Windows. The engine now finds Tesseract where its Windows installer puts it (Program Files, or a user's own Programs folder) when it is not on the PATH, as after a firm runs the installer from UB Mannheim, the build Tesseract's own documentation lists; `ARTH_TESSERACT` can name it anywhere, and a refused scan says how to install it on that computer's system. Settings has a Reading scans section, from the service's new `GET /ocr`: scans are read by which Tesseract, in English, and where it was found, or why they cannot be read yet and how to install it, with the installer's page on Windows and Check again, which asks Tesseract afresh, so an install shows without a restart. Tesseract is not carried in the Windows zip: its Windows build brings libraries under the GPL and LGPL, which a firm accepts when it installs them itself. CI's new `windows-ocr` job installs it so on Windows, from the installer and the English data pinned by SHA-256, and has the engine find it off the PATH and read the test pack's scan.

## Update 49

This copy. The engine now finds LibreOffice where its Windows installer puts it (`Program Files\LibreOffice\program`), as it finds Tesseract since update 48, so a firm that installs LibreOffice from libreoffice.org gets the formula check on each working paper with no change to the PATH; `ARTH_LIBREOFFICE` can name it anywhere. Settings' Reading scans section is now Tools on this computer: whether Tesseract reads scanned PDFs and LibreOffice checks working papers' formulas on this computer, which program and from where, and for each one missing why and how to install it, with the installer's page on Windows and Check again. A new section, This copy, shows the version and the commit the copy was built from (from its `BUILD.txt`), the engine, Python and system, and how many cases and runs the data folder holds, with Copy the support report. The report is shown whole below the button: versions, the system, the tools and the counts, and never a client's name, reference or file, the firm's reference or the computer's user name, whose folder is written as ~. Where the browser will not copy, the report is selected for Ctrl+C and the page says so. Both sections come from the service's new `GET /about`, asked once for the two; `GET /about/report` gives the report alone as plain text. The Windows zip's start check now also checks that the copy names the build in its `BUILD.txt` and that its support report counts the check's two cases with neither reference in it.

Checked through the one program in a browser: both tools found, both missing with the installers' pages and Check again finding them, the report copied exactly as shown, a browser that refuses to copy, keyboard order and focus, the dark theme, and 720 and 390 pixel windows with no sideways scroll, where the report's box grows to show it whole.

## Update 50

Only ArthTrace's own pages use it. The program listened on the firm's computer only, but a website open in the same browser could still reach that address. Checked in a browser on the version before this update: a page from another site sent a change that made a case in the data folder, and showed ArthTrace's Settings inside a frame of its own, where a decoy could steer a click. The service now refuses a request that does not name this computer as its host (127.0.0.1, localhost or ::1), so a website that points a name of its own at this computer (DNS rebinding) reads nothing; refuses a change from any page but ArthTrace's own address or the screens' dev server, so a form or script on another site changes nothing, while a script on this computer, which names no page, goes through; and says in every answer that only its own pages may frame it. The same page from the other site, tried again: its change was refused and made nothing, and the frame stayed empty. The Windows zip's start check now also tries each of the three.

Checked through the one program in a browser that every screen still works from its own pages: the first start, saving the firm's reference, the sample case, Settings, a backup downloaded and checked, and a restore on a new data folder from the first start.

## Update 51

Deleting a case. A case's page ends with Delete this case, which says what deleting takes from the computer: the case, its files, its runs and their working papers, with no undo, while a backup made before keeps its copy. The button opens a short form that asks for the case's client reference, typed as the case has it; Delete case SYN-101 stays off until it matches, and Keep the case closes the form and puts focus back on the button. Deleted, the case goes from the Cases page and from the browser's recent cases, and a toast says what went. The service's new `DELETE /cases/{id}?confirm=` deletes only when confirm names the client reference. It first renames the case's folder and each of its runs' to a hidden name, so on Windows a file another program holds open, such as a working paper open in Excel, stops the delete before anything goes, and the page says to close it and delete again; then it removes the hidden folders, waiting out a brief hold by an antivirus scan. A delete stopped part way, as by a power cut, is finished at the next start, and nothing lists, counts or backs up its hidden folders meanwhile. The Windows zip's start check now deletes the sample case and checks that nothing of it is left.

Checked through the one program in a browser on made-up cases: the notice, the form opening with focus on the field, the reference typed wrong and in the wrong case, Keep the case, a held file's refusal, the delete, the Cases page and the data folder after, the deleted run's page, keyboard only, the dark theme and a 390 pixel window.

## Update 52

The brand. The screens now wear the website's brand, so the program a firm runs and the site it first sees are one company: ultramarine for the brand and every action, teal for what is checked and done (as "built" is on the website), ink on paper, and an ultramarine sidebar in both themes, with the logo's mark on a white tile, ArthTrace set in Unbounded and "Financial evidence infrastructure" under it. Page titles are set in Unbounded, text in Instrument Sans and figures in JetBrains Mono, all three self-hosted in `app/fonts` with their licences. Neither of the new faces for text and figures has ₹, so ₹ alone still comes from Inter and IBM Plex Mono, each file as published; the mono one has the same 0.6em width, so a column of amounts stays aligned. The browser tab shows the logo's mark (`app/icon.png`, in place of the A). Every colour pair is in the contrast table above, WCAG AA in both themes, and a focus ring in the sidebar is white. Two fixes on the way: the menu button meant for narrow windows also showed beside the sidebar on a wide screen (`.btn` came after `.menu-button` and won), and the logo link's spoken name now holds the words it shows (WCAG 2.5.3).

Checked through the one program in a browser on a new data folder: the first start, the new case form, the sample case's run (still 31ab87fe0c45beaa) and its evidence panel, Cases, Settings and Rules, both themes, the collapsed sidebar, and a 390 pixel window with the navigation open and no sideways scroll. An automatic accessibility check found nothing on any of the twelve screens, and the run's page loads the ₹ face for figures.

## Update 55

Banking and Settlement's first workflow on the screens: a payment gateway's settlements against the bank. New case lists it as "Settlements against the bank", and its consent step asks for the purpose the engine declares for it, reconciling the client's payments (`payment_reconciliation`), with the data categories gateway settlements and bank statements; every other workflow still asks for a tax working paper. A run shows how the money flowed (payments, the gateway's fees and the tax on them, refunds, chargebacks and adjustments, to the net the lines give and the net the report gives), each settlement status, and bank money in that no settlement paired, each figure with its lines behind it. A settlement opens to its lines in the report and the bank line it paired with, each with its source line, and says how they paired: by its UTR, or by its amount and date. The exception list has plain words for E20 to E23. The empty case list offers the settlements sample beside the F&O one, and its heading no longer skips a level (an automatic check had found h1 followed by h3 there).

Checked through the one program on a new data folder: the empty case list, the settlements sample's run, the drawer from a figure to a settlement and its pairing, the exception list, a new settlements case's consent step, both themes and a 390 pixel window. An automatic accessibility check found nothing on any of them, and nothing scrolls sideways.

## Update 56

A correction of name, with no change on the screens: the settlements workflow is the first of Banking and Settlement, the module the plan gives settlement verification and payment-to-bank matching, not of Payment Assurance, which verifies an approved payment against what the bank executed. Update 55's notes, the engine's and the service's descriptions and the README now say so, and the website shows Banking and settlement in development with this workflow, five workflows in all and 1,010 tests.

## Update 57

Payment Assurance's first workflow on the screens: a company's approved payments against its bank's payment report. New case lists it as "Payments against approvals", and its consent step asks for the purpose the engine declares for it, checking the client's payments against their approvals (`payment_assurance`), with the data categories approved payments and bank payment reports. A run shows the flow from the approved total to what the bank paid (what is not paid, not due yet or held as ambiguous, each payment paid again, what paid lines differ from their approvals, and paid lines no approval covers), then the payments paid as approved, paid with a difference and paid more than once, and the lines the bank rejected or returned, each figure with its payments or lines behind it. A payment opens on its approval and every line the bank's report gives for it, a rejected try and a second payment included, with how they paired (by payment id, or by account and amount) and what differs in words. The empty case list offers the payments sample beside the other two, and the exception list words E24 to E32.

The website shows payment assurance's first workflow (approved payments and the payments checked against them on the map of the engine), six workflows in all and 1,058 tests. GitHub's test jobs now use the versions of its actions that run on Node 24, as GitHub asked.

The note for a run whose files name no holder now says only that, as the engine does: approved payments and bank reports print accounts, so "none of these files prints an account" was not true of them.

Checked through the one program on a new data folder: the empty case list, the payments sample's run, the drawer from a figure to a payment and its bank lines, a line's source row, a payment that could pair two ways, the exception list, a new payments case's consent step, both themes and a 390 pixel window. An automatic accessibility check found nothing on any of them, and nothing scrolls sideways.

## Update 58

Maps for payment files. A company's approved payments as its ERP exports them, and its bank's report of the payments it made as the bank gives it, are read through maps the firm's CA makes once, as bank statements and lists of dividends already are. A refused file that could be either offers both: "Map it as an approved payment list" and "Map it as a bank payment report". The builder asks for the columns each needs, and for a report's status column, what each of its markers means: paid, rejected or returned. An ERP that does not export who prepared each payment, or the account each is paid from, is mapped without those columns: the tried map says in a warning that a run cannot check E24 or E32, and the engine leaves those checks out for its payments. The tried map lists the payments with the days each is to be paid, or the bank's lines with their statuses.

The builder's guidance now names each kind's own rows and examples (a payment, Total, a batch's subtotal) where it named a bank statement's. Its result tables scroll in a frame that takes keyboard focus, the column of row actions in the file's rows has a name for screen readers, and the Maps page's copy buttons now have "Copy JSON" in their names, as they show.

Checked through the one program on a new data folder: a payments case refused Example ERP's export and Example Bank's report; each was mapped on screen, tried and confirmed by CA-01; both files were added; and the run read 8 approved payments and 8 bank lines with no finding, as the template case does. Then at phone width in the dark theme: a renamed column refused, both kinds offered, and the builder tried without the optional columns. The accessibility check found nothing on any screen, light or dark, at 1440 or 390 wide, and nothing scrolled sideways.

The website says that payment assurance reads an ERP's export and a bank's report in their own layouts once each is mapped, and counts 1,088 tests.

## Update 59

Maps for settlement reports. A payment gateway's own settlement report, as its dashboard exports it, is read through a map the firm's CA makes once, as payment files and bank statements already are. A settlements case that refuses a file offers both kinds it reads: "Map it as a settlement report" and "Map it as a bank statement". The builder asks for each line's id, date, amount, fee and settlement, and for what each line gave its settlement or took from it: debit and credit columns, or one net column, below zero for what a line took. With a type column, the CA says what each of the gateway's words means: a payment, a refund, a chargeback or an adjustment. Without one, every line reads as a payment. The tried map lists each line with its type, settlement and net, and says how many settlements give a UTR; one without pairs with the bank by amount and date.

Switching between debit and credit columns and one net column no longer clears what the CA chose for each type, since a settlement report's types stand on their own, as a payment report's statuses do. The Maps page now names every kind of file a firm can map, and says the uploader asks which kind a file is when a case reads more than one. The bank payment report's tried map now says a run cannot check for a payment from another account, in the words the approved list uses.

Checked through the one program on a new data folder: a settlements case refused Example Gateway's export; it was mapped on screen with one net column and the gateway's own words for each type, tried and confirmed by CA-01; the bank statement was added; and the run read 17 lines in 4 settlements, each paired with its bank line, with no finding, as the template case does. Then at phone width in the dark theme, a debit-and-credit export with a renamed column was refused, mapped and tried. The accessibility check found nothing on any screen, light or dark, at 1440 or 390 wide, and nothing scrolled sideways.

The website says a gateway's settlement report is read in its own layout once mapped, and counts 1,118 tests.

## Update 61

The AIS against the tradebooks on the screens. New case lists it as "AIS against the trades", and its consent step asks for the purpose the engine declares for it, the client's tax working paper (`tax_working_paper`), with the data categories broker statements and tax statements. A run counts the AIS's sales, the tradebooks' delivery sales, the sales found on both sides, the AIS's sales no file of the case shows (E33), the delivery sales the AIS does not list (E34), those that could pair more than one way (E16), and the AIS's sales of a fund's units. Its figures show what the AIS records at its values, then found, not found and ambiguous; the delivery sales at the prices they sold for, then found in the AIS and not in it; and, for the sales found on both sides, the AIS's values less the trades', which is shown and never raised, since the AIS's value is often an estimate at a day's price. A sale opens on the AIS's row beside the sale trades it was found as, each at its row in its own file, with how they paired (by ISIN and quantity). The trades' prices show at two places when that loses no digit. The empty case list offers the AIS sample beside the others, and the exception list words E33 and E34.

The AIS's own download is read through a map the firm's CA makes once. The department publishes no layout for it, so ArthTrace ships none: a refused file offers "Teach ArthTrace this layout", the builder asks for the sale date, ISIN, quantity and sale value, and for the security, its class, the cost, the information code and who reported it when the file gives them, and the currency is fixed at rupees. The tried map lists each sale with its ISIN and quantity, and says how many sales and securities it read and how many sell a fund's units.

The builder's file preview showed the rows it will not read at 55% opacity, which measured 4.13:1 against the background in the accessibility check; they now use the third text colour, which passes.

Checked through the one program on a new data folder: the empty case list, the AIS sample's run, the drawer from a figure to a sale and the trades it was found as, a trade's source row, the exception list, and an AIS-style download refused, mapped on screen, tried and confirmed by CA-01, with the run on it giving the template case's counts exactly. Then both themes and a 390 pixel window. The accessibility check found nothing on any screen, and nothing scrolled sideways.

The website shows the AIS's sales of securities as built, with the AIS checked against the trades on the map of the engine, seven workflows in all and 1,146 tests.

## Update 62

Tax deducted at source against the bank on the screens. New case lists it as "Tax deducted against the bank", and its consent step asks for the purpose the engine declares for it, the client's tax working paper (`tax_working_paper`), with the data categories tax statements and bank statements. A run counts the lines of tax deducted, the deductors, the interest and dividend lines compared with the bank and those found there, the lines Form 26AS does not mark final (E35), the interest and dividends with no bank credit (E36) and those that could pair more than one way (E16). Its figures show the tax deducted and the TDS deposited as Form 26AS gives them, the TDS deposited on lines marked final, the tax deducted on lines not marked final, and the tax Form 26AS does not show as deposited; the interest, dividends and other payments with tax deducted, before the tax; and the interest and dividends found in the bank, with no bank credit and ambiguous, at their net. A line opens beside the bank credit it was found as, each at its row in its own file, with how they paired (by net amount and date), and says when Form 26AS does not mark its tax final. The empty case list offers the tax deducted sample beside the others, and the exception list words E35 and E36.

A download of Form 26AS whose rows each name the deductor is read through a map the firm's CA makes once. A refused file in such a case offers both kinds the workflow reads: "Map it as a Form 26AS download of tax deducted" and "Map it as a bank statement". The builder asks for the deductor, its TAN, the section, the date of payment or credit, the amount paid and the tax deducted, and for the status of booking, the date of booking, the TDS deposited and the remarks when the file gives them; the currency is fixed at rupees. The tried map lists each line with its deductor, TAN, section, status and amounts, and says how many deductors it read, how many lines are interest or dividends, and how many are not marked final.

The evidence drawer shows a found pair, a sale or line not in the files, a delivery sale not in the AIS and a line with no bank credit in their own colours now, where they were plain.

Checked through the one program on a new data folder: the empty case list, the tax deducted sample's run, the drawer from a figure to a line and the bank credit it was found as, the bank line's source row, a pairing that could go two ways, an exception, and a Form 26AS-style download refused, mapped on screen, tried and confirmed by CA-01, with the run on it giving the template case's counts exactly. Then both themes and a 390 pixel window. The accessibility check found nothing on any screen, and nothing scrolled sideways.

The website shows Form 26AS's tax deducted as built, with tax deducted checked against the bank on the map of the engine, eight workflows in all and 1,177 tests.

## Update 63

No screen changes. The engine gains `arth layout`, which prints a file's column titles and the kind of each value, never a value, a name or the file's name, so a real download in a layout ArthTrace does not read yet, such as a client's AIS or Form 26AS, can be shown to its maintainers without the file (see the README, "Showing a new layout without its values"). A locked PDF or zip asks for its password at a prompt and keeps it nowhere.

The website's security section says a new file layout reaches ArthTrace as its column titles and the kind of each value, never a value, and the site counts 1,255 tests.

## Update 64

No screen changes. Form 26AS as TRACES gives it is read as downloaded: the text file, its columns split at ^, or the HTML view saved from the browser. The engine finds Part I by the titles its tables print, each deductor's row with its totals and the lines under it, checks that each deductor's lines add up to those totals, and passes over every other part. A case of tax deducted against the bank takes the download with no map: the uploader takes it as it takes any file, and each line opens at its own row of the download. The reader is built from public descriptions of the statement and tested on made-up files only, so a real download is checked once with `arth layout`.

The website counts 1,270 tests.
