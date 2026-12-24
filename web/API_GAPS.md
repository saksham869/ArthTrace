# API gaps

What the screens need that the service does not offer yet, and how the web app copes in the meantime. Nothing here changes the service; each item is a candidate for a later service update.

| # | Gap | Effect on the screens | What the web app does now | What would close it |
|---|---|---|---|---|
| 1 | Closed in update 45: `GET /cases` lists every case in the data folder (`?firm=` keeps one firm's) | None now | The Cases page lists every case from the service. The list kept in this browser (`arthtrace.recent-cases.v1`) only gives the Rules and Maps pages a firm when no firm reference is saved | Nothing |
| 2 | `Content-Disposition` is not exposed to other origins (CORS has no `expose_headers`) | The browser cannot read the evidence pack's filename | Names the download `arthtrace-evidence-{run_id}.zip`, the service's own rule | `expose_headers=["Content-Disposition"]` in the CORS middleware |
| 3 | A run's figures carry the rule id only | The figures table cannot show a rule's version or legal basis | Shows the id; the evidence drawer shows the version, basis and confirmation from the evidence endpoint. Since update 26 the run lists each rule it applied, with its version and sign-off, under `rules` | Rule version and basis on each figure in `GET /runs/{id}` |
| 4 | Uploads are all or nothing per request | One refused file would refuse the others | Sends one file per request, so each file has its own progress and outcome | Per-file results in one response, with the accepted files kept |
| 5 | Refusals carry words only, no codes | A locked PDF is recognised by the word "password" in a 422 | `lib/uploads.ts` reads the refusal, and `lib/maps.ts` offers to map a CSV file or workbook refused as "not a file ArthTrace reads"; the service's words are always shown as they are | A stable code beside the detail, such as `{"code": "pdf_locked", "detail": "..."}` or `"layout_unknown"` |
| 6 | CA input specs have no value rule, range or required flag | Values cannot be checked before sending | Checks names (against each spec's pattern) and blanks; the service's refusal is shown for values | A value pattern, range and required flag in each spec of `GET /workflows` |
| 7 | `PUT /cases/{id}/references/{kind}` answers with the stored file, unlike the other case endpoints, which answer with the case | The screen needs a second request to show the case | Reads the case again after storing a reference | Return the case, as `DELETE` does |
| 8 | A run's summary has no case references (client reference, tax year, firm) | The run header needs a second request | Reads the case; if that fails, the run still shows under its own id | The case references in `GET /runs/{id}` |
| 9 | The evidence endpoint does not say which kind of answer it gives | The drawer must infer the shape | `lib/evidence.ts` names the shape from its keys; an unknown shape is reported, not guessed | A `kind` field in each evidence answer |
| 10 | Exceptions have no short title | A table of long sentences is hard to scan | Plain words for E3, E4 and E13 to E19; the service's sentence for any other code | A short title per exception code from the service |
| 11 | The synthetic consent values are documented, not served | The values are copied from `service/README.md` | `lib/workflow.ts` holds them, with the workflow's data categories | An endpoint for the current consent notice and its categories |
| 12 | No way to withdraw consent or delete a case or document set from the screens | — | Not offered | Endpoints for withdrawal and deletion, with what they keep for the record |
| 13 | Sign-offs and maps have no login | The service cannot know which CA is at the screen | The CA types a reference, checked as the service checks it (no spaces, so no names); the Rules and Maps pages say anyone using the service can record or withdraw a sign-off or a map | Logins and roles: a sign-off or a map recorded by the signed-in CA, and withdrawal limited to that CA or the firm's administrator |
| 14 | A firm is a typed reference, not a record | A typo shows another firm, with no sign-offs and no cases | Since update 44 the firm's own reference is saved once at first start (`GET` and `PUT /settings`) and new cases, the Rules page and the Maps page start with it; otherwise the firm comes from the address or the most recent case in this browser, and shows in the top bar | Firms as records, with their cases and sign-offs under a firm id |

## Closed

| Gap | Closed in | How |
|---|---|---|
| A decision could be recorded in the wrong case: `POST /exceptions/{id}/decisions` took the exception id alone, and two cases holding the same files share exception ids | Update 25 | The screens record a decision on the run it was made on (`POST /runs/{id}/exceptions/{exception}/decisions`), so it goes to that run's case. The old call refuses, and records nothing, when the id is in more than one case. The screens still check the case of the run that comes back |
