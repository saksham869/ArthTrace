"""Everything outside the engine comes in or goes out through these ports (Engine Spec, ports).

In:  a clock (for times kept out of the hash) and a document reader (bytes by reference).
Out: usage and audit events. Draft requests for AI explanations join in week 3.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class Clock(Protocol):
    def now(self) -> str:
        """The current time as ISO 8601. Used only for times kept out of the hash."""


class DocumentReader(Protocol):
    def fetch(self, ref: str) -> bytes:
        """The bytes of one document."""


class EventSink(Protocol):
    def emit(self, event: dict) -> None:
        """Record a usage or audit event. The service stores these for metering and access logs."""


@dataclass(frozen=True)
class Ports:
    reader: DocumentReader
    clock: Clock
    events: EventSink
