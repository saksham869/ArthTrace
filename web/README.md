# ArthTrace screens

Thin Next.js pages on the service API, for every workflow: upload, the figures (Schedules BP and CG for F&O, Schedule FSI for dividends from abroad, a funds ledger's balances and totals), two clicks from any figure to the source rows, exceptions with the CA's decisions, and the evidence pack. Every page shows whether the data is real or synthetic, and marks figures whose rules are awaiting CA confirmation.

```bash
cd web
npm ci
npm run build && npm start     # http://localhost:3000; the service must be running on port 8000
```

`NEXT_PUBLIC_ARTH_API` points the pages at another service address (default `http://127.0.0.1:8000`).

| Page | Shows |
|---|---|
| `/` | New case: the workflow, client reference, tax year, real or synthetic, consent and files; for dividends, the SBI rate file too; and a password for a locked PDF (used once by the service, never stored); then a run |
| `/runs/{id}` | The run. F&O: click 1 shows a figure's closed trades and rule, click 2 a closed trade's two source rows as they sit in the file. Dividends: the totals by source country; click 1 lists the dividends with the SBI rate for each, click 2 shows the dividend's line as the statement prints it (page and line for a PDF) and the rate file's row. Below them, the foreign tax credit by country, with the CA inputs it needs (the rate of Indian tax, each country's treaty rate) and Save and run again; click 1 shows how a country's credit is the lower of its creditable tax and its Indian tax and lists each dividend's tax, click 2 shows a tax's SBI rate, its treaty limit and its line in the statement. Ledger against the bank: deposits and withdrawals by status (matched, no bank line, ambiguous) and the bank lines that paired with nothing; click 1 lists a figure's lines, click 2 shows a line beside the line it paired with, or the candidates, each as its statement prints it. Funds ledger: the opening balance, deposits, withdrawals, settlement bills, other entries, the closing balance and the difference; click 1 lists a figure's entries with the balance printed and the balance the entries give, click 2 shows how the entry's balance follows from the one before and its line as the statement prints it, wrapped values and all. Exceptions with Accept, Reject and Note: a duplicate dividend lists every copy and which one counts, and a balance that breaks (E3) names both lines. The evidence pack |
