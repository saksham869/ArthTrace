"""The kernel never imports a pack (shared-engine plan, step 2).

Packs may import the kernel. The kernel is every module of arth_engine outside packs/, except the
command line, which picks the pack it runs, as the service does. A kernel module that imported a
pack would tie every later workflow to that one, so this test fails the build first.
"""
from __future__ import annotations

import ast
from pathlib import Path

import arth_engine

PACKAGE = Path(arth_engine.__file__).resolve().parent
ENTRY_POINTS = {"cli.py"}


def module_name(path: Path) -> str:
    parts = list(path.relative_to(PACKAGE.parent).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def imports_of(module: str, source: str, is_package: bool = False) -> list[str]:
    """Every module a source file imports, with relative imports resolved."""
    package = module if is_package else module.rpartition(".")[0]
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.split(".")[: len(package.split(".")) - node.level + 1]
                target = ".".join(base + ([node.module] if node.module else []))
            else:
                target = node.module or ""
            found.append(target)
            found.extend(f"{target}.{alias.name}" for alias in node.names)  # from arth_engine import packs
    return found


def kernel_modules() -> list[Path]:
    return sorted(
        path
        for path in PACKAGE.rglob("*.py")
        if "packs" not in path.relative_to(PACKAGE).parts and path.relative_to(PACKAGE).as_posix() not in ENTRY_POINTS
    )


def reaches_a_pack(name: str) -> bool:
    return name == "arth_engine.packs" or name.startswith("arth_engine.packs.")


def test_the_kernel_never_imports_a_pack():
    offenders = []
    for path in kernel_modules():
        source = path.read_text(encoding="utf-8")
        for name in imports_of(module_name(path), source, is_package=path.name == "__init__.py"):
            if reaches_a_pack(name):
                offenders.append(f"{path.relative_to(PACKAGE).as_posix()} imports {name}")
    assert offenders == []


def test_the_kernel_is_what_this_test_thinks_it_is():
    names = {path.relative_to(PACKAGE).as_posix() for path in kernel_modules()}
    assert {"runner.py", "manifest.py", "model.py", "workflow.py", "outputs.py", "kernel/canonical.py"} <= names
    assert not any(name.startswith("packs/") for name in names)


def test_relative_and_absolute_imports_of_a_pack_are_caught():
    caught = [
        imports_of("arth_engine.runner", "from .packs import ITR3_FNO"),
        imports_of("arth_engine.export.formula_check", "from ..packs.itr3_fno import export"),
        imports_of("arth_engine.kernel", "from .. import packs", is_package=True),
        imports_of("arth_engine.outputs", "import arth_engine.packs.capital_markets.workbook"),
        imports_of("arth_engine.manifest", "from arth_engine import packs"),
    ]
    assert all(any(reaches_a_pack(name) for name in names) for names in caught)
    assert not any(reaches_a_pack(name) for name in imports_of("arth_engine.runner", "from . import registry"))
