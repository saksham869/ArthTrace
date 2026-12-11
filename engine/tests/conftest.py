import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "testpack"))

import make_pack  # noqa: E402


@pytest.fixture(scope="session")
def packs(tmp_path_factory) -> Path:
    """The synthetic clean and seeded cases, built once per test session."""
    out = tmp_path_factory.mktemp("packs")
    make_pack.build(out)
    return out
