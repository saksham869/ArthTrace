#!/usr/bin/env bash
# Starts the demo: the test files, then ArthTrace as one program, the screens and the service on one address on this
# computer, as a CA firm runs it. It opens in the browser; Ctrl+C stops it.
set -euo pipefail
cd "$(dirname "$0")"
(cd engine && uv run python ../testpack/make_pack.py --out ../testpack/out \
  && uv run python ../testpack/fsi_samples.py && uv run python ../testpack/pdf_samples.py \
  && uv run python ../testpack/ledger_samples.py && uv run python ../testpack/bank_samples.py)
(cd web && npm ci --no-audit --no-fund && ARTH_EXPORT=1 npm run build)
echo "ArthTrace opens in your browser (a two-minute walkthrough: web/DEMO.md)"
echo "  F&O: upload testpack/out/seeded/tradebook-EQ-2025-26.csv and tradebook-FO-2025-26.csv"
echo "  Dividends: choose Schedule FSI; upload testpack/out/pdf/statement.pdf (or statement-locked.pdf with the password 1234)"
echo "  and the rate file testpack/out/fsi/sbi-tt-rates.csv; for the foreign tax credit, give 31.2 and 25 on the run page"
echo "  Funds ledger: choose Funds ledger; upload testpack/out/ledger/ledger.pdf (ledger-broken.pdf in a second case breaks)"
echo "  Ledger against the bank: upload testpack/out/bank/ledger.pdf and bank.csv (bank-problems.csv in a second case)"
echo "  A bank's own download: upload testpack/out/bank-mapped/ledger.pdf and example-bank.csv, then Teach ArthTrace this layout"
echo "  A broker's dividend report: in a Schedule FSI case, upload testpack/out/fsi-mapped/example-broker.csv, then Teach ArthTrace this layout"
cd service
exec uv run arthtrace --screens ../web/out
