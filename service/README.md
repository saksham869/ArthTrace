# ArthTrace service

A small API around the engine, for the demo screens and for other systems. The calls follow the Engine Spec's internal API. It runs every workflow the engine has: ITR-3 for an F&O trader (the default, which the screens use) and Schedule FSI for dividends from abroad.

```bash
cd service
uv run arth-service        # http://127.0.0.1:8000, with interactive docs at /docs
uv run pytest -q           # the API end to end, on the test pack
```

Cases and runs live in `~/arth-private/service`, or wherever `ARTH_DATA` points. The service refuses a data folder inside the repository, because client files never go there.

| Call | Does |
|---|---|
| `GET /workflows` | The workflows this engine runs: what each reads, and the reference data it needs |
| `POST /cases` | Create a case for a client reference, year and `workflow` (default `itr3_fno`), marked `real` or `synthetic` |
| `POST /cases/{id}/consent` | Record consent; runs are refused without it |
| `POST /cases/{id}/documents` | Upload files; a file the case's workflow cannot read, or the same file twice, is refused, with each reader's reason. A password-protected PDF comes with a `password` field: the service keeps an unlocked copy and the locked file's hash, and never stores the password |
| `PUT /cases/{id}/references/{kind}` | Upload the case's reference file of that kind, such as `sbi.tt_buying_rates`; it is read before it is kept, and replaces any earlier one |
| `DELETE /cases/{id}/references/{kind}` | Take it out again |
| `POST /cases/{id}/runs` | Run the engine; returns counts, figures and the formula check |
| `GET /runs/{id}` | The same summary for a finished run |
| `GET /runs/{id}/exceptions` | The exception list, each open or decided, with the records it sets aside in this run (`set_aside`) |
| `GET /values/{id}/evidence` | The trail behind a figure (its matches or conversions, and its rules), or behind one of those (its trades or dividend, their file rows, and the rate file's row) |
| `POST /exceptions/{id}/decisions` | Record the CA's decision; it is an input, so it starts a new run. Accepted and noted leave the engine's treatment as it is; rejected reverses it, so a duplicate the check set aside is counted (or lines repeated inside one file are counted once) |
| `POST /runs/{id}/export` | The evidence pack: working paper, manifest, its hash and the records |

A run's ID is the first 16 characters of its manifest hash: the same inputs give the same run, and a run never changes once written. Every figure says whether its rule is awaiting CA confirmation.

## Try it on the test pack

With the service running, in a second Terminal, from the repo folder:

```bash
curl -s -X POST localhost:8000/cases -H 'content-type: application/json' -d '{"firm_ref":"FIRM-DEMO","case_ref":"SYN-001","tax_year":"2025-26","origin":"synthetic"}'
curl -s -X POST localhost:8000/cases/38873fcc8f3073f7/consent -H 'content-type: application/json' -d '{"notice_version":"synthetic-v1","purposes":["tax_working_paper"],"data_categories":["broker_statements"],"given_at":"2026-12-12T10:00:00+05:30","channel":"synthetic test pack"}'
curl -s -X POST localhost:8000/cases/38873fcc8f3073f7/documents -F files=@testpack/out/seeded/tradebook-EQ-2025-26.csv -F files=@testpack/out/seeded/tradebook-FO-2025-26.csv
curl -s -X POST localhost:8000/cases/38873fcc8f3073f7/runs
```

The case ID is the same every time for that firm, client reference and year. The last call prints the run, with its figures and their evidence IDs.

## The dividend workflow, on made-up files

```bash
python3 testpack/fsi_samples.py
curl -s -X POST localhost:8000/cases -H 'content-type: application/json' -d '{"firm_ref":"FIRM-DEMO","case_ref":"SYN-FSI-001","tax_year":"2025-26","origin":"synthetic","workflow":"fsi_dividends"}'
curl -s -X POST localhost:8000/cases/0ce8b3b371eb48a7/consent -H 'content-type: application/json' -d '{"notice_version":"synthetic-v1","purposes":["tax_working_paper"],"data_categories":["foreign_income_statements"],"given_at":"2026-12-17T10:00:00+05:30","channel":"synthetic test case"}'
curl -s -X POST localhost:8000/cases/0ce8b3b371eb48a7/documents -F files=@testpack/out/fsi/dividends.csv
curl -s -X PUT localhost:8000/cases/0ce8b3b371eb48a7/references/sbi.tt_buying_rates -F file=@testpack/out/fsi/sbi-tt-rates.csv
curl -s -X POST localhost:8000/cases/0ce8b3b371eb48a7/runs
```

The run's figures are the rupee dividends by source country (US 13,261.18, GB 8,420.00, total 21,681.18). Each figure's evidence lists its conversions, and each conversion leads to its row in the dividend schedule and its row in the rate file. The screens still show ITR-3 cases only.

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
