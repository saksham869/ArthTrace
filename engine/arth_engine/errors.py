"""Errors that stop a run.

An unknown layout, a missing required input, missing consent or a broken invariant stops the run
and names the file, row and rule involved (Engine Spec, errors).
"""
from __future__ import annotations


class ArthError(Exception):
    """The run stops, and the message says why."""


class ConsentMissing(ArthError):
    """No usable consent record for the case."""


class CaseFileError(ArthError):
    """case.json is missing, malformed or points at files that are not there."""


class UnknownLayout(ArthError):
    def __init__(self, document: str, reasons: list[str]):
        self.document = document
        self.reasons = reasons
        detail = "\n  ".join(reasons) if reasons else "no adapter recognised it"
        super().__init__(f"{document}: unknown layout, refused rather than guessed.\n  {detail}")


class AmbiguousLayout(ArthError):
    """More than one adapter claims the same file."""


class DuplicateDocument(ArthError):
    """The same file was supplied twice."""


class InputNotUsed(ArthError):
    """A file of a kind this workflow does not read."""


class MissingInput(ArthError):
    """A file the workflow requires was not supplied."""


class RowError(ArthError):
    """A row the engine cannot use: a CSV's or a workbook's row, or a PDF's line on a page."""

    def __init__(self, document: str, row: int, column: str | None, message: str, page: int | None = None):
        self.document = document
        self.page = page
        self.row = row
        self.column = column
        where = (f"row {row}" if page is None else f"page {page}, line {row}") + (f", column {column}" if column else "")
        super().__init__(f"{document}, {where}: {message}")


class InvariantBroken(ArthError):
    """A record with no source, or a value with no inputs."""


class RateMissing(ArthError):
    """No exchange rate for the date a rule asks for, and the rule allows no other."""


class RuleMissing(ArthError):
    """No version of a rule applies to the jurisdiction and date: its law has not been checked."""
