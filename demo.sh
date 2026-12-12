#!/usr/bin/env bash
# Starts the demo: test files, the service on port 8000 and the screens on port 3000. Ctrl+C stops both.
set -euo pipefail
cd "$(dirname "$0")"
(cd engine && uv run python ../testpack/make_pack.py --out ../testpack/out)
(cd service && uv run arth-service) &
service=$!
trap 'kill "$service" 2>/dev/null' EXIT
cd web
npm ci --no-audit --no-fund
npm run build
echo "Open http://localhost:3000 and upload testpack/out/seeded/tradebook-EQ-2025-26.csv and tradebook-FO-2025-26.csv"
npm start
