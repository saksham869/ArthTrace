"""Which engine produced a result.

The Engine Spec asks for the code commit plus the lockfile hash. A commit is not available when the
code arrives as a zip, so the engine hashes its own source files instead: a clone and a zip of the
same code agree, and any change to the code shows up in every manifest it produces.
"""
from __future__ import annotations

import hashlib
from importlib import metadata
from pathlib import Path

ENGINE_NAME = "arth_engine"
ENGINE_VERSION = "0.2.0"

# Runtime dependencies whose installed versions enter the engine identity. openpyxl writes the
# working paper; pdfminer.six reads the characters of PDF statements; lxml joins with the
# contract-note XML.
RUNTIME_DEPENDENCIES: tuple[str, ...] = ("openpyxl", "pdfminer.six")


def _code_digest() -> str:
    package = Path(__file__).resolve().parent
    files = sorted(package.rglob("*.py"), key=lambda path: path.relative_to(package).as_posix())
    digest = hashlib.sha256()
    for path in files:
        relative = path.relative_to(package).as_posix()
        source = path.read_bytes().replace(b"\r\n", b"\n")  # Windows checkouts hash the same
        digest.update(relative.encode("utf-8") + b"\x00" + source + b"\x00")
    return digest.hexdigest()


def _dependencies() -> dict[str, str]:
    return {name: metadata.version(name) for name in sorted(RUNTIME_DEPENDENCIES)}


CODE_DIGEST = _code_digest()


def engine_identity() -> dict:
    return {
        "name": ENGINE_NAME,
        "version": ENGINE_VERSION,
        "code_digest": CODE_DIGEST,
        "dependencies": _dependencies(),
    }
