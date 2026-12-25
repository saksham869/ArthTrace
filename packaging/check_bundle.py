"""Starts a built ArthTrace folder as a CA firm would, checks that the screens and the service answer on this computer,
that a case and the firm's reference are kept, that the sample case runs, that a backup of the data folder checks
out, that it names the build it is, in a support report with no firm's or client's reference, that another website
can neither reach it by a name of its own, change it from its page nor show it in a frame, and that the sample case
is deleted with its files and run, then stops it. CI runs it on the Windows zip; it exits 0 when every check passes.
Run it with any Python 3.12, such as the folder's own:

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
import urllib.parse
import urllib.request
from pathlib import Path

RUN = "0123456789abcdef"
WORKFLOWS = ("itr3_fno", "fsi_dividends", "funds_ledger", "ledger_bank", "ais_trades", "tds_bank", "settlement_bank",
             "payment_execution")  # every workflow the copy runs
CASE = {"firm_ref": "FIRM-CHECK", "case_ref": "SYN-CHECK-001", "tax_year": "2025-26", "origin": "synthetic"}


def command(bundle: Path, data: Path) -> list[str]:
    """The start file on Windows, as a double-click runs it; elsewhere what it does, with the folder's Python."""
    extra = ["--no-browser", "--port", "8711", "--data", str(data)]
    if os.name == "nt":
        return ["cmd.exe", "/c", str(bundle / "ArthTrace.bat"), *extra]
    python = bundle / "python" / "bin" / "python3"
    return [str(python), "-m", "arth_service.desktop", "--screens", str(bundle / "screens"), *extra]


def fetch(url: str, data: bytes | None = None, kind: str = "", method: str | None = None,
          timeout: int = 10, headers: dict[str, str] | None = None) -> tuple[int, bytes]:  # fmt: skip
    sent = {"content-type": kind} if kind else {}
    request = urllib.request.Request(url, data, {**sent, **(headers or {})}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            return answer.status, answer.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except OSError:
        return 0, b""


def ask(url: str, body: dict | None = None, method: str | None = None, timeout: int = 10) -> tuple[int, str]:
    data = json.dumps(body).encode() if body is not None else None
    status, answer = fetch(url, data, "application/json" if data else "", method, timeout)
    return status, answer.decode("utf-8", "replace")


def headers_of(url: str) -> dict[str, str]:
    """The headers of the answer at an address, by lower-case name."""
    try:
        with urllib.request.urlopen(url, timeout=10) as answer:
            return {name.lower(): value for name, value in answer.headers.items()}
    except OSError:
        return {}


def upload(url: str, name: str, blob: bytes) -> tuple[int, str]:
    """A file sent as a form would send it, as the screens send a backup to restore."""
    boundary = "arthtrace-check-" + os.urandom(8).hex()
    head = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
            "Content-Type: application/zip\r\n\r\n")
    body = head.encode() + blob + f"\r\n--{boundary}--\r\n".encode()
    status, answer = fetch(url, body, f"multipart/form-data; boundary={boundary}", "POST", timeout=120)
    return status, answer.decode("utf-8", "replace")


def stop(process: subprocess.Popen) -> None:
    if os.name == "nt":  # the start file's window and the Python it started
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
    else:
        process.terminate()
    try:
        process.wait(timeout=20)
    except subprocess.TimeoutExpired:
        process.kill()


def checks(url: str, data: Path, bundle: Path) -> list[tuple[str, bool]]:
    status, home = ask(url)
    scripts = re.findall(r'src="(/_next/static/[^"]+\.js)"', home)
    _, listed = ask(url + "api/workflows")
    workflows = [pack["id"] for pack in json.loads(listed or "[]")]
    made, case = ask(url + "api/cases", CASE)
    saved, _ = ask(url + "api/settings", {"firm_ref": CASE["firm_ref"]}, "PUT")
    sampled, sample = ask(url + "api/samples/itr3_fno", method="POST", timeout=120)  # the engine runs, once
    run_id = json.loads(sample)["run_id"] if sampled == 200 else ""
    sample_id = json.loads(sample)["case"]["id"] if sampled == 200 else ""
    ran = bool(run_id) and (data / "runs" / run_id / "manifest.json").is_file()  # looked at now: it is deleted below
    saved_up, backup = fetch(url + "api/backup", timeout=120)
    checked, plan = upload(url + "api/restore/check", "arthtrace-backup.zip", backup) if saved_up == 200 else (0, "{}")
    plan = json.loads(plan) if checked == 200 else {}
    port = urllib.parse.urlsplit(url).port
    rebound, _ = fetch(url + "api/cases", headers={"Host": f"news.example:{port}"})  # a website's own name for it
    other = {**CASE, "case_ref": "SYN-CHECK-002"}
    forged, _ = fetch(url + "api/cases", json.dumps(other).encode(), "application/json", "POST",
                      headers={"Origin": "https://news.example"})  # fmt: skip
    framing = headers_of(url)
    _, about = ask(url + "api/about")
    about = json.loads(about or "{}")
    report = about.get("report", "")
    built = (bundle / "BUILD.txt").read_text(encoding="utf-8").splitlines()[0].strip()
    deleted, _ = fetch(url + f"api/cases/{sample_id}?confirm=SAMPLE-FNO", method="DELETE", timeout=60)
    left = [path.name for top in ("cases", "runs") for path in (data / top).iterdir()]
    return [
        ("the screens open", status == 200 and "ArthTrace" in home),
        ("their scripts load", bool(scripts) and all(ask(url + script.lstrip("/"))[0] == 200 for script in scripts)),
        ("a run's page opens", ask(url + f"runs/?id={RUN}")[0] == 200),
        ("the service lists its eight workflows", sorted(workflows) == sorted(WORKFLOWS)),
        ("a case is kept in the data folder", made == 200 and (data / "cases" / json.loads(case)["id"]).is_dir()),
        ("the firm's reference is kept there too", saved == 200 and (data / "settings.json").is_file()),
        ("the sample case runs", ran),
        ("a backup of the data folder checks out",
         plan.get("can_restore") is True and plan.get("same") == plan.get("files", 0) > 0),  # each file here already
        ("it names the build it is",
         about.get("build") == built and f"built from commit {about.get('commit')}" in built),
        ("its support report holds no firm's or client's reference",
         report.startswith("ArthTrace support report") and "Cases: 2; " in report
         and CASE["firm_ref"] not in report and CASE["case_ref"] not in report),  # the case made here and the sample
        ("a request by another website's name for it is refused", rebound == 403),
        ("a change sent from another website's page is refused", forged == 403),  # and Cases: 2 above, so none made
        ("no other website can show its pages in a frame", framing.get("x-frame-options") == "SAMEORIGIN"
         and framing.get("content-security-policy") == "frame-ancestors 'self'"),
        ("the sample case is deleted with its files and run, and nothing of it is left", deleted == 200
         and sample_id not in left and run_id not in left and not any(name.startswith(".") for name in left)),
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
                results = checks(url, data, bundle)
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
