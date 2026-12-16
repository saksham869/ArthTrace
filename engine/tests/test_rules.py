"""Rule versions by jurisdiction and date (kernel/rules.py)."""
from __future__ import annotations

from datetime import date

import pytest

from arth_engine.errors import RuleMissing
from arth_engine.kernel.rules import RuleBook, RuleVersion


def version(basis: str, start: date, end: date | None, jurisdiction: str = "IN", **params) -> RuleVersion:
    return RuleVersion(
        id="TEST-RULE",
        version="0.1.0",
        jurisdiction=jurisdiction,
        applies_from=start,
        applies_to=end,
        basis=basis,
        params={"law": basis, **params},
    )


OLD = version("old law", date(2025, 4, 1), date(2026, 3, 31))
NEW = version("new law", date(2026, 4, 1), None)


def test_the_version_in_force_on_the_date_is_picked():
    book = RuleBook([NEW, OLD])
    assert book.pick("TEST-RULE", "IN", date(2026, 3, 31)) is OLD
    assert book.pick("TEST-RULE", "IN", date(2026, 4, 1)) is NEW
    assert book.pick("TEST-RULE", "IN", date(2031, 1, 1)) is NEW


def test_a_date_or_place_no_version_covers_is_refused():
    book = RuleBook([OLD, NEW])
    with pytest.raises(RuleMissing):
        book.pick("TEST-RULE", "IN", date(2025, 3, 31))
    with pytest.raises(RuleMissing):
        book.pick("TEST-RULE", "AE", date(2026, 6, 1))
    with pytest.raises(RuleMissing):
        book.pick("OTHER-RULE", "IN", date(2026, 6, 1))


def test_two_versions_that_would_both_apply_are_refused():
    with pytest.raises(ValueError):
        RuleBook([OLD, version("overlapping law", date(2026, 3, 1), None)])
    with pytest.raises(ValueError):
        RuleBook([version("open-ended", date(2025, 4, 1), None), NEW])
    with pytest.raises(ValueError):
        RuleBook([version("backwards", date(2026, 4, 1), date(2026, 3, 1))])


def test_each_jurisdiction_keeps_its_own_versions():
    uae = version("UAE law", date(2026, 1, 1), None, jurisdiction="AE")
    book = RuleBook([OLD, NEW, uae])
    assert book.pick("TEST-RULE", "AE", date(2026, 2, 1)) is uae
    assert book.pick("TEST-RULE", "IN", date(2026, 2, 1)) is OLD


def test_the_manifest_entry_names_the_law_and_fingerprints_the_parameters():
    entry = OLD.manifest_entry()
    assert entry == {
        "id": "TEST-RULE",
        "version": "0.1.0",
        "jurisdiction": "IN",
        "applies_from": "2025-04-01",
        "applies_to": "2026-03-31",
        "basis": "old law",
        "params_sha256": entry["params_sha256"],
        "ca_confirmed": False,
    }
    changed = version("old law", date(2025, 4, 1), date(2026, 3, 31), threshold="1")
    assert len(entry["params_sha256"]) == 64 and changed.manifest_entry()["params_sha256"] != entry["params_sha256"]
