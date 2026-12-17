# ArthTrace screens

Thin Next.js pages on the service API, for both workflows: upload, the figures (Schedules BP and CG for F&O, Schedule FSI for dividends from abroad), two clicks from any figure to the source rows, exceptions with the CA's decisions, and the evidence pack. Every page shows whether the data is real or synthetic, and marks figures whose rules are awaiting CA confirmation.

```bash
cd web
npm ci
npm run build && npm start     # http://localhost:3000; the service must be running on port 8000
```

`NEXT_PUBLIC_ARTH_API` points the pages at another service address (default `http://127.0.0.1:8000`).

| Page | Shows |
|---|---|
| `/` | New case: the workflow, client reference, tax year, real or synthetic, consent and files; for dividends, the SBI rate file too, and a password for a locked PDF (used once by the service, never stored); then a run |
| `/runs/{id}` | The run. F&O: click 1 shows a figure's closed trades and rule, click 2 a closed trade's two source rows as they sit in the file. Dividends: the totals by source country; click 1 lists the dividends with the SBI rate for each, click 2 shows the dividend's line as the statement prints it (page and line for a PDF) and the rate file's row. Exceptions with Accept, Reject and Note: a duplicate dividend lists every copy and which one counts. The evidence pack |
