"""Starts a built ArthTrace folder as a CA firm would, checks that the screens and the service answer on this
computer, that a case and the firm's reference are kept and that the sample case runs, then stops it. CI runs it
on the Windows zip; it exits 0 when every check passes. Run it with any Python 3.12, such as the folder's own:

    dist/ArthTrace/python/python.exe packaging/check_bundle.py dist/ArthTrace
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

RUN = "0123456789abcdef"
CASE = {"firm_ref": "FIRM-CHECK", "case_ref": "SYN-CHECK-001", "tax_year": "2025-26", "origin": "synthetic"}


def command(bundle: Path, data: Path) -> list[str]:
    """The start file on Windows, as a double-click runs it; elsewhere what it does, with the folder's Python."""
    extra = ["--no-browser", "--port", "8711", "--data", str(data)]
    if os.name == "nt":
        return ["cmd.exe", "/c", str(bundle / "ArthTrace.bat"), *extra]
    python = bundle / "python" / "bin" / "python3"
    return [str(python), "-m", "arth_service.desktop", "--screens", str(bundle / "screens"), *extra]


def ask(url: str, body: dict | None = None, method: str | None = None, timeout: int = 10) -> tuple[int, str]:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data, {"content-type": "application/json"} if data else {}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            return answer.status, answer.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except OSError:
        return 0, ""


def stop(process: subprocess.Popen) -> None:
    if os.name == "nt":  # the start file's window and the Python it started
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
    else:
        process.terminate()
    try:
        process.wait(timeout=20)
    except subprocess.TimeoutExpired:
        process.kill()


def checks(url: str, data: Path) -> list[tuple[str, bool]]:
    status, home = ask(url)
    scripts = re.findall(r'src="(/_next/static/[^"]+\.js)"', home)
    _, listed = ask(url + "api/workflows")
    workflows = [pack["id"] for pack in json.loads(listed or "[]")]
    made, case = ask(url + "api/cases", CASE)
    saved, _ = ask(url + "api/settings", {"firm_ref": CASE["firm_ref"]}, "PUT")
    sampled, sample = ask(url + "api/samples/itr3_fno", method="POST", timeout=120)  # the engine runs, once
    run_id = json.loads(sample)["run_id"] if sampled == 200 else ""
    return [
        ("the screens open", status == 200 and "ArthTrace" in home),
        ("their scripts load", bool(scripts) and all(ask(url + script.lstrip("/"))[0] == 200 for script in scripts)),
        ("a run's page opens", ask(url + f"runs/?id={RUN}")[0] == 200),
        ("the service lists its four workflows", len(workflows) == 4),
        ("a case is kept in the data folder", made == 200 and (data / "cases" / json.loads(case)["id"]).is_dir()),
        ("the firm's reference is kept there too", saved == 200 and (data / "settings.json").is_file()),
        ("the sample case runs", bool(run_id) and (data / "runs" / run_id / "manifest.json").is_file()),
        ("nothing is served where nothing is", ask(url + "no-such-page/")[0] == 404),
    ]


def main(argv: list[str]) -> int:
    bundle = Path(argv[1]).resolve()
    data = Path(tempfile.mkdtemp(prefix="arthtrace-check-"))
    env = {**os.environ, "PYTHONUNBUFFERED": "1"}
    process = subprocess.Popen(command(bundle, data), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True, env=env)  # fmt: skip
    said: list[str] = []
    threading.Thread(target=lambda: said.extend(line.rstrip() for line in process.stdout), daemon=True).start()
    results: list[tuple[str, bool]] = []
    try:
        url = None
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline and process.poll() is None:
            found = [re.search(r"open at (http://127\.0\.0\.1:\d+/)", line) for line in list(said)]
            url = next((match[1] for match in found if match), None)
            if url and ask(url + "api/")[0] == 200:
                results = checks(url, data)
                break
            time.sleep(0.5)
    finally:
        stop(process)
    for name, passed in results:
        print(("ok    " if passed else "FAILED"), name)
    if not results or not all(passed for _, passed in results):
        print("ArthTrace did not answer as it should. What it said:", *said, sep="\n  ")
        return 1
    print(f"every check passed ({len(results)})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
