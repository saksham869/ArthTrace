"""Rule versions by jurisdiction and date.

A rule keeps its name across places and years, but the law behind it changes. In India, rule 115 of
the Income-tax Rules, 1962 gave way to rule 206 of the Income-tax Rules, 2026 for income from tax
year 2026-27. A RuleBook holds every version of the rules a pack uses, each with its jurisdiction,
the dates the engine applies it to, its legal basis, its parameters and whether a CA has confirmed
it. pick() returns the one version for a jurisdiction and a date, and refuses when none applies: a
period whose law nobody has checked is refused, not guessed. Two versions that would both apply are
refused when the book is built. A run's manifest lists the versions it used, so every run is tied
to the law as the engine applied it.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Any

from ..errors import RuleMissing
from .canonical import digest


@dataclass(frozen=True)
class RuleVersion:
    id: str
    version: str  # the engine's implementation of the rule
    jurisdiction: str  # ISO 3166 two-letter code, such as "IN"
    applies_from: date  # the first day the engine applies this version
    applies_to: date | None  # the last day, or None while it is current
    basis: str  # the law, standard or agreement it follows, in words
    params: dict[str, Any]
    ca_confirmed: bool = False

    def covers(self, on: date) -> bool:
        return self.applies_from <= on and (self.applies_to is None or on <= self.applies_to)

    def manifest_entry(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "version": self.version,
            "jurisdiction": self.jurisdiction,
            "applies_from": self.applies_from.isoformat(),
            "applies_to": self.applies_to.isoformat() if self.applies_to else None,
            "basis": self.basis,
            "params_sha256": digest(self.params),
            "ca_confirmed": self.ca_confirmed,
        }


class RuleBook:
    def __init__(self, versions: Iterable[RuleVersion]):
        self._versions: dict[tuple[str, str], list[RuleVersion]] = {}
        for version in versions:
            if version.applies_to is not None and version.applies_to < version.applies_from:
                raise ValueError(f"{version.id} {version.basis}: it would stop before it starts")
            self._versions.setdefault((version.id, version.jurisdiction), []).append(version)
        for (rule_id, jurisdiction), listed in self._versions.items():
            listed.sort(key=lambda item: item.applies_from)
            for earlier, later in zip(listed, listed[1:]):
                if earlier.applies_to is None or earlier.applies_to >= later.applies_from:
                    raise ValueError(
                        f"{rule_id} in {jurisdiction}: '{earlier.basis}' and '{later.basis}' would both apply "
                        f"on {later.applies_from.isoformat()}"
                    )

    def pick(self, rule_id: str, jurisdiction: str, on: date) -> RuleVersion:
        for version in self._versions.get((rule_id, jurisdiction), []):
            if version.covers(on):
                return version
        raise RuleMissing(
            f"no version of {rule_id} applies in {jurisdiction} on {on.isoformat()}; "
            "the law for that period has to be checked and added before the engine uses it"
        )
