# Packaging

How ArthTrace reaches a CA firm's computer: one folder they unzip and start, holding everything it runs on.

| File | What it is |
|---|---|
| `build_bundle.py` | Builds the folder and its zip: a standalone Python ([python-build-standalone](https://github.com/astral-sh/python-build-standalone), as uv installs it) holding ArthTrace and the exact versions in `service/uv.lock`, the screens built as plain files, the start file and `BUILD.txt`, which names the commit and every package. What the folder never runs is left out: Tk and Tcl, IDLE, Python's own tests, pip and the C headers |
| `check_bundle.py` | Starts a built folder as a CA firm would (on Windows through `ArthTrace.bat`), waits for it to answer on this computer, and checks the screens open, their scripts load, a run's page opens, the service lists its workflows, a case is kept in the data folder and a missing page is a 404; then stops it |
| `windows/ArthTrace.bat` | The start file: runs the folder's own Python with `arthtrace`, keeping cases in `ArthTrace data` in the user's folder |
| `windows/README.txt` | The note for the CA firm, in the zip beside the start file |

CI's `windows-zip` job builds the Windows zip on Windows, starts it as a double-click does, and keeps it as the run's artifact, `ArthTrace-windows` (GitHub, Actions, the run, Artifacts), for 30 days. Nothing is installed on the computer that runs the zip: it needs no Python, Node.js or administrator rights, it listens on that computer only, and it sends nothing to the internet.

To build and try a folder on your own computer, for its own system (Windows gives the zip CA firms get):

```bash
(cd web && npm ci && ARTH_EXPORT=1 npm run build)
uv python install 3.12.13
python packaging/build_bundle.py --python "$(uv python find --managed-python 3.12.13)" --screens web/out --out dist
dist/ArthTrace/python/bin/python3 packaging/check_bundle.py dist/ArthTrace    # on Windows: dist\ArthTrace\python\python.exe
```

Scanned PDFs need Tesseract on the computer, and the working paper's formula check needs LibreOffice; without them ArthTrace still runs, refuses a scan with how to give it a reading made elsewhere, and makes the working paper without the check. The zip is not signed yet, so Windows may warn on its first start.
