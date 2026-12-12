"""run(): the nine stages, in order.

Pure: the same case, pack, rule versions and engine version give the same result. Each stage reads
only what earlier stages produced and never edits it. Built so far: intake, parse, standardise,
validate, compute (FIFO P&L and ICAI turnover), classify and export. Match arrives with the contract
notes in week 2, and review with the CA's decisions in week 4.
"""
from __future__ import annotations

from . import compute
from . import manifest as manifest_module
from . import registry
from .errors import ConsentMissing, DuplicateDocument, InputNotUsed, InvariantBroken, MissingInput
from .kernel.ids import document_id, short
from .model import CaseInput, Document, Finding, RawRow, RunResult, Trade, excluded_trade_ids
from .packs import WorkflowPack
from .ports import Ports

STAGES = ("intake", "parse", "standardise", "validate", "match", "compute", "classify", "review", "export")


def _consent_gate(case: CaseInput, pack: WorkflowPack) -> None:
    consent = case.consent
    if consent is None:
        raise ConsentMissing(f"case {case.case_ref}: no consent record, so the run is refused")
    if consent.withdrawn_at:
        raise ConsentMissing(f"case {case.case_ref}: consent was withdrawn at {consent.withdrawn_at}")
    if pack.purpose not in consent.purposes:
        raise ConsentMissing(f"case {case.case_ref}: consent does not cover the purpose {pack.purpose!r}")


def _check_sources(trades: tuple[Trade, ...], raw_rows: tuple[RawRow, ...]) -> None:
    raw_by_id = {row.id: row for row in raw_rows}
    for trade in trades:
        row = raw_by_id.get(trade.raw_row_id)
        if row is None or row.source != trade.source:
            raise InvariantBroken(f"trade {short(trade.id)} has no source row; the run is stopped")


def run(case: CaseInput, pack: WorkflowPack, ports: Ports) -> RunResult:
    """Pure: same case, pack, rule versions and engine version give the same result."""
    stages: list[tuple[str, str]] = []

    # 1. Intake: consent first, then every document hashed. The same file twice is refused.
    _consent_gate(case, pack)
    received: list[tuple[str, bytes, str]] = []
    seen: dict[str, str] = {}
    for ref in case.documents:
        blob = ports.reader.fetch(ref)
        sha = document_id(blob)
        if sha in seen:
            raise DuplicateDocument(f"{ref} and {seen[sha]} are the same file (sha256 {short(sha)}); supply it once")
        seen[sha] = ref
        received.append((ref, blob, sha))
    stages.append(("intake", f"consent checked; {len(received)} documents hashed"))

    # 2. Parse: each file detected by its contents and read as raw rows, untouched.
    documents: list[Document] = []
    raw_rows: list[RawRow] = []
    parsed = []
    for ref, blob, sha in received:
        adapter, layout = registry.detect(blob, ref)
        if adapter.kind not in pack.inputs:
            raise InputNotUsed(f"{ref} is a {adapter.kind} file, which the {pack.id} workflow does not read")
        rows = adapter.parse(blob, layout, sha, ref)
        documents.append(Document(sha256=sha, name=ref, size=len(blob), kind=adapter.kind, layout=layout))
        raw_rows.extend(rows)
        parsed.append((adapter, layout, ref, rows))
    missing = sorted(set(pack.required) - {document.kind for document in documents})
    if missing:
        raise MissingInput(f"the {pack.id} workflow needs {', '.join(missing)}, and none was supplied")
    stages.append(("parse", f"{len(raw_rows)} raw rows from {len(documents)} documents"))

    # 3. Standardise: raw rows become canonical records, each tied to its source row.
    trades: list[Trade] = []
    for adapter, layout, ref, rows in parsed:
        trades.extend(adapter.map(rows, layout, ref))
    trades_t, raw_rows_t = tuple(trades), tuple(raw_rows)
    _check_sources(trades_t, raw_rows_t)
    stages.append(("standardise", f"{len(trades_t)} trades, each tied to its source row"))

    # 4. Validate: each file checked on its own.
    findings: list[Finding] = []
    checks_run: list[dict[str, str]] = []
    for check_id in pack.checks:
        check = registry.CHECKS[check_id]
        findings.extend(check.run(trades_t))
        checks_run.append({"id": check.ID, "version": check.VERSION})
    stages.append(("validate", f"{len(findings)} findings from {', '.join(pack.checks) or 'no checks'}"))

    # 5. Match: R1 and R8 against the contract notes, from week 2.
    stages.append(("match", "week 2: R1 and R8 against contract notes"))

    # 6. Compute: FIFO P&L, open positions and ICAI turnover, on the trades that count.
    excluded = excluded_trade_ids(findings)
    counted = tuple(trade for trade in trades_t if trade.id not in excluded)
    pnl = compute.run(counted, case.tax_year)
    findings.extend(compute.findings(pnl))
    stages.append(
        (
            "compute",
            f"{len(pnl.matches)} closed quantities, {len(pnl.open_positions)} positions open, "
            f"{len(pnl.unmatched_sales)} sales with no purchase in the files",
        )
    )

    # 7. Classify: each closed quantity already sits in its default bucket; findings carry their type.
    stages.append(("classify", "F&O as non-speculative business, same-day equity as speculative, delivery as capital gains"))
    stages.append(("review", f"{len(case.decisions)} CA decisions recorded; they enter the manifest as inputs"))

    # 9. Export: the manifest. Files are written by the caller.
    findings_t = tuple(sorted(findings, key=lambda finding: finding.id))
    documents_t = tuple(documents)
    body, sha = manifest_module.build(
        case=case,
        pack=pack,
        checks=checks_run,
        documents=documents_t,
        raw_rows=raw_rows_t,
        trades=trades_t,
        findings=findings_t,
        pnl=pnl,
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
            "trades": len(trades_t),
            "findings": len(findings_t),
            "manifest_sha256": sha,
            "at": ports.clock.now(),
        }
    )

    return RunResult(
        documents=documents_t,
        raw_rows=raw_rows_t,
        trades=trades_t,
        findings=findings_t,
        manifest=body,
        manifest_sha256=sha,
        stages=tuple(stages),
        pnl=pnl,
    )
