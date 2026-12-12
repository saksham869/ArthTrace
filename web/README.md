# ArthTrace screens

Thin Next.js pages on the service API: upload, the BP and CG figures, two clicks from any figure to the source rows, exceptions with the CA's decisions, and the evidence pack. Every page shows whether the data is real or synthetic, and marks figures whose rules are awaiting CA confirmation.

```bash
cd web
npm ci
npm run build && npm start     # http://localhost:3000; the service must be running on port 8000
```

`NEXT_PUBLIC_ARTH_API` points the pages at another service address (default `http://127.0.0.1:8000`).

| Page | Shows |
|---|---|
| `/` | New case: client reference, tax year, real or synthetic, consent, files, then a run |
| `/runs/{id}` | The run: figures; click 1 shows a figure's closed trades and rule, click 2 shows a closed trade's two source rows as they sit in the file; exceptions with Accept, Reject and Note; the evidence pack |
