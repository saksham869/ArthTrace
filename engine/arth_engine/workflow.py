"""What a workflow pack gives the kernel.

The kernel runs the nine stages and keeps the evidence: intake and consent, raw rows, findings,
the CA's inputs and decisions, and the manifest. Everything that depends on the domain comes from the
pack: the adapters that read its files, the kinds of document a CA can map when no adapter reads
their layout (kernel/maps.py), the reference data it needs (such as SBI's rates), the
figures only a CA can give it (CA inputs, such as a rate of tax), the checks that raise its findings,
how its records pair up across sources (matching, with the kernel's matcher), the rules that compute
its figures, and the files it writes for people. The
kernel never imports a pack; the caller picks one and hands it to run(). tests/test_architecture.py
holds the kernel to that.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from .errors import CaseFileError
from .kernel.rules import RuleInfo
from .model import CaseInput, Finding, RawRow, StatementMap

if TYPE_CHECKING:
    from .export.formula_check import FormulaCheck
    from .model import RunResult


class Adapter(Protocol):
    """Reads one kind of file: detects it by contents, keeps raw rows, maps them to records.

    An adapter whose files print their holder (a PAN, a name, a client code) may also define
    holder(blob, layout, document_sha256, name) -> tuple[kernel.holders.HolderMark, ...]: what the file
    says about whom it belongs to, each with its page and line. The kernel compares these across the
    case's files and keeps no value; the adapter's raw rows leave them out.
    """

    kind: str

    def detect(self, blob: bytes) -> str | None: ...  # the layout it recognises, or None

    def explain(self, blob: bytes) -> str: ...  # why it did not recognise the file

    def parse(self, blob: bytes, layout: str, document_sha256: str, name: str) -> list[RawRow]: ...

    def map(self, rows: list[RawRow], layout: str, name: str) -> list[Any]: ...


@dataclass(frozen=True)
class MapKind:
    """A kind of document a CA can map for this workflow (kernel/maps.py): what a map of it must name, and
    the adapter that reads a file by such a map. A firm's CA writes a map once for a layout no adapter
    reads, such as one bank's download; the run records each map that read one of its files."""

    kind: str  # the document kind, such as bank.statement; the workflow must read it
    fields: str  # what a map of it names, for people
    check: Callable[[StatementMap], str]  # why a map of this kind cannot be read, or "" when it can
    adapter: Callable[[StatementMap], Adapter]  # the adapter that reads a file by the map
    summary: Callable[[list[Any]], MapSummary]  # what a map read from a file, before a CA confirms it


@dataclass(frozen=True)
class MapSummary:
    """What a map read from one file, for the CA trying it before confirming it: arth map check prints it
    and the service shows it. Each kind says what matters for its records, such as whether a statement's
    balances follow from one line to the next."""

    lines: tuple[dict[str, Any], ...]  # each record as plain values, in the order the records follow
    text: tuple[str, ...]  # each record as one line of text, in the same order
    facts: dict[str, Any]  # what the kind adds about them all, such as the opening and closing balances
    said: str  # those facts in a sentence


class ReferenceReader(Protocol):
    """Reads one kind of reference file, such as a rate file, into what the computation uses."""

    kind: str

    def read(self, blob: bytes, name: str) -> Any: ...


@dataclass(frozen=True)
class CaInput:
    """A figure only the CA can give a workflow, such as the rate of Indian tax on foreign income: the
    engine computes, the CA decides. The pack reads it in its computation; the kernel checks its name
    and value before a run, and records it in the manifest, as it records the CA's decisions."""

    name: str  # its name, or a family of names such as "treaty_rate.<country>", for people
    pattern: str  # the names it covers, as a regular expression, such as r"treaty_rate\.[A-Z]{2}"
    label: str  # what it is, for people
    help: str  # what the workflow does with it, and what the CA decides in giving it
    check: Callable[[str], str]  # why a value is refused, or "" when it is fine
    unit: str = ""  # such as "%"


def check_ca_inputs(pack: WorkflowPack, given: Iterable[tuple[str, str]], where: str) -> tuple[tuple[str, str], ...]:
    """The CA inputs as a run records them, sorted by name: each one named and valued as the pack
    declares, or the run is refused before it starts."""
    checked: dict[str, str] = {}
    for name, value in given:
        spec = next((item for item in pack.ca_inputs if re.fullmatch(item.pattern, name)), None)
        if spec is None:
            takes = ", ".join(item.name for item in pack.ca_inputs) or "none"
            raise CaseFileError(f"{where}: {name!r} is not a CA input the {pack.id} workflow takes (it takes {takes})")
        if name in checked:
            raise CaseFileError(f"{where}: the CA input {name} is given twice")
        refused = spec.check(value)
        if refused:
            raise CaseFileError(f"{where}: the CA input {name} is {value!r}: {refused}")
        checked[name] = value
    return tuple(sorted(checked.items()))


class Check(Protocol):
    """Stage 4: reads the records and returns findings. A check never changes a record."""

    ID: str
    VERSION: str

    def run(self, records: tuple[Any, ...]) -> list[Finding]: ...


@dataclass(frozen=True)
class Computation:
    """What a pack's compute step hands back to the kernel (stage 6)."""

    result: Any  # the pack's own result, kept on RunResult.computed for its exports
    groups: dict[str, tuple[Any, ...]]  # record groups the manifest digests, by name
    totals: dict[str, Any]  # the computed totals, written into the manifest
    rules: tuple[dict[str, Any], ...]  # each rule's id, version, parameter hash and CA flag
    findings: tuple[Finding, ...] = ()  # what the computation raises, such as an open position
    note: str = ""  # one line for the stage log, kept out of the hash


@dataclass(frozen=True)
class Matching:
    """What a pack's match step hands back to the kernel (stage 5). It pairs the records that count
    across their sources, such as ledger entries and bank lines, and never changes a record."""

    result: Any  # the pack's own result, handed to its computation and kept on RunResult.matched
    groups: dict[str, tuple[Any, ...]]  # what the manifest digests, by name: links, ambiguities, unmatched
    findings: tuple[Finding, ...] = ()  # what matching raises, such as a record with no counterpart
    note: str = ""  # one line for the stage log, kept out of the hash


@dataclass(frozen=True)
class WorkflowPack:
    id: str
    version: str
    purpose: str  # the consent purpose every case must carry
    inputs: tuple[str, ...]  # document kinds this pack reads
    required: tuple[str, ...]  # kinds that must be present
    adapters: tuple[Adapter, ...]  # stages 2 and 3: read the files and map rows to records
    record_group: str  # what the mapped records are called: their manifest group and file name
    checks: tuple[Check, ...]  # stage 4, run in this order
    compute: Callable[..., Computation]  # stage 6: records, case, references, and the matching if the pack matches
    export: Callable[[RunResult, CaseInput, Path], FormulaCheck]  # the pack's files for people
    references: tuple[ReferenceReader, ...] = ()  # reference files every case must supply, by kind
    ca_inputs: tuple[CaInput, ...] = ()  # figures the CA may give; a workflow says what it does without them
    match: Callable[[tuple[Any, ...], CaseInput], Matching] | None = None  # stage 5, on the records that count
    match_note: str = "no matching step in this workflow"  # stage 5's log line when the pack has no match step
    classify_note: str = "no classification step in this workflow"  # stage 7, for the stage log
    title: str = ""  # what the workflow is, for people and API clients
    reads: str = ""  # the files it reads, in words, for people who upload them
    rule_catalog: tuple[RuleInfo, ...] = ()  # every rule version it can apply, for a CA to review and sign off
    maps: tuple[MapKind, ...] = ()  # the kinds of document a CA can map for it, for layouts no adapter reads
