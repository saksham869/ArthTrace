# ArthTrace

ArthTrace reconciles a trader's broker files and AIS into a source-linked ITR-3 working paper for CA firms. Every figure walks back to the file and row it came from, and every run ends in a manifest hash that anyone can recompute.

This repository holds the engine first. The service, screens and API connect to it later.

## Layout

| Path | What it is |
|---|---|
| `engine/` | `arth_engine`: a pure Python library (no network, no database, no clock in its results) and the `arth` command |
| `testpack/` | `make_pack.py`: writes synthetic Zerodha files, a clean case and a seeded case with planted problems |
| `service/` | Week 4: FastAPI around `run()` |
| `web/` | Week 4: thin Next.js screens on the same API |

## Rules

1. Real client files never enter this repository, its issues or CI logs. Keep them outside the repo folder, for example in `~/arth-private/`, on an encrypted disk.
2. Numbers are exact decimals read from text. Floats are refused.
3. Unknown file layouts are refused, never guessed.
4. The same files, rules and engine always give the same manifest hash.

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

To walk a trade back to its source row, take any `id` from `runs/clean-a/trades.jsonl`:

```bash
uv run arth show ../runs/clean-a <first 12 characters of the id>
```

Without uv: run `python3.12 -m venv .venv`, activate it, run `pip install -e . pytest`, then drop `uv run` from the commands above.

## Your own files

Put a real download in a folder outside the repo with a `case.json` like the one in `testpack/out/clean/`, then run `arth run` on that folder. If `documents` is left out of `case.json`, every file in the folder is read.

Download the tradebook from Console as CSV. The tradebook layouts in `engine/arth_engine/adapters/zerodha_tradebook.py` are written from Zerodha Console's export as we understand it: 13 columns for equity, plus `expiry_date` for F&O. If your file is refused, the message names the missing and unexpected columns: add the real layout as a new version rather than loosening the check.

Also confirm on the first real file:

- the date format (`YYYY-MM-DD`) and time format (`YYYY-MM-DDTHH:MM:SS`, read as India time);
- the `exchange` and `segment` values on F&O rows;
- how prices and quantities are written.

## Next

Week 2 (17–23 Dec): contract-note XML (Annexure A and the weighted-average table), the funds ledger, checks R1, R2 and R8, FIFO P&L, ICAI turnover on both bases, and checks R5 and R6.
