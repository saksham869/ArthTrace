"""Writing a run's files: shared by the command line and the service.

    manifest.json      the manifest and its hash
    trades.jsonl       every trade, canonical
    raw_rows.jsonl     every raw row, as the file had it
    findings.json      every finding
    pnl.json           realised P&L, open positions, unmatched sales and totals
    documents.json     file names, hashes, kinds and layouts
    working_paper.xlsx the CA's working paper, then its formula check

Times and stage notes go in run.json, outside the manifest hash; the caller writes that.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .export import formula_check, workbook
from .kernel.canonical import canonical_bytes
from .model import CaseInput, RunResult


def write_json(path: Path, value: Any) -> None:
    plain = json.loads(canonical_bytes(value))  # decimals become strings exactly as hashed
    path.write_bytes((json.dumps(plain, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8"))


def write_jsonl(path: Path, values: list[Any]) -> None:
    path.write_bytes(b"".join(canonical_bytes(value) + b"\n" for value in values))


def write_all(result: RunResult, case: CaseInput, out: Path) -> formula_check.FormulaCheck:
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "manifest.json", {"manifest": result.manifest, "manifest_sha256": result.manifest_sha256})
    write_jsonl(out / "trades.jsonl", [trade.to_canonical() for trade in sorted(result.trades, key=lambda t: t.id)])
    write_jsonl(out / "raw_rows.jsonl", [row.to_canonical() for row in sorted(result.raw_rows, key=lambda r: r.id)])
    write_json(out / "findings.json", [finding.to_canonical() for finding in result.findings])
    if result.pnl is not None:
        write_json(
            out / "pnl.json",
            {
                "note": "Realised P&L first in, first out, and ICAI turnover, before charges. Exact values.",
                "rules": list(result.pnl.rules),
                "totals": result.pnl.totals,
                "matches": [match.to_canonical() for match in result.pnl.matches],
                "open_positions": [position.to_canonical() for position in result.pnl.open_positions],
                "unmatched_sales": [sale.to_canonical() for sale in result.pnl.unmatched_sales],
            },
        )
    write_json(
        out / "documents.json",
        [
            {"name": d.name, "sha256": d.sha256, "size": d.size, "kind": d.kind, "layout": d.layout}
            for d in result.documents
        ],
    )
    paper = out / "working_paper.xlsx"
    checkpoints = workbook.write(result, case.firm_ref, case.case_ref, case.tax_year, paper, decisions=case.decisions)
    return formula_check.check(paper, checkpoints)
