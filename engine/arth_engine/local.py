"""Local ports for the command line: a folder of files, the system clock and an in-memory event list.

The service will supply its own ports (object storage, its clock, its event store). The engine
cannot tell the difference.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .errors import CaseFileError
from .model import DECISIONS, CaseInput, Consent, Decision
from .ports import Ports

IST = timezone(timedelta(hours=5, minutes=30))
_TAX_YEAR = re.compile(r"(\d{4})-(\d{2})")
_PAN = re.compile(r"[A-Za-z]{5}\d{4}[A-Za-z]")
_NOT_DOCUMENTS = {"case.json", "expected.json"}


class DirectoryReader:
    def __init__(self, folder: Path):
        self.folder = folder

    def fetch(self, ref: str) -> bytes:
        if ref in {"", ".", ".."} or "/" in ref or "\\" in ref:
            raise CaseFileError(f"document {ref!r} must be a plain file name inside the case folder")
        path = self.folder / ref
        if not path.is_file():
            raise CaseFileError(f"{ref} is listed in case.json but is not in {self.folder}")
        return path.read_bytes()


class SystemClock:
    def now(self) -> str:
        return datetime.now(IST).isoformat(timespec="seconds")


@dataclass
class EventList:
    events: list[dict] = field(default_factory=list)

    def emit(self, event: dict) -> None:
        self.events.append(event)


def local_ports(case_dir: Path) -> Ports:
    return Ports(reader=DirectoryReader(case_dir), clock=SystemClock(), events=EventList())


def parse_consent(raw, path) -> Consent | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise CaseFileError(f"{path}: consent must be an object")
    needed = ("notice_version", "purposes", "data_categories", "given_at", "channel")
    missing = [key for key in needed if key not in raw]
    if missing:
        raise CaseFileError(f"{path}: consent is missing {', '.join(missing)}")
    return Consent(
        notice_version=str(raw["notice_version"]),
        purposes=tuple(str(item) for item in raw["purposes"]),
        data_categories=tuple(str(item) for item in raw["data_categories"]),
        given_at=str(raw["given_at"]),
        channel=str(raw["channel"]),
        withdrawn_at=raw.get("withdrawn_at"),
    )


def check_case_refs(firm_ref, case_ref, tax_year, where: str) -> None:
    """The checks every case passes, from a folder or from the service."""
    for key, value in (("firm_ref", firm_ref), ("case_ref", case_ref), ("tax_year", tax_year)):
        if not isinstance(value, str) or not value.strip():
            raise CaseFileError(f"{where}: {key} is missing")
    if _PAN.fullmatch(case_ref.strip()):
        raise CaseFileError(f"{where}: case_ref looks like a PAN; use a client reference instead")
    year = _TAX_YEAR.fullmatch(tax_year)
    if not year or (int(year.group(1)) + 1) % 100 != int(year.group(2)):
        raise CaseFileError(f"{where}: tax_year must look like 2025-26")


def parse_decisions(raw, where: str) -> tuple[Decision, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise CaseFileError(f"{where}: decisions must be a list")
    decisions = []
    for item in raw:
        if not isinstance(item, dict) or not isinstance(item.get("exception_id"), str):
            raise CaseFileError(f"{where}: each decision needs an exception_id")
        if item.get("decision") not in DECISIONS:
            raise CaseFileError(f"{where}: a decision must be one of {', '.join(DECISIONS)}")
        decisions.append(
            Decision(
                exception_id=item["exception_id"],
                decision=item["decision"],
                note=str(item.get("note", "")),
                reviewer_ref=str(item.get("reviewer_ref", "")),
            )
        )
    return tuple(decisions)


def parse_references(raw, where: str) -> tuple[tuple[str, str], ...]:
    """references in case.json: each kind of reference data the workflow needs, with its file, such
    as {"sbi.tt_buying_rates": "sbi-tt-rates.csv"}."""
    if raw is None:
        return ()
    if not isinstance(raw, dict) or not all(
        isinstance(kind, str) and kind.strip() and isinstance(name, str) and name.strip() for kind, name in raw.items()
    ):
        raise CaseFileError(f"{where}: references must map each kind of reference data to a file name")
    return tuple(sorted((kind.strip(), name.strip()) for kind, name in raw.items()))


def parse_ca_inputs(raw, where: str) -> tuple[tuple[str, str], ...]:
    """ca_inputs in case.json: figures only the CA can give, each a name and a value in a string, such
    as {"indian_tax_rate": "31.2"}. The workflow checks each name and value when it runs."""
    if raw is None:
        return ()
    if not isinstance(raw, dict) or not all(
        isinstance(name, str) and name.strip() and isinstance(value, str) for name, value in raw.items()
    ):
        raise CaseFileError(
            f'{where}: ca_inputs must map each name to its value in a string, such as {{"indian_tax_rate": "31.2"}}'
        )
    return tuple(sorted((name.strip(), value.strip()) for name, value in raw.items()))


def load_case(case_dir: Path) -> CaseInput:
    path = case_dir / "case.json"
    if not path.is_file():
        raise CaseFileError(f"{case_dir}: no case.json")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CaseFileError(f"{path}: not valid JSON ({exc})") from exc

    check_case_refs(data.get("firm_ref"), data.get("case_ref"), data.get("tax_year"), str(path))
    references = parse_references(data.get("references"), str(path))
    reference_files = {name for _, name in references}

    documents = data.get("documents")
    if documents is None:
        documents = sorted(
            item.name
            for item in case_dir.iterdir()
            if item.is_file()
            and not item.name.startswith(".")
            and item.name not in _NOT_DOCUMENTS
            and item.name not in reference_files
        )
        if not documents:
            raise CaseFileError(
                f"{case_dir}: no files to read yet. Put the broker files in this folder, "
                "or list them under documents in case.json"
            )
    if not isinstance(documents, list) or not documents or not all(isinstance(item, str) for item in documents):
        raise CaseFileError(f"{path}: documents must be a non-empty list of file names")
    both = sorted(set(documents) & reference_files)
    if both:
        raise CaseFileError(f"{path}: {', '.join(both)} is listed both as a document and as reference data")

    return CaseInput(
        firm_ref=data["firm_ref"].strip(),
        case_ref=data["case_ref"].strip(),
        tax_year=data["tax_year"],
        consent=parse_consent(data.get("consent"), path),
        documents=tuple(documents),
        decisions=parse_decisions(data.get("decisions"), str(path)),
        references=references,
        ca_inputs=parse_ca_inputs(data.get("ca_inputs"), str(path)),
    )
