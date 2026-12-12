"""IDs come from content, not counters.

A document is its SHA-256. A record's ID is a hash of its kind, document hash, page and row. A
finding's ID is a hash of its check, check version, code and sorted record IDs. A computed value's ID
is a hash of its rule, rule version, kind and sorted input IDs. A re-run therefore produces the same
IDs (Engine Spec, design rules).
"""
from __future__ import annotations

from collections.abc import Iterable

from .canonical import sha256_hex


def document_id(blob: bytes) -> str:
    return sha256_hex(blob)


def record_id(kind: str, document_sha256: str, page: int | None, row: int) -> str:
    page_part = "-" if page is None else str(page)
    return sha256_hex(f"record|{kind}|{document_sha256}|{page_part}|{row}".encode("utf-8"))


def finding_id(check_id: str, check_version: str, code: str, record_ids: Iterable[str]) -> str:
    joined = ",".join(sorted(record_ids))
    return sha256_hex(f"finding|{check_id}|{check_version}|{code}|{joined}".encode("utf-8"))


def value_id(rule_id: str, rule_version: str, kind: str, input_ids: Iterable[str]) -> str:
    """A computed value's ID: its rule, rule version, what it is, and the sorted IDs it was made from."""
    joined = ",".join(sorted(input_ids))
    return sha256_hex(f"value|{rule_id}|{rule_version}|{kind}|{joined}".encode("utf-8"))


def short(identifier: str) -> str:
    """The first 12 characters, for people to read and type."""
    return identifier[:12]
