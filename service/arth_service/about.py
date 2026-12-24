"""This copy of ArthTrace: its version, the computer it runs on, the tools it finds there, and a support report.

The report is for a firm to send when something goes wrong. It holds versions, the system, the tools and how many
cases and runs the data folder has, never a client's name, reference or file, nor the firm's reference; a path
under the user's own folder is written from ~, so the computer's user name stays out of it too. The computer's
network name is not in it either.
"""
from __future__ import annotations

import platform
import sys
from pathlib import Path

REPORT_HEAD = "ArthTrace support report"


def build_line(executable: str | None = None) -> str | None:
    """The first line of BUILD.txt in the folder ArthTrace was unzipped to, such as "ArthTrace v0.1, built from
    commit ...", or None when it runs from the repository. The folder's Python sits one or two folders down."""
    here = Path(executable or sys.executable).resolve()
    for folder in list(here.parents)[:3]:
        build = folder / "BUILD.txt"
        try:
            lines = build.read_text(encoding="utf-8").splitlines() if build.is_file() else []
        except (OSError, UnicodeDecodeError):
            continue
        if lines and lines[0].startswith("ArthTrace"):
            return lines[0].strip()
    return None


def parsed(line: str | None) -> tuple[str | None, str | None]:
    """The version and commit a BUILD.txt line names: "ArthTrace v0.1, built from commit abc" gives v0.1 and abc,
    and "ArthTrace built from commit abc", a build given no version, gives None and abc."""
    if not line:
        return None, None
    head, _, commit = line.partition(" from commit ")
    version = head.removesuffix(", built").removeprefix("ArthTrace").strip() if head.endswith(", built") else ""
    return version or None, commit.strip() or None


def counts(root: Path) -> dict[str, int]:
    """How many cases and runs the data folder has, and how many firms have signed off rules or saved maps:
    numbers only. A firm's folder is named by a hash of its reference, never the reference."""
    def folders(top: str) -> int:
        place = root / top
        if not place.is_dir():
            return 0
        return sum(1 for item in place.iterdir() if item.is_dir() and not item.name.startswith("."))

    return {"cases": folders("cases"), "runs": folders("runs"), "firms": folders("firms")}


def system() -> dict[str, str]:
    """The computer's system in a few words, the same in more detail, and its processor's kind."""
    return {"system": f"{platform.system()} {platform.release()}".strip(), "platform": platform.platform(),
            "machine": platform.machine() or "unknown"}  # fmt: skip


def _from_home(path: str | None, home: str) -> str | None:
    """A path under the user's own folder written from ~, so the report never names the computer's user. Letters'
    case is not compared, as on Windows."""
    home = home.rstrip("/\\")
    if not path or not home or not path.lower().startswith(home.lower()):
        return path
    rest = path[len(home):]
    return "~" + rest if rest == "" or rest[0] in "/\\" else path


def _version(about: dict) -> str:
    if about["arthtrace"] and about["commit"]:
        return f"{about['arthtrace']}, built from commit {about['commit']}"
    if about["commit"]:
        return f"not named (built from commit {about['commit']})"
    return about["build"] or "none (run from the repository, not an unzipped release)"


def report(about: dict, made_at: str, home: str | None = None) -> str:
    """The support report: plain text, a line a fact, from the about view of this copy."""
    home = str(Path.home()) if home is None else home
    ocr, check = about["tools"]["ocr"], about["tools"]["formula_check"]
    if ocr["available"]:
        scans = f"{ocr['engine']} at {_from_home(ocr['tesseract'], home)}, with {ocr['language']} language data"
    else:
        scans = f"not available: {ocr['problem']}"
    if check["available"]:
        formulas = f"LibreOffice at {_from_home(check['program'], home)}"
    else:
        formulas = f"not available: {check['problem']}"
    held = about["counts"]
    lines = [
        f"{REPORT_HEAD}, made {made_at}",
        "It holds no client's name, reference or file, and not the firm's reference.",
        "",
        f"Version: {_version(about)}",
        f"Engine: {about['engine']}",
        f"Python: {about['python']}",
        f"System: {about['platform']}" + ("" if about["machine"] in about["platform"] else f" ({about['machine']})"),
        f"Data folder: {_from_home(about['data_dir'], home)}",
        f"Cases: {held['cases']}; runs: {held['runs']}; firms with sign-offs or maps: {held['firms']}",
        f"Firm reference saved: {'yes' if about['firm_ref_saved'] else 'no'}",
        f"Workflows: {', '.join(about['workflows'])}",
        f"Reading scans: {scans}",
        f"Formula check: {formulas}",
    ]
    return "\n".join(lines) + "\n"
