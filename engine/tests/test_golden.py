"""Golden values: today's results, pinned before the F&O code moves out of the kernel.

Step 1 of the shared-engine plan. Step 2 moves the FIFO and turnover rules, the ITR-3 working paper
and the NSE symbol parser into a pack, and that move must not change a single result. These tests
pin, for the clean case and the seeded case:

- a digest of each manifest section except the engine identity;
- the computed totals, written out so people can read them;
- the working paper's content: every part of the xlsx, uncompressed.

They leave out what any code change alters on purpose: the engine's code digest, and the manifest
hash made from it. The working paper prints both, so they are masked before hashing. It also names
the openpyxl version, which is why CI installs the versions in uv.lock: the digest moves only when
the lock does.

A change that is meant to move a pinned value, such as a corrected rule, a new manifest format or a
new openpyxl, updates the value here in the same commit and gives the reason in the commit message.
"""
from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

import pytest

from arth_engine.kernel.canonical import canonical_bytes, digest
from arth_engine.kernel.ids import short
from arth_engine.local import load_case, local_ports
from arth_engine.outputs import write_all
from arth_engine.packs import ITR3_FNO
from arth_engine.runner import run
from arth_engine.version import CODE_DIGEST

CASES = ("clean", "seeded")

# Pinned on 16 Dec 2026 from engine 0.2.0 at commit b09d1e5, openpyxl 3.1.5. Re-pinned on 17 Dec 2026
# for manifest format 0.3, which adds the reference files: only format and references changed. Re-pinned
# on 18 Dec 2026 for manifest format 0.4, which adds the CA's inputs: only format and ca_inputs changed.
# Re-pinned on 22 Dec 2026 for manifest format 0.5, where a rule can name the CA who confirmed it: only
# format changed. The working paper's rule table gained its "CA confirmed" column ("not yet" for both rules).
# Re-pinned on 22 Dec 2026 for manifest format 0.6, which adds the holder check: format and checks changed,
# and the new holders section says the tradebooks name no holder. The working paper's Cover gained a Holder
# line, and its Sources tab a holder table, which says the same. Re-pinned on 23 Dec 2026 for manifest
# format 0.7, which adds the maps a CA wrote for layouts no adapter reads: only format changed, and the new
# maps section is empty, since the tradebooks are read by their own adapter. The working paper is unchanged.
SECTIONS: dict[str, dict[str, str]] = {
    "clean": {
        "ca_inputs": "44136fa355b3",
        "case": "8b46a1a91e9f",
        "checks": "2325d0482f5d",
        "computed": "5624d5b2ecfd",
        "decisions": "4f53cda18c2b",
        "findings": "4f53cda18c2b",
        "format": "eee2ab109326",
        "holders": "485a1e504026",
        "inputs": "b39a7cd637e6",
        "maps": "4f53cda18c2b",
        "pack": "735ba2fd653e",
        "records": "e6e7ef093e60",
        "references": "4f53cda18c2b",
        "rules": "0b5dfde61df5",
        "working_paper": "4f53cda18c2b",
    },
    "seeded": {
        "ca_inputs": "44136fa355b3",
        "case": "8b46a1a91e9f",
        "checks": "2325d0482f5d",
        "computed": "5624d5b2ecfd",
        "decisions": "4f53cda18c2b",
        "findings": "b30debf58594",
        "format": "eee2ab109326",
        "holders": "e1e9c96d41ea",
        "inputs": "1da34513db05",
        "maps": "4f53cda18c2b",
        "pack": "735ba2fd653e",
        "records": "4eeb1786ee07",
        "references": "4f53cda18c2b",
        "rules": "0b5dfde61df5",
        "working_paper": "4f53cda18c2b",
    },
}

# The seeded case counts its duplicate row once, so its totals equal the clean case's.
_YEAR_TOTALS = {
    "equity_delivery": {
        "cost": "119449.000000",
        "long_term_gain": "0",
        "matches": 6,
        "sale_value": "115299.000000",
        "short_term_gain": "-4150.000000",
    },
    "equity_intraday": {
        "closing_trades": 15,
        "matches": 17,
        "realised_pnl": "270.950000",
        "turnover_contract_basis": "10406.450000",
        "turnover_trade_basis": "10406.450000",
    },
    "fo": {
        "closing_trades": 37,
        "matches": 45,
        "realised_pnl": "477541.750000",
        "turnover_contract_basis": "1133592.750000",
        "turnover_trade_basis": "1133592.750000",
    },
}
TOTALS: dict[str, dict] = {"clean": _YEAR_TOTALS, "seeded": _YEAR_TOTALS}

WORKING_PAPER: dict[str, str] = {
    "clean": "c0cceb0799f146787ed7d77ba10723dad4ad7299732f9bd7677de70855f8d2c7",
    "seeded": "ac4e11720108c7142e6ec0172abb51a7ec12f2acb0eda7c13034e0c11438d953",
}


def run_case(case_dir: Path):
    case = load_case(case_dir)
    return case, run(case, ITR3_FNO, local_ports(case_dir))


def section_digests(manifest: dict) -> dict[str, str]:
    """The first 12 characters of each section's digest, leaving out the engine identity."""
    return {name: short(digest(value)) for name, value in sorted(manifest.items()) if name != "engine"}


def plain(value):
    """Canonical JSON read back: exact decimals become strings at the scale they carry."""
    return json.loads(canonical_bytes(value))


def masks(manifest_sha256: str) -> tuple[tuple[bytes, bytes], ...]:
    """Full values first, so a short form never leaves half of a full one behind."""
    return (
        (CODE_DIGEST.encode("ascii"), b"<code digest>"),
        (manifest_sha256.encode("ascii"), b"<manifest hash>"),
        (short(CODE_DIGEST).encode("ascii"), b"<code digest>"),
        (short(manifest_sha256).encode("ascii"), b"<manifest hash>"),
    )


def working_paper_parts(path: Path, manifest_sha256: str) -> list[tuple[str, bytes]]:
    """Every part of the xlsx, uncompressed and in name order, with the engine identity masked.

    Reading the parts rather than the zip bytes keeps the zlib build out of the comparison."""
    parts = []
    with zipfile.ZipFile(path) as book:
        for name in sorted(book.namelist()):
            part = book.read(name)
            for value, mask in masks(manifest_sha256):
                part = part.replace(value, mask)
            parts.append((name, part))
    return parts


def working_paper_digest(path: Path, manifest_sha256: str) -> str:
    total = hashlib.sha256()
    for name, part in working_paper_parts(path, manifest_sha256):
        total.update(name.encode("utf-8") + b"\x00" + part + b"\x00")
    return total.hexdigest()


@pytest.mark.parametrize("name", CASES)
def test_manifest_sections_match_the_golden_digests(packs, name):
    _, result = run_case(packs / name)
    assert section_digests(result.manifest) == SECTIONS[name]


@pytest.mark.parametrize("name", CASES)
def test_totals_match_the_golden_figures(packs, name):
    _, result = run_case(packs / name)
    assert plain(result.manifest["computed"]) == TOTALS[name]


@pytest.mark.parametrize("name", CASES)
def test_working_paper_content_matches_the_golden_digest(packs, tmp_path, name):
    case, result = run_case(packs / name)
    write_all(result, case, tmp_path)
    assert working_paper_digest(tmp_path / "working_paper.xlsx", result.manifest_sha256) == WORKING_PAPER[name]


def test_the_working_paper_prints_the_engine_identity_and_the_digest_masks_it(packs, tmp_path):
    """If the paper ever printed the code digest in another form, every code change would move the
    golden digest. This catches that early: both values are printed, and none survive masking."""
    case, result = run_case(packs / "clean")
    write_all(result, case, tmp_path)
    paper = tmp_path / "working_paper.xlsx"
    with zipfile.ZipFile(paper) as book:
        raw = b"".join(book.read(name) for name in book.namelist())
    assert CODE_DIGEST.encode("ascii") in raw
    assert result.manifest_sha256.encode("ascii") in raw
    masked = b"".join(part for _, part in working_paper_parts(paper, result.manifest_sha256))
    for value, _ in masks(result.manifest_sha256):
        assert value not in masked
