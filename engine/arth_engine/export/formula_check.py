"""The working paper's formula check (Engine Spec, outputs: "check it in code").

LibreOffice recalculates a copy of the workbook in headless mode, with its own profile folder so
parallel runs never collide. Every checkpoint (a schedule cell and the engine's value for it) must
match to the paisa, and no cell may hold an error. A mismatch fails the export. Without LibreOffice
the check is skipped and says so; it never passes silently.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from openpyxl import load_workbook

PAISA = Decimal("0.01")
MAC_PATH = "/Applications/LibreOffice.app/Contents/MacOS/soffice"
LIBREOFFICE = "ARTH_LIBREOFFICE"  # names LibreOffice's program when it is neither on the PATH nor where it installs
DOWNLOAD = "https://www.libreoffice.org/download/download/"
# Where LibreOffice's Windows installer puts it, for 64-bit Windows and for a 32-bit build; it adds nothing to the PATH
_WINDOWS_PLACES = (("ProgramFiles", ("LibreOffice", "program")), ("ProgramFiles(x86)", ("LibreOffice", "program")))
ERRORS = ("#NAME?", "#VALUE!", "#REF!", "#DIV/0!", "#N/A", "#NUM!", "#NULL!", "Err:")


@dataclass
class FormulaCheck:
    status: str  # "passed", "failed" or "skipped"
    checked: int = 0
    problems: list[str] = field(default_factory=list)


def find_libreoffice(environ=None, windows: bool | None = None, which=None) -> str | None:
    """LibreOffice's program: the one ARTH_LIBREOFFICE names, else soffice or libreoffice on the PATH, else where its
    installer puts it, on a Mac or on Windows. None when there is none."""
    environ = os.environ if environ is None else environ
    which = shutil.which if which is None else which
    named = environ.get(LIBREOFFICE, "").strip()
    if named:
        return named if Path(named).is_file() else None
    for name in ("soffice", "libreoffice"):
        found = which(name)
        if found:
            return found
    if os.name == "nt" if windows is None else windows:
        for variable, folders in _WINDOWS_PLACES:
            base = environ.get(variable, "").strip()
            if base and Path(base, *folders, "soffice.exe").is_file():
                return str(Path(base, *folders, "soffice.exe"))
        return None
    return MAC_PATH if Path(MAC_PATH).exists() else None


def how_to_install(windows: bool | None = None) -> str:
    """How to install LibreOffice on this computer's system, in a few words."""
    if os.name == "nt" if windows is None else windows:
        return f"install it with the Windows installer from {DOWNLOAD}; ArthTrace finds it there"
    if sys.platform == "darwin":
        return f"brew install --cask libreoffice, or the installer from {DOWNLOAD}"
    return "apt install libreoffice-calc, or your system's package of it"


def status() -> dict:
    """Whether working papers' formulas can be checked on this computer, by which LibreOffice, and how to install it
    if not. It does not start LibreOffice."""
    program = find_libreoffice()
    named = os.environ.get(LIBREOFFICE, "").strip()
    problem = None
    if program is None and named:
        problem = f"{LIBREOFFICE} names {named}, and there is no program there"
    elif program is None:
        problem = "LibreOffice is not installed"  # the words a run's skipped check records
    return {"available": program is not None, "program": program, "problem": problem, "install": how_to_install(),
            "installer": DOWNLOAD if os.name == "nt" else None}  # fmt: skip


def _paisa(value: Decimal) -> Decimal:
    return value.quantize(PAISA, rounding=ROUND_HALF_UP)


def check(workbook: Path, checkpoints: list[tuple[str, str, Decimal]], timeout: int = 180) -> FormulaCheck:
    soffice = find_libreoffice()
    if soffice is None:
        return FormulaCheck("skipped", problems=["LibreOffice is not installed"])

    with tempfile.TemporaryDirectory(prefix="arth-formula-check-") as work:
        folder = Path(work)
        copy = folder / "in" / workbook.name
        copy.parent.mkdir()
        shutil.copyfile(workbook, copy)
        out = folder / "out"
        out.mkdir()
        command = [
            soffice, "--headless", "--norestore", f"-env:UserInstallation={(folder / 'profile').as_uri()}",
            "--convert-to", "xlsx", "--outdir", str(out), str(copy),
        ]  # fmt: skip
        try:
            subprocess.run(command, capture_output=True, timeout=timeout, check=False)
        except subprocess.TimeoutExpired:
            return FormulaCheck("failed", problems=[f"LibreOffice did not finish within {timeout} seconds"])
        recalculated = out / workbook.name
        if not recalculated.is_file():
            return FormulaCheck("failed", problems=["LibreOffice did not produce a recalculated copy"])

        values = load_workbook(recalculated, data_only=True)
        problems: list[str] = []
        for sheet in values.worksheets:
            for row in sheet.iter_rows():
                for cell in row:
                    if isinstance(cell.value, str) and cell.value.startswith(ERRORS):
                        problems.append(f"{sheet.title}!{cell.coordinate} shows {cell.value}")
        for sheet, coordinate, expected in checkpoints:
            got = values[sheet][coordinate].value
            if not isinstance(got, (int, float)) or isinstance(got, bool):
                problems.append(f"{sheet}!{coordinate} has no number (got {got!r}); the engine says {_paisa(expected)}")
                continue
            if _paisa(Decimal(repr(got))) != _paisa(expected):
                problems.append(f"{sheet}!{coordinate} recalculates to {_paisa(Decimal(repr(got)))}; the engine says {_paisa(expected)}")
        return FormulaCheck("failed" if problems else "passed", checked=len(checkpoints), problems=problems)
