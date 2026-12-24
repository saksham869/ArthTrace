#!/usr/bin/env bash
# Builds and checks the zip a CA firm unzips and starts, as CI does on Windows (tests.yml's windows-zip job and
# release.yml): the screens as plain files, the standalone Python this version of uv installs, the folder and its
# zip, and then a start of it as a double-click does. Given a version (v0.1), the zip and BUILD.txt are named for it.
set -euo pipefail
cd "$(dirname "$0")/.."
version="${1:-}"
(cd web && npm ci --no-audit --no-fund && ARTH_EXPORT=1 npm run build)
python -m pip install --quiet uv==0.11.32
uv python install 3.12.13
python packaging/build_bundle.py --python "$(uv python find --managed-python 3.12.13)" --screens web/out --out dist \
  ${version:+--version "$version"}
if [ -f dist/ArthTrace/python/python.exe ]; then python=dist/ArthTrace/python/python.exe; else python=dist/ArthTrace/python/bin/python3; fi
"$python" packaging/check_bundle.py dist/ArthTrace
ls -l dist/*.zip
du -sh dist/ArthTrace
