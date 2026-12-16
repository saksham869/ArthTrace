"""Writing a run's files: shared by the command line and the service.

The kernel writes what every run has:

    manifest.json      the manifest and its hash
    <records>.jsonl    every mapped record, canonical, under the pack's name for them (trades.jsonl)
    raw_rows.jsonl     every raw row, as the file had it
    findings.json      every finding
    documents.json     file names, hashes, kinds and layouts
    references.json    reference files' kinds, names and hashes, when the run read any

then the pack writes its own files for people and returns their formula check. For ITR-3 F&O that
is pnl.json and working_paper.xlsx (packs/itr3_fno.py).

Times and stage notes go in run.json, outside the manifest hash; the caller writes that.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .export.formula_check import FormulaCheck
from .kernel.canonical import canonical_bytes
from .model import CaseInput, RunResult


def write_json(path: Path, value: Any) -> None:
    plain = json.loads(canonical_bytes(value))  # decimals become strings exactly as hashed
    path.write_bytes((json.dumps(plain, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8"))


def write_jsonl(path: Path, values: list[Any]) -> None:
    path.write_bytes(b"".join(canonical_bytes(value) + b"\n" for value in values))


def write_all(result: RunResult, case: CaseInput, out: Path) -> FormulaCheck:
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "manifest.json", {"manifest": result.manifest, "manifest_sha256": result.manifest_sha256})
    records = sorted(result.records, key=lambda record: record.id)
    write_jsonl(out / f"{result.pack.record_group}.jsonl", [record.to_canonical() for record in records])
    write_jsonl(out / "raw_rows.jsonl", [row.to_canonical() for row in sorted(result.raw_rows, key=lambda r: r.id)])
    write_json(out / "findings.json", [finding.to_canonical() for finding in result.findings])
    write_json(
        out / "documents.json",
        [
            {"name": d.name, "sha256": d.sha256, "size": d.size, "kind": d.kind, "layout": d.layout}
            for d in result.documents
        ],
    )
    if result.references:
        write_json(
            out / "references.json",
            [{"kind": f.kind, "name": f.name, "sha256": f.sha256, "size": f.size} for f in result.references],
        )
    return result.pack.export(result, case, out)
