"""The working paper's formula check (Engine Spec, outputs: "check it in code").

LibreOffice recalculates a copy of the workbook in headless mode, with its own profile folder so
parallel runs never collide. Every checkpoint (a schedule cell and the engine's value for it) must
match to the paisa, and no cell may hold an error. A mismatch fails the export. Without LibreOffice
the check is skipped and says so; it never passes silently.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from openpyxl import load_workbook

PAISA = Decimal("0.01")
MAC_PATH = "/Applications/LibreOffice.app/Contents/MacOS/soffice"
ERRORS = ("#NAME?", "#VALUE!", "#REF!", "#DIV/0!", "#N/A", "#NUM!", "#NULL!", "Err:")


@dataclass
class FormulaCheck:
    status: str  # "passed", "failed" or "skipped"
    checked: int = 0
    problems: list[str] = field(default_factory=list)


def find_libreoffice() -> str | None:
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    return MAC_PATH if Path(MAC_PATH).exists() else None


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
