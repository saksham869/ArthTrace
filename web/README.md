# ArthTrace web app

The financial evidence workspace for CA firms, on the service API. A CA sets up a case, records consent, adds the client's statements, runs the engine and reviews every figure down to the line in the file it came from. Exceptions are decided with a reviewer reference, every decision makes a new run beside the old one, and the evidence pack downloads as the service builds it.

The browser does no financial arithmetic. Every amount is the service's exact decimal string; the screens only format it for people (Indian grouping, the exact value in the title), and a figure that waits for the CA shows "Waiting for CA input", never ₹0.

```bash
cd web
npm ci
npm test                       # unit tests (Vitest)
npm run build && npm start     # http://localhost:3000; the service must be running on port 8000
ARTH_EXPORT=1 npm run build    # the screens as plain files in out/, for the one program below
```

On a CA firm's computer the screens and the service run as one program: built with `ARTH_EXPORT=1`, the screens are plain files in `out/`, and `cd service && uv run arthtrace` shows them at `/` and the service under `/api`, on one address that only that computer can reach (`http://127.0.0.1:8710`, or the next free port), opening it in the browser. A run's page is `/runs/?id=` and a case's `/cases/?id=`, so no page needs a server of its own; the old `/runs/<id>` and `/cases/<id>` addresses move to them.

`NEXT_PUBLIC_ARTH_API` points the app at another service address (default `http://127.0.0.1:8000`, or `/api` when built with `ARTH_EXPORT=1`). Fonts (Inter, IBM Plex Mono) are self-hosted under `app/fonts`; nothing is fetched from a font service.

| Screen | What it does |
|---|---|
| `/` New case | Until the firm's reference is saved, the first start: a field for it (a short code, never a name, checked as the service checks it) with how each case will be filed under it, Save and start a case, Open the sample case (made and run by the service under the firm reference SAMPLE, then opened), and the data folder its cases are kept in. Then a stepper: workflow (from `GET /workflows`, F&O first), case details (firm reference, filled in with the firm's own, client reference, tax year, synthetic or real), consent, source documents (drag and drop, one request per file, each accepted or refused with the service's reason; a locked PDF asks for its password only then; a bank's download or a list of dividends, as a CSV file or a workbook that no reader knows, offers to teach ArthTrace its layout, in a panel that builds a map from the file, tries it as a run would and records it once a CA confirms), reference files where the workflow needs them, CA inputs where it takes them, then review and run. `?case=<id>` continues a case, without the first start; `?workflow=<id>` picks a workflow |
| `/runs/{id}` Run workspace | The run's identity (run id, workflow, engine, the full manifest SHA-256 with copy, the working paper's formula check), the figures by schedule with their rule and an "Awaiting CA confirmation" badge, each opening its evidence in a drawer (figure → record → source line, with a breadcrumb and Back), the workflow's counts, the foreign tax credit with its CA inputs (dividends), the exceptions (J and K move, Enter opens, Esc closes) with Accept, Reject or Note, and the evidence pack download. A notice names the rules the run applied that await a CA's sign-off, and when the firm's sign-offs have changed since the run, it offers to run the case again. Under the figures, the holder check says whether the files that name their holder name one person, and lists where each file prints it, never the value |
| `/cases` Recent cases | Cases opened in this browser, kept on this computer only (references and ids; the service has no list endpoint) |
| `/cases/{id}` Case | What the case holds, what it still needs, and every run, last made first, with the run its inputs give now marked Latest |
| `/workflows` Workflows | What each workflow reads, its reference files, CA inputs and rules |
| `/rules` Rules | Every rule version the engine applies, by workflow: its basis, parameters, parameter hash, jurisdiction and dates, and the firm's sign-off on it. Sign off asks for the CA's reference (never a name) and a tick that the basis and parameters were read; Withdraw asks again before it acts. Every sign-off the firm recorded is listed, withdrawn ones included. `?firm=<ref>` picks the firm; otherwise the firm's own reference, else the firm of the most recent case in this browser |
| `/maps` Maps | The layouts the firm's CAs have mapped, bank downloads and dividend lists: each map in use, part by part (the column for each field, the date format, the number style, the order, where the table ends), with its hash and who confirmed it, Copy JSON and Withdraw, which asks again before it acts; then every version the firm recorded, with whether it is in use, replaced or withdrawn. A new map is made from a refused upload, not here. `?firm=<ref>` picks the firm, as on the Rules page |
| `/settings` Settings | The firm's own reference, which new cases start with, with a warning before it changes that sign-offs and maps stay with the old one; and the data folder where cases, runs, sign-offs and maps are kept |

More: `NOTES.md` (what changed in updates 24 to 26 and why, contrast checks, limitations), `API_GAPS.md` (what the service does not offer yet, and how the screens cope), `DEMO.md` (a two-minute walkthrough on synthetic data).
