import os
import sys
from pathlib import Path

import pytest

from arth_engine.export import formula_check

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "testpack"))

import make_pack  # noqa: E402


def pytest_sessionstart(session):
    """CI's formula-check job sets ARTH_REQUIRE_LIBREOFFICE, so a missing LibreOffice fails the job
    instead of letting the recalculation tests skip and pass."""
    if os.environ.get("ARTH_REQUIRE_LIBREOFFICE") and formula_check.find_libreoffice() is None:
        raise pytest.UsageError("ARTH_REQUIRE_LIBREOFFICE is set, but LibreOffice is not installed")


@pytest.fixture(scope="session")
def packs(tmp_path_factory) -> Path:
    """The synthetic clean and seeded cases, built once per test session."""
    out = tmp_path_factory.mktemp("packs")
    make_pack.build(out)
    return out
