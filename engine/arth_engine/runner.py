"""run(): the nine stages, in order.

Pure: the same case, pack, rule versions and engine version give the same result. Each stage reads
only what earlier stages produced and never edits it. The kernel runs the stages and keeps the
evidence; the pack supplies the adapters, reference data, checks, matching, computation and
exports (workflow.py), and this module calls only what the pack declares. Review gains its own step
when a pack needs one.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import fields, is_dataclass, replace
from typing import Any

from . import manifest as manifest_module
from . import registry
from .errors import CaseFileError, ConsentMissing, DuplicateDocument, InputNotUsed, InvariantBroken, MissingInput
from .kernel import holders, pdf, scans
from .kernel.ids import document_id, short
from .kernel.rules import confirm
from .model import (
    CaseInput,
    Document,
    Finding,
    RawRow,
    ReferenceFile,
    RunResult,
    ScanReading,
    StatementMap,
    excluded_record_ids,
    latest_decisions,
)
from .ports import Ports
from .workflow import Adapter, WorkflowPack, check_ca_inputs

STAGES = ("intake", "parse", "standardise", "validate", "match", "compute", "classify", "review", "export")


def _consent_gate(case: CaseInput, pack: WorkflowPack) -> None:
    consent = case.consent
    if consent is None:
        raise ConsentMissing(f"case {case.case_ref}: no consent record, so the run is refused")
    if consent.withdrawn_at:
        raise ConsentMissing(f"case {case.case_ref}: consent was withdrawn at {consent.withdrawn_at}")
    if pack.purpose not in consent.purposes:
        raise ConsentMissing(f"case {case.case_ref}: consent does not cover the purpose {pack.purpose!r}")


def _check_sources(records: tuple[Any, ...], raw_rows: tuple[RawRow, ...]) -> None:
    raw_by_id = {row.id: row for row in raw_rows}
    for record in records:
        row = raw_by_id.get(record.raw_row_id)
        if row is None or row.source != record.source:
            raise InvariantBroken(f"record {short(record.id)} has no source row; the run is stopped")


def _read_references(
    case: CaseInput, pack: WorkflowPack, ports: Ports
) -> tuple[tuple[ReferenceFile, ...], dict[str, Any]]:
    """Reference data, such as a rate file: every kind the pack declares, and no other. It is not
    client data, so consent does not cover it, but each file's hash enters the manifest."""
    readers = {reader.kind: reader for reader in pack.references}
    files: list[ReferenceFile] = []
    parsed: dict[str, Any] = {}
    for kind, ref in case.references:
        reader = readers.get(kind)
        if reader is None:
            raise InputNotUsed(f"{ref} is given as {kind} reference data, which the {pack.id} workflow does not use")
        if kind in parsed:
            raise CaseFileError(f"{kind} reference data is given twice; give one file")
        blob = ports.reader.fetch(ref)
        parsed[kind] = reader.read(blob, ref)
        files.append(ReferenceFile(kind=kind, name=ref, sha256=document_id(blob), size=len(blob)))
    missing = sorted(set(readers) - set(parsed))
    if missing:
        needed = ", ".join(missing)
        raise MissingInput(f"the {pack.id} workflow needs reference data ({needed}); list it under references")
    return tuple(files), parsed


def _readings(readings: Iterable[ScanReading], received: list[tuple[str, bytes, str]]) -> dict[str, ScanReading]:
    """Each reading by its scan's SHA-256. A reading is of a scanned PDF in the case, one to a scan: a reading of a
    file not in the case, or of a PDF with text of its own, is refused, so none sits unread in a run."""
    files = {sha: (ref, blob) for ref, blob, sha in received}
    found: dict[str, ScanReading] = {}
    for reading in readings:
        if reading.document not in files:
            raise CaseFileError(
                f"a reading is of a file that is not in the case (sha256 {short(reading.document)}): "
                "add the scan, or remove its reading"
            )
        ref, blob = files[reading.document]
        if reading.document in found:
            raise CaseFileError(f"{ref} has two readings: give one")
        try:
            pdf.read(blob)
        except pdf.Scanned:
            found[reading.document] = reading
            continue
        except pdf.PdfRefused as exc:
            raise CaseFileError(f"{ref} has a reading, and it cannot be read as a PDF: {exc}") from exc
        raise CaseFileError(f"{ref} has text of its own, which ArthTrace reads as it is: remove its reading")
    return found


def mapped_adapters(maps: Iterable[StatementMap], pack: WorkflowPack) -> tuple[Adapter, ...]:
    """An adapter for each map of a kind this workflow reads, for detection beside the pack's own adapters.
    A firm keeps maps for every workflow, so a map of another kind is not this run's input; one id given
    in two versions is refused. The service checks uploads with the same adapters a run uses."""
    kinds = {spec.kind: spec for spec in pack.maps}
    given: dict[str, int] = {}
    adapters: list[Adapter] = []
    for statement_map in maps:
        if statement_map.id in given:
            versions = f"versions {given[statement_map.id]} and {statement_map.version}"
            raise CaseFileError(f"the map {statement_map.id} is given twice ({versions}); give one")
        given[statement_map.id] = statement_map.version
        spec = kinds.get(statement_map.kind)
        if spec is None:
            continue
        refused = spec.check(statement_map)
        if refused:
            raise CaseFileError(f"map {statement_map.id} v{statement_map.version}: {refused}")
        adapters.append(spec.adapter(statement_map))
    return tuple(adapters)


def _with_rules(result: Any, rules: tuple[dict[str, Any], ...], pack: WorkflowPack) -> Any:
    """The pack's own result carries the rules it applied, for its files: it gets the confirmed ones."""
    if not (is_dataclass(result) and any(item.name == "rules" for item in fields(result))):
        raise InvariantBroken(f"the {pack.id} pack's result carries no rules, so a CA's sign-off cannot reach its files")
    by_id = {rule["id"]: rule for rule in rules}
    return replace(result, rules=tuple(by_id.get(rule["id"], rule) for rule in result.rules))


def run(case: CaseInput, pack: WorkflowPack, ports: Ports) -> RunResult:
    """Pure: same case, pack, rule versions and engine version give the same result."""
    stages: list[tuple[str, str]] = []

    # 1. Intake: consent first, then the CA's inputs, then every document hashed. The same file twice is refused.
    _consent_gate(case, pack)
    case = replace(case, ca_inputs=check_ca_inputs(pack, case.ca_inputs, f"case {case.case_ref}"))
    received: list[tuple[str, bytes, str]] = []
    seen: dict[str, str] = {}
    for ref in case.documents:
        blob = ports.reader.fetch(ref)
        sha = document_id(blob)
        if sha in seen:
            raise DuplicateDocument(f"{ref} and {seen[sha]} are the same file (sha256 {short(sha)}); supply it once")
        seen[sha] = ref
        received.append((ref, blob, sha))
    reference_files, references = _read_references(case, pack, ports)
    readings = _readings(case.readings, received)
    hashed = f"{len(received)} documents" + (f" and {len(reference_files)} reference files" if reference_files else "")
    given = f"; {len(case.ca_inputs)} CA inputs recorded" if case.ca_inputs else ""
    stages.append(("intake", f"consent checked; {hashed} hashed{given}"))

    # 2. Parse: each file detected by its contents and read as raw rows, untouched, by the pack's adapters or by
    # a CA's map of its layout. What a file prints about its holder (a PAN, a name, a client code) is read apart
    # from its rows, for the holder check alone. A scan is read through its reading (kernel/scans.py).
    adapters = pack.adapters + mapped_adapters(case.maps, pack)
    documents: list[Document] = []
    raw_rows: list[RawRow] = []
    marks: list[holders.HolderMark] = []
    used: dict[str, StatementMap] = {}
    parsed = []
    with pdf.scans({sha: scans.text(reading) for sha, reading in readings.items()}) as scanned:
        for ref, blob, sha in received:
            adapter, layout = registry.detect(blob, ref, adapters)
            if adapter.kind not in pack.inputs:
                raise InputNotUsed(f"{ref} is a {adapter.kind} file, which the {pack.id} workflow does not read")
            rows = adapter.parse(blob, layout, sha, ref)
            read_holder = getattr(adapter, "holder", None)
            if read_holder is not None:
                marks.extend(read_holder(blob, layout, sha, ref))
            documents.append(Document(sha256=sha, name=ref, size=len(blob), kind=adapter.kind, layout=layout))
            raw_rows.extend(rows)
            parsed.append((adapter, layout, ref, rows))
            statement_map = getattr(adapter, "statement_map", None)
            if statement_map is not None:
                used[statement_map.id] = statement_map
    missing = sorted(set(pack.required) - {document.kind for document in documents})
    if missing:
        raise MissingInput(f"the {pack.id} workflow needs {', '.join(missing)}, and none was supplied")
    maps_used = tuple(used[key] for key in sorted(used))
    readings_used = tuple(readings[sha] for sha in sorted(scanned))
    read_by = f"; {len(maps_used)} map(s) read their layouts" if maps_used else ""
    read_by += f"; {len(readings_used)} scan(s) read through their readings" if readings_used else ""
    stages.append(("parse", f"{len(raw_rows)} raw rows from {len(documents)} documents{read_by}"))

    # 3. Standardise: raw rows become the pack's records, each tied to its source row.
    records: list[Any] = []
    for adapter, layout, ref, rows in parsed:
        records.extend(adapter.map(rows, layout, ref))
    records_t, raw_rows_t = tuple(records), tuple(raw_rows)
    _check_sources(records_t, raw_rows_t)
    stages.append(("standardise", f"{len(records_t)} {pack.record_group}, each tied to its source row"))

    # 4. Validate: the pack's checks, in order, then the kernel's holder check on every workflow: each file that
    # names its holder must name the same one. The marks' values go no further than this check.
    findings: list[Finding] = []
    checks_run: list[dict[str, str]] = []
    for check in pack.checks:
        findings.extend(check.run(records_t))
        checks_run.append({"id": check.ID, "version": check.VERSION})
    holder_findings, holder_summary = holders.check(tuple(documents), marks)
    marks.clear()
    findings.extend(holder_findings)
    checks_run.append({"id": holders.ID, "version": holders.VERSION})
    if readings_used:  # a scan's figures came from OCR: E19, for a CA to check against the scan
        findings.extend(scans.check(readings_used, records_t))
        checks_run.append({"id": scans.ID, "version": scans.VERSION})
    names = ", ".join([check.ID for check in pack.checks] + [holders.ID] + ([scans.ID] if readings_used else []))
    stages.append(("validate", f"{len(findings)} findings from {names}"))

    # 5. Match: the pack pairs the records that count across their sources, if it has a match step. A
    # CA's decisions are inputs: a rejected exception reverses what its check set aside (model.set_aside).
    excluded = excluded_record_ids(findings, case.decisions)
    counted = tuple(record for record in records_t if record.id not in excluded)
    matching = pack.match(counted, case) if pack.match is not None else None
    if matching is not None:
        findings.extend(matching.findings)
    stages.append(("match", matching.note if matching is not None else pack.match_note))

    # 6. Compute: the pack's rules, on the records that count after matching, and what it matched.
    excluded = excluded_record_ids(findings, case.decisions)
    counted = tuple(record for record in records_t if record.id not in excluded)
    if matching is None:
        computation = pack.compute(counted, case, references)
    else:
        computation = pack.compute(counted, case, references, matching.result)
    findings.extend(computation.findings)
    stages.append(("compute", computation.note))

    # The CA's sign-offs on rule versions are inputs too: a rule one covers exactly is marked confirmed,
    # with the CA's reference and the day, in the manifest and in the pack's own files.
    confirmed = 0
    if case.rule_confirmations:
        rules = confirm(computation.rules, case.rule_confirmations)
        confirmed = sum(1 for before, after in zip(computation.rules, rules) if before != after)
        if confirmed:
            computation = replace(computation, rules=rules, result=_with_rules(computation.result, rules, pack))

    # 7 and 8. Classify, then review: the pack's classification note, then the CA's decisions.
    stages.append(("classify", pack.classify_note))
    latest = latest_decisions(case.decisions)
    reversed_count = sum(1 for finding in findings if latest.get(finding.id) == "rejected")
    review_note = f"{len(case.decisions)} CA decisions recorded; they enter the manifest as inputs"
    if confirmed:
        review_note += f"; {confirmed} rule version(s) confirmed by a CA"
    if reversed_count:
        review_note += f", and {reversed_count} rejected exception(s) reverse what their checks set aside"
    stages.append(("review", review_note))

    # 9. Export: the manifest. Files are written by the caller.
    findings_t = tuple(sorted(findings, key=lambda finding: finding.id))
    documents_t = tuple(documents)
    body, sha = manifest_module.build(
        case=case,
        pack=pack,
        checks=checks_run,
        documents=documents_t,
        raw_rows=raw_rows_t,
        records=records_t,
        findings=findings_t,
        computation=computation,
        references=reference_files,
        matching=matching,
        holders=holder_summary,
        maps=maps_used,
        readings=readings_used,
    )
    stages.append(("export", f"manifest {short(sha)}"))

    for document in documents_t:
        ports.events.emit(
            {
                "type": "document.processed",
                "case_ref": case.case_ref,
                "kind": document.kind,
                "layout": document.layout,
                "sha256": document.sha256,
                "at": ports.clock.now(),
            }
        )
    ports.events.emit(
        {
            "type": "run.completed",
            "case_ref": case.case_ref,
            "pack": pack.id,
            "documents": len(documents_t),
            pack.record_group: len(records_t),
            "findings": len(findings_t),
            "manifest_sha256": sha,
            "at": ports.clock.now(),
        }
    )

    return RunResult(
        documents=documents_t,
        raw_rows=raw_rows_t,
        records=records_t,
        findings=findings_t,
        manifest=body,
        manifest_sha256=sha,
        stages=tuple(stages),
        pack=pack,
        computed=computation.result,
        references=reference_files,
        decisions=tuple(case.decisions),
        matched=matching.result if matching is not None else None,
        holders=holder_summary,
        maps=maps_used,
        readings=readings_used,
    )
