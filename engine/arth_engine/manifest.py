"""The manifest: one canonical JSON document whose SHA-256 is the run's fingerprint.

It holds the engine identity, each check's and rule's version, each input document's SHA-256, kind
and layout, each reference file's kind and SHA-256, the CA's inputs and decisions, digests of every
record and computed value, the findings, and the computed totals (Engine Spec, manifest). It holds
no file names and no times, so the same files, rules, engine, inputs and decisions give the same
hash on any machine, from any folder.

The record groups and computed totals come from the pack: its mapped records under the pack's own
name for them (trades, for ITR-3 F&O), then whatever groups its matching and its computation hand
back, such as the links between ledger entries and bank lines.

Format 0.3 adds the reference files (step 4 of the shared-engine plan): a run that read a different
rate file has a different hash, even where the figures come out the same. Format 0.4 adds the CA's
inputs, such as the rate of Indian tax for a foreign tax credit: a changed input gives a new run.
Format 0.5 lets a rule entry name the CA who confirmed that version and the day (kernel/rules.confirm): a
new sign-off gives a new run. Format 0.6 adds the holder check (kernel/holders.py): where each file names
its holder, by page and line and never by value, the holders the files make, and how each pair compares.
Format 0.7 adds the maps (kernel/maps.py): each map a CA wrote for a layout no adapter reads that read one
of the run's files, with its definition, its hash and who confirmed it; a new version gives a new run.
A run that reads a scan through its reading (kernel/scans.py) adds a readings section: each reading's
scan, hash and engine, and the page and CA of each correction, never its text. A run that reads no scan
has no such section, so its manifest is as before.
"""
from __future__ import annotations

from typing import Any

from .errors import InvariantBroken
from .kernel.canonical import digest
from .model import CaseInput, Document, Finding, RawRow, ReferenceFile, ScanReading, StatementMap
from .version import engine_identity
from .workflow import Computation, Matching, WorkflowPack

FORMAT = "arthtrace.manifest/0.7"


def _digest_of(records) -> dict[str, Any]:
    canonical = sorted((record.to_canonical() for record in records), key=lambda item: item["id"])
    return {"count": len(canonical), "digest": digest(canonical)}


def _record_groups(pack: WorkflowPack, raw_rows, records, computation: Computation, matching: Matching | None):
    named = {"raw_rows": raw_rows, pack.record_group: records}
    if len(named) < 2:
        raise InvariantBroken(f"the {pack.id} pack reuses a record group name (raw_rows)")
    for groups in (matching.groups if matching is not None else {}, computation.groups):
        clash = sorted(set(named) & set(groups))
        if clash:
            raise InvariantBroken(f"the {pack.id} pack reuses a record group name ({', '.join(clash)})")
        named.update(groups)
    return {name: _digest_of(group) for name, group in named.items()}


def build(
    *,
    case: CaseInput,
    pack: WorkflowPack,
    checks: list[dict[str, str]],
    documents: tuple[Document, ...],
    raw_rows: tuple[RawRow, ...],
    records: tuple[Any, ...],
    findings: tuple[Finding, ...],
    computation: Computation,
    references: tuple[ReferenceFile, ...] = (),
    matching: Matching | None = None,
    holders: dict[str, Any] | None = None,
    maps: tuple[StatementMap, ...] = (),
    readings: tuple[ScanReading, ...] = (),
) -> tuple[dict[str, Any], str]:
    if holders is None:
        raise InvariantBroken("a manifest records the holder check; the run gave none")
    body = {
        "format": FORMAT,
        "engine": engine_identity(),
        "pack": {"id": pack.id, "version": pack.version},
        "case": {"firm_ref": case.firm_ref, "case_ref": case.case_ref, "tax_year": case.tax_year},
        "rules": sorted(computation.rules, key=lambda rule: rule["id"]),
        "checks": sorted(checks, key=lambda check: check["id"]),
        "inputs": sorted((document.manifest_entry() for document in documents), key=lambda entry: entry["sha256"]),
        "references": sorted((file.manifest_entry() for file in references), key=lambda entry: entry["kind"]),
        "maps": sorted((item.manifest_entry() for item in maps), key=lambda entry: entry["id"]),  # each layout map used
        "records": _record_groups(pack, raw_rows, records, computation, matching),
        "computed": computation.totals,
        "findings": sorted((finding.to_canonical() for finding in findings), key=lambda item: item["id"]),
        "holders": holders,  # where each file names its holder, never the value, and how the files compare
        "ca_inputs": dict(case.ca_inputs),  # figures only the CA can give, which count as inputs
        "decisions": sorted(  # the CA's review decisions, which count as inputs
            (decision.to_canonical() for decision in case.decisions), key=lambda item: item["exception_id"]
        ),
        "working_paper": [],  # every schedule field, from week 3
    }
    if readings:  # only a run that read a scan has this section
        entries = (reading.manifest_entry() for reading in readings)
        body["readings"] = sorted(entries, key=lambda entry: entry["document"])
    return body, digest(body)


def integrity_holds(stored: dict[str, Any]) -> tuple[bool, str]:
    """Recompute the hash of a stored manifest. Returns (matches, recomputed hash)."""
    recomputed = digest(stored.get("manifest"))
    return recomputed == stored.get("manifest_sha256"), recomputed


def differences(left: dict[str, Any], right: dict[str, Any]) -> list[str]:
    """Top-level sections that differ between two manifests, for people to read."""
    changed = []
    for section in sorted(set(left) | set(right)):
        if left.get(section) != right.get(section):
            changed.append(section)
    return changed
