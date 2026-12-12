"""The manifest: one canonical JSON document whose SHA-256 is the run's fingerprint.

It holds the engine identity, each check's and rule's version, each input document's SHA-256, kind
and layout, the CA's decisions, digests of every record and computed value, the findings, and the
computed totals (Engine Spec, manifest). It holds no file names and no times, so the same files,
rules, engine and decisions give the same hash on any machine, from any folder.
"""
from __future__ import annotations

from typing import Any

from .kernel.canonical import digest
from .model import CaseInput, Document, Finding, PnlResult, RawRow, Trade
from .packs import WorkflowPack
from .version import engine_identity

FORMAT = "arthtrace.manifest/0.2"


def _digest_of(records) -> dict[str, Any]:
    canonical = sorted((record.to_canonical() for record in records), key=lambda item: item["id"])
    return {"count": len(canonical), "digest": digest(canonical)}


def build(
    *,
    case: CaseInput,
    pack: WorkflowPack,
    checks: list[dict[str, str]],
    documents: tuple[Document, ...],
    raw_rows: tuple[RawRow, ...],
    trades: tuple[Trade, ...],
    findings: tuple[Finding, ...],
    pnl: PnlResult,
) -> tuple[dict[str, Any], str]:
    body = {
        "format": FORMAT,
        "engine": engine_identity(),
        "pack": {"id": pack.id, "version": pack.version},
        "case": {"firm_ref": case.firm_ref, "case_ref": case.case_ref, "tax_year": case.tax_year},
        "rules": sorted(pnl.rules, key=lambda rule: rule["id"]),
        "checks": sorted(checks, key=lambda check: check["id"]),
        "inputs": sorted((document.manifest_entry() for document in documents), key=lambda entry: entry["sha256"]),
        "records": {
            "raw_rows": _digest_of(raw_rows),
            "trades": _digest_of(trades),
            "pnl_matches": _digest_of(pnl.matches),
            "open_positions": _digest_of(pnl.open_positions),
            "unmatched_sales": _digest_of(pnl.unmatched_sales),
        },
        "computed": pnl.totals,
        "findings": sorted((finding.to_canonical() for finding in findings), key=lambda item: item["id"]),
        "decisions": sorted(  # the CA's review decisions, which count as inputs
            (decision.to_canonical() for decision in case.decisions), key=lambda item: item["exception_id"]
        ),
        "working_paper": [],  # every schedule field, from week 3
    }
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
