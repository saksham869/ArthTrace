"""The kernel's records (Engine Spec, data model). All are immutable.

Cases, consent, decisions, documents, raw rows, findings and the run result belong to every
workflow. Domain records such as trades and their matches belong to the pack that maps them; the
kernel needs only that each carries an id, its raw row's id and its source location.

Every record points back to the raw row it came from. The engine never stores a name or PAN: a case
carries a client reference, and the app layer maps it to the person. An adapter may read the holder a
file names (its PAN, name or client code), but only for the holder check (kernel/holders.py), which keeps
where each was printed and never the value.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .workflow import WorkflowPack


@dataclass(frozen=True)
class Consent:
    notice_version: str
    purposes: tuple[str, ...]
    data_categories: tuple[str, ...]
    given_at: str
    channel: str
    withdrawn_at: str | None = None


DECISIONS = ("accepted", "rejected", "noted")


@dataclass(frozen=True)
class Decision:
    """A CA's decision on one exception. Decisions are inputs: a new decision makes a new run.

    The time it was made is kept by the caller, outside the manifest hash.
    """

    exception_id: str  # Finding.id
    decision: str  # one of DECISIONS
    note: str
    reviewer_ref: str  # a reference for the reviewer, never a name

    def to_canonical(self) -> dict[str, Any]:
        return {
            "exception_id": self.exception_id,
            "decision": self.decision,
            "note": self.note,
            "reviewer_ref": self.reviewer_ref,
        }


@dataclass(frozen=True)
class RuleConfirmation:
    """A CA's sign-off on one rule version, exactly as the engine applies it: the rule's id, its version
    and the hash of its parameters. A new version or a changed parameter is a different rule, which the
    sign-off does not cover. The CA is named by a reference, such as a membership number, never by name.

    Sign-offs are inputs, like decisions: a run records the ones that cover the rules it applied, so a new
    sign-off makes a new run, and the runs before it stay as they were.
    """

    rule_id: str
    version: str
    params_sha256: str
    confirmed_by: str  # a reference for the CA, never a name
    confirmed_on: str  # the day, YYYY-MM-DD
    note: str = ""

    def covers(self, rule: Mapping[str, Any]) -> bool:
        return (self.rule_id, self.version, self.params_sha256) == (
            rule.get("id"),
            rule.get("version"),
            rule.get("params_sha256"),
        )


@dataclass(frozen=True)
class StatementMap:
    """A CA's map of a statement layout no adapter reads (kernel/maps.py): the header row the file prints,
    the column that holds each field, and how it writes dates and numbers. A version never changes; a
    changed map is a new version. Like a rule sign-off, it names the CA by a reference and the day, and a
    run records each map that read one of its files, so a new map gives a new run."""

    id: str
    version: int
    kind: str  # the document kind it reads, such as bank.statement
    definition: dict[str, Any] = field(compare=False)  # the map itself, as checked: what its hash covers
    sha256: str  # of the definition's canonical JSON
    confirmed_by: str  # a reference for the CA, never a name
    confirmed_on: str  # the day, YYYY-MM-DD
    note: str = ""

    @property
    def layout(self) -> str:
        """The layout a file read by this map has, as the manifest names it."""
        return f"map:{self.id}/v{self.version}"

    def manifest_entry(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "version": self.version,
            "kind": self.kind,
            "sha256": self.sha256,
            "definition": self.definition,
            "confirmed_by": self.confirmed_by,
            "confirmed_on": self.confirmed_on,
        }


@dataclass(frozen=True)
class ScanPage:
    """One page of a scan as OCR read it: its size in pixels and its words, in the order read."""

    number: int  # from 1
    width: int  # pixels, at the reading's dots per inch
    height: int
    words: tuple[tuple[str, int, int, int, int, int], ...]  # text, left, top, right, bottom, confidence (0 to 100)


@dataclass(frozen=True)
class ScanCorrection:
    """A CA's correction to words OCR misread: the words on one page, in a row, read as this text ("" drops them)."""

    page: int
    words: tuple[int, ...]  # the words' places on the page, from 0, one after another
    text: str
    by: str  # a reference for the CA, never a name


@dataclass(frozen=True)
class ScanReading:
    """A scanned PDF's words as OCR read them once, kept with the case (kernel/scans.py): a run reads the scan
    through its reading, never through the picture, so the same case gives the same run on any computer."""

    document: str  # the scan's SHA-256
    sha256: str  # of the reading's canonical JSON, corrections and all
    dpi: int  # the dots per inch the pages were read at
    engine: dict[str, Any] = field(compare=False)  # what read it, such as {"ocr": "tesseract 5.3.4"}
    pages: tuple[ScanPage, ...] = field(compare=False, default=())
    corrections: tuple[ScanCorrection, ...] = field(compare=False, default=())

    def manifest_entry(self) -> dict[str, Any]:
        return {
            "document": self.document,
            "sha256": self.sha256,
            "engine": self.engine,
            "corrections": [{"page": item.page, "by": item.by} for item in self.corrections],  # never the text
        }


@dataclass(frozen=True)
class CaseInput:
    firm_ref: str
    case_ref: str  # the client reference, never a name or PAN
    tax_year: str  # financial year, for example "2025-26"
    consent: Consent | None
    documents: tuple[str, ...]  # references the document reader can fetch
    decisions: tuple[Decision, ...] = ()
    references: tuple[tuple[str, str], ...] = ()  # (kind, file) for reference data such as a rate file
    ca_inputs: tuple[tuple[str, str], ...] = ()  # (name, value), sorted: figures only the CA can give, such as a tax rate
    rule_confirmations: tuple[RuleConfirmation, ...] = ()  # the CA's sign-offs on rule versions
    maps: tuple[StatementMap, ...] = ()  # the firm's maps of layouts no adapter reads; a run records those it used
    readings: tuple[ScanReading, ...] = ()  # OCR readings of the case's scanned PDFs, one for each scan


@dataclass(frozen=True)
class Document:
    sha256: str
    name: str  # for people; kept out of the manifest hash
    size: int
    kind: str
    layout: str

    def manifest_entry(self) -> dict[str, Any]:
        return {"sha256": self.sha256, "kind": self.kind, "layout": self.layout}


@dataclass(frozen=True)
class ReferenceFile:
    """Reference data a run read, such as SBI's rates: not client data, so outside the consent gate,
    but its hash enters the manifest, so a changed rate gives a different run."""

    kind: str  # what the file holds, as the pack names it
    name: str  # for people; kept out of the manifest hash
    sha256: str
    size: int

    def manifest_entry(self) -> dict[str, Any]:
        return {"kind": self.kind, "sha256": self.sha256}


@dataclass(frozen=True)
class SourceLocation:
    document_sha256: str
    page: int | None  # a PDF's page; None for a CSV file or a workbook
    row: int  # a CSV's line, a workbook's row (on its one sheet that holds cells) or a line on a PDF page; a header is row 1

    def to_canonical(self) -> dict[str, Any]:
        return {"document_sha256": self.document_sha256, "page": self.page, "row": self.row}


@dataclass(frozen=True)
class RawRow:
    """A row exactly as the file had it, before any mapping."""

    id: str
    kind: str  # the document kind it came from
    source: SourceLocation
    cells: tuple[tuple[str, str], ...]  # (column, raw text), in file order

    def cell(self, column: str) -> str:
        return dict(self.cells)[column]

    def to_canonical(self) -> dict[str, Any]:
        return {"id": self.id, "kind": self.kind, "source": self.source.to_canonical(), "cells": dict(self.cells)}


@dataclass(frozen=True)
class Finding:
    """Something a check found. It carries its exception type and severity: E1 to E14 from the Engine
    Spec, then E15 (a record one source shows and the other does not) and E16 (a record that could pair
    more than one way) for reconciliation, and E17 (files that name different holders) and E18 (files that
    may name one holder, which a CA confirms) from the holder check."""

    id: str
    check_id: str
    check_version: str
    code: str
    severity: str  # "high", "medium", "low" or "info"
    record_ids: tuple[str, ...]
    detail: dict[str, Any] = field(compare=False)

    def to_canonical(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "check": {"id": self.check_id, "version": self.check_version},
            "code": self.code,
            "severity": self.severity,
            "record_ids": sorted(self.record_ids),
            "detail": self.detail,
        }


@dataclass(frozen=True)
class RunResult:
    documents: tuple[Document, ...]
    raw_rows: tuple[RawRow, ...]
    records: tuple[Any, ...]  # the pack's mapped records (trades for ITR-3 F&O), each tied to its raw row
    findings: tuple[Finding, ...]
    manifest: dict[str, Any]
    manifest_sha256: str
    stages: tuple[tuple[str, str], ...]  # what each stage did; kept out of the hash
    pack: WorkflowPack  # the pack that ran, so its exports can be written; kept out of the hash
    computed: Any = None  # the pack's compute result, for its exports
    references: tuple[ReferenceFile, ...] = ()  # the reference files the run read
    decisions: tuple[Decision, ...] = ()  # the CA's decisions the run applied
    matched: Any = None  # the pack's match result (stage 5), for its exports; None if it matches nothing
    holders: dict[str, Any] | None = None  # the holder check, as the manifest keeps it: places, never values
    maps: tuple[StatementMap, ...] = ()  # the maps that read the run's files
    readings: tuple[ScanReading, ...] = ()  # the readings the run read its scans through

    @property
    def excluded_record_ids(self) -> frozenset[str]:
        """Records set aside, as the checks and the CA's decisions leave them."""
        return excluded_record_ids(self.findings, self.decisions)

    @property
    def counted_records(self) -> tuple[Any, ...]:
        excluded = self.excluded_record_ids
        return tuple(record for record in self.records if record.id not in excluded)


def set_aside(detail: Mapping[str, Any], decision: str | None = None) -> tuple[str, ...]:
    """The records one exception sets aside, given the CA's decision on it (None while it is open).

    A check names the records it sets aside under "excluded", such as the second copy of a duplicate
    row. A CA who rejects the exception reverses that: the records under "excluded_if_rejected" are
    set aside instead, or none when the check names none, so every copy counts. Accepted and noted
    leave the check's treatment as it is.
    """
    return tuple(detail.get("excluded_if_rejected" if decision == "rejected" else "excluded", ()))


def latest_decisions(decisions: Iterable[Decision]) -> dict[str, str]:
    """Each exception's decision; when one exception was decided more than once, the last counts."""
    return {decision.exception_id: decision.decision for decision in decisions}


def excluded_record_ids(findings: Iterable[Finding], decisions: Iterable[Decision] = ()) -> frozenset[str]:
    """Every record the run's exceptions set aside, as the CA's decisions leave them."""
    latest = latest_decisions(decisions)
    excluded: set[str] = set()
    for finding in findings:
        excluded.update(set_aside(finding.detail, latest.get(finding.id)))
    return frozenset(excluded)
