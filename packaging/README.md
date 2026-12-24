# Packaging

How ArthTrace reaches a CA firm's computer: one folder they unzip and start, holding everything it runs on.

| File | What it is |
|---|---|
| `build_bundle.py` | Builds the folder and its zip: a standalone Python ([python-build-standalone](https://github.com/astral-sh/python-build-standalone), as uv installs it) holding ArthTrace and the exact versions in `service/uv.lock`, the screens built as plain files, the start file and `BUILD.txt`, which names the commit and every package; its first line is the version Settings shows. What the folder never runs is left out: Tk and Tcl, IDLE, Python's own tests, pip and the C headers |
| `check_bundle.py` | Starts a built folder as a CA firm would (on Windows through `ArthTrace.bat`), waits for it to answer on this computer, and checks the screens open, their scripts load, a run's page opens, the service lists its workflows, a case and the firm's reference are kept in the data folder, the sample case runs (so the engine runs in the folder's Python, and the sample's files are in it), a backup of the data folder is made and checks out against the same folder, the copy names the build in its `BUILD.txt`, its support report counts the two cases and holds neither the firm's nor the client's reference, a request by another website's name for it and a change sent from another website's page are refused, no other website can show its pages in a frame, the sample case is deleted with its files and run and nothing of it is left, and a missing page is a 404; then stops it |
| `build_zip.sh` | Builds and checks the Windows zip as CI does: the screens as plain files, the standalone Python, `build_bundle.py`, then `check_bundle.py`. Given a version, such as `v0.1`, the zip and `BUILD.txt` are named for it |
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

## Versions

A version is what a CA firm is given: a name, such as `v0.1`, on a commit of `main`, and a release page on GitHub that keeps its Windows zip for good, unlike the 30 days of each run's artifact. Pushing the tag makes it (`.github/workflows/release.yml`): CI checks the commit is on `main`, builds the zip from it, starts it as a double-click does, and puts it on the page with its SHA-256. A tag with a hyphen, such as `v0.1-rc.1`, makes a pre-release to try first.

```bash
git tag -a v0.1 -m "ArthTrace v0.1" && git push origin v0.1
```

The repository is private, so the page is too: the zip reaches a firm as a file sent to it.

Scanned PDFs need Tesseract on the computer: a firm installs it with the Windows installer from [UB Mannheim](https://github.com/UB-Mannheim/tesseract/wiki), keeping English, and ArthTrace finds it where the installer puts it, with no change to the PATH; Settings says whether it does. Tesseract is not carried in the zip: its Windows build brings libraries under the GPL and LGPL, whose terms a firm accepts when it installs them itself. CI's `windows-ocr` job installs it so, from the installer pinned by its SHA-256 with the English data the Linux job reads with, and has the engine find it off the PATH and read the test pack's scan. The working paper's formula check needs LibreOffice, which a firm installs with its Windows installer from [libreoffice.org](https://www.libreoffice.org/download/download/); ArthTrace finds it in `Program Files\LibreOffice\program`, where the installer puts it, and Settings says whether it does. Without these ArthTrace still runs, refuses a scan with how to give it a reading made elsewhere, and makes the working paper without the check. The zip is not signed yet, so Windows may warn on its first start.
