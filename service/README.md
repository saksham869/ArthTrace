# ArthTrace service

A small API around the engine, for the demo screens. The calls follow the Engine Spec's internal API.

```bash
cd service
uv run arth-service        # http://127.0.0.1:8000, with interactive docs at /docs
uv run pytest -q           # the API end to end, on the test pack
```

Cases and runs live in `~/arth-private/service`, or wherever `ARTH_DATA` points. The service refuses a data folder inside the repository, because client files never go there.

| Call | Does |
|---|---|
| `POST /cases` | Create a case for a client reference and year, marked `real` or `synthetic` |
| `POST /cases/{id}/consent` | Record consent; runs are refused without it |
| `POST /cases/{id}/documents` | Upload files; the same file twice is refused |
| `POST /cases/{id}/runs` | Run the engine; returns counts, figures and the formula check |
| `GET /runs/{id}` | The same summary for a finished run |
| `GET /runs/{id}/exceptions` | The exception list, each open or decided |
| `GET /values/{id}/evidence` | The trail behind a figure (its matches and rule), or behind one match (its two trades and their file rows) |
| `POST /exceptions/{id}/decisions` | Record the CA's decision; it is an input, so it starts a new run |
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
