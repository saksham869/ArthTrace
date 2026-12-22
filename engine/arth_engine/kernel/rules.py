"""Rule versions by jurisdiction and date.

A rule keeps its name across places and years, but the law behind it changes. In India, rule 115 of
the Income-tax Rules, 1962 gave way to rule 206 of the Income-tax Rules, 2026 for income from tax
year 2026-27. A RuleBook holds every version of the rules a pack uses, each with its jurisdiction,
the dates the engine applies it to, its legal basis, its parameters and whether a CA has confirmed
it. pick() returns the one version for a jurisdiction and a date, and refuses when none applies: a
period whose law nobody has checked is refused, not guessed. Two versions that would both apply are
refused when the book is built. A run's manifest lists the versions it used, so every run is tied
to the law as the engine applied it.

A CA signs off a rule version (model.RuleConfirmation): the sign-off names the rule's id, version and
parameter hash, so it covers that version only. confirm() marks the rules a run applied that a sign-off
covers. Each pack lists the rules it can apply as RuleInfo, for a CA to review before signing off.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from ..errors import RuleMissing
from ..model import RuleConfirmation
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


@dataclass(frozen=True)
class RuleInfo:
    """A rule as a CA reviews it before signing it off: what the engine applies, in words and parameters,
    where and when, and the hash a sign-off names. A pack lists every rule it can apply."""

    id: str
    version: str
    basis: str  # the law, standard or method it follows, in words
    params: dict[str, Any]
    jurisdiction: str | None = None  # None for arithmetic that is the same everywhere, such as a ledger's totals
    applies_from: date | None = None
    applies_to: date | None = None

    @property
    def params_sha256(self) -> str:
        return digest(self.params)

    def __hash__(self) -> int:  # its parameters are a dict, so it hashes by their digest; a pack stays hashable
        return hash((self.id, self.version, self.params_sha256, self.jurisdiction, self.applies_from, self.applies_to))

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "version": self.version,
            "basis": self.basis,
            "params": self.params,
            "params_sha256": self.params_sha256,
            "jurisdiction": self.jurisdiction,
            "applies_from": self.applies_from.isoformat() if self.applies_from else None,
            "applies_to": self.applies_to.isoformat() if self.applies_to else None,
        }

    @classmethod
    def of(cls, version: RuleVersion) -> RuleInfo:
        return cls(
            id=version.id,
            version=version.version,
            basis=version.basis,
            params=version.params,
            jurisdiction=version.jurisdiction,
            applies_from=version.applies_from,
            applies_to=version.applies_to,
        )


def confirm(rules: Iterable[Mapping[str, Any]], confirmations: Iterable[RuleConfirmation]) -> tuple[dict[str, Any], ...]:
    """Each rule a run applied, marked as confirmed when a CA's sign-off covers exactly that version, with
    the CA's reference and the day; when several do, the earliest counts. A rule no sign-off covers is
    left as it was."""
    listed = sorted(confirmations, key=lambda item: (item.confirmed_on, item.confirmed_by))
    marked = []
    for rule in rules:
        found = next((item for item in listed if item.covers(rule)), None)
        if found is None:
            marked.append(dict(rule))
        else:
            marked.append(dict(rule, ca_confirmed=True, confirmed_by=found.confirmed_by, confirmed_on=found.confirmed_on))
    return tuple(marked)


def confirmed_text(rule: Mapping[str, Any]) -> str:
    """For a working paper: who confirmed the rule and when, or that nobody has yet."""
    if not rule.get("ca_confirmed"):
        return "not yet"
    if rule.get("confirmed_by") and rule.get("confirmed_on"):
        return f"yes, by {rule['confirmed_by']} on {rule['confirmed_on']}"
    return "yes"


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

    def versions(self) -> tuple[RuleVersion, ...]:
        """Every version in the book, by rule, jurisdiction and start date."""
        return tuple(version for key in sorted(self._versions) for version in self._versions[key])

    def pick(self, rule_id: str, jurisdiction: str, on: date) -> RuleVersion:
        for version in self._versions.get((rule_id, jurisdiction), []):
            if version.covers(on):
                return version
        raise RuleMissing(
            f"no version of {rule_id} applies in {jurisdiction} on {on.isoformat()}; "
            "the law for that period has to be checked and added before the engine uses it"
        )
