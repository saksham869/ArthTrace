"""Records the engine works with (Engine Spec, data model). All are immutable.

Every record points back to the raw row it came from. The engine never stores a name or PAN: a case
carries a client reference, and the app layer maps it to the person.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any


@dataclass(frozen=True)
class Consent:
    notice_version: str
    purposes: tuple[str, ...]
    data_categories: tuple[str, ...]
    given_at: str
    channel: str
    withdrawn_at: str | None = None


@dataclass(frozen=True)
class CaseInput:
    firm_ref: str
    case_ref: str  # the client reference, never a name or PAN
    tax_year: str  # financial year, for example "2025-26"
    consent: Consent | None
    documents: tuple[str, ...]  # references the document reader can fetch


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
class SourceLocation:
    document_sha256: str
    page: int | None  # None for CSV files
    row: int  # line number in the file; the header is row 1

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
class Trade:
    id: str
    raw_row_id: str
    trade_id: str
    order_id: str
    instrument_key: str
    symbol: str
    isin: str | None
    exchange: str
    segment: str  # "EQ" or "FO"
    side: str  # "BUY" or "SELL"
    quantity: int
    price: Decimal  # fixed at 6 places
    trade_date: str  # YYYY-MM-DD
    trade_time: str  # ISO 8601 with +05:30 stated
    expiry_date: str | None
    settlement_date: str | None  # filled from contract notes from week 2
    source: SourceLocation

    def to_canonical(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "raw_row_id": self.raw_row_id,
            "trade_id": self.trade_id,
            "order_id": self.order_id,
            "instrument_key": self.instrument_key,
            "symbol": self.symbol,
            "isin": self.isin,
            "exchange": self.exchange,
            "segment": self.segment,
            "side": self.side,
            "quantity": self.quantity,
            "price": self.price,
            "trade_date": self.trade_date,
            "trade_time": self.trade_time,
            "expiry_date": self.expiry_date,
            "settlement_date": self.settlement_date,
            "source": self.source.to_canonical(),
        }

    def facts(self) -> dict[str, Any]:
        """What the trade says, without where it was found."""
        data = self.to_canonical()
        for key in ("id", "raw_row_id", "source"):
            data.pop(key)
        return data


@dataclass(frozen=True)
class Finding:
    """Something a check found. It carries its exception type (E1 to E14) and severity."""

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
    trades: tuple[Trade, ...]
    findings: tuple[Finding, ...]
    manifest: dict[str, Any]
    manifest_sha256: str
    stages: tuple[tuple[str, str], ...]  # what each stage did; kept out of the hash

    @property
    def excluded_trade_ids(self) -> frozenset[str]:
        """Trades a check has set aside, such as the second copy of a duplicate row."""
        excluded: set[str] = set()
        for finding in self.findings:
            excluded.update(finding.detail.get("excluded", ()))
        return frozenset(excluded)

    @property
    def counted_trades(self) -> tuple[Trade, ...]:
        excluded = self.excluded_trade_ids
        return tuple(trade for trade in self.trades if trade.id not in excluded)
