"""Builds ArthTrace as a folder a CA firm unzips and starts, and zips it: a standalone Python holding ArthTrace and the
versions in service/uv.lock, the screens built as plain files, and the start file. CI builds the Windows zip on
Windows and tries it with check_bundle.py.

    uv python install 3.12.13
    python packaging/build_bundle.py --python "$(uv python find --managed-python 3.12.13)" --screens web/out --out dist

The Python is python-build-standalone, as uv installs it: the zip carries its own, so nothing is installed on the
machine that runs it, and nothing in it reaches the network.
"""

from __future__ import annotations

import argparse
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
NAME = "ArthTrace"
VERSION = re.compile(r"v[0-9]+(\.[0-9]+){1,2}(-[0-9A-Za-z.]+)?")  # v0.1, v1.2.3, or v0.1-rc.1 before it


def python_folder(given: Path) -> Path:
    """The standalone Python's own folder, from it or from its interpreter (python.exe, or bin/python3 elsewhere)."""
    folder = given.parent if given.is_file() else given
    return folder.parent if folder.name == "bin" else folder


def interpreter(folder: Path) -> Path:
    for candidate in (folder / "python.exe", folder / "bin" / "python3"):
        if candidate.is_file():
            return candidate
    raise SystemExit(f"no Python in {folder}: give the folder uv python install put it in, or its interpreter")


def run(*command: object, capture: bool = False) -> str:
    print("+", " ".join(str(part) for part in command), flush=True)
    done = subprocess.run([str(part) for part in command], check=True, capture_output=capture, text=True)
    return done.stdout if capture else ""


def prune(root: Path) -> None:
    """What the zip never runs: Tk and Tcl, IDLE, Python's own test suite, pip, and the headers for building C."""
    stdlib = root / "Lib" if (root / "Lib").is_dir() else next((root / "lib").glob("python3.*"))
    doomed = [root / "include", root / "libs", root / "share", root / "tcl"]
    doomed += [stdlib / name for name in ("idlelib", "tkinter", "turtledemo", "test", "ensurepip", "lib2to3")]
    doomed += [*(stdlib / "site-packages").glob("pip"), *(stdlib / "site-packages").glob("pip-*.dist-info")]
    dlls = root / "DLLs"
    doomed += [*dlls.glob("tcl*.dll"), *dlls.glob("tk*.dll"), *dlls.glob("_tkinter*")]
    libs = root / "lib"  # the Python of Linux and macOS
    doomed += [*(stdlib / "lib-dynload").glob("_tkinter*"), *libs.glob("libt[ck]*"), *libs.glob("t[ck]*")]
    doomed += [*libs.glob("itcl*")]
    for path in doomed:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        elif path.is_file() or path.is_symlink():
            path.unlink()


def windows_text(source: Path, target: Path) -> None:
    """A start file or a note for Windows, with the line endings Windows tools expect."""
    lines = source.read_text(encoding="utf-8").splitlines()
    target.write_bytes(("\r\n".join(lines) + "\r\n").encode("utf-8"))


def build(python: Path, screens: Path, out: Path, version: str = "") -> Path:
    if version and not VERSION.fullmatch(version):
        raise SystemExit(f"{version} is not a version: write v0.1, v1.2.3 or v0.1-rc.1")
    if not (screens / "index.html").is_file():
        raise SystemExit(f"the screens are not built in {screens}: build them with ARTH_EXPORT=1 npm run build in web/")
    source = python_folder(python)
    bundle = out / NAME
    if bundle.exists():
        shutil.rmtree(bundle)
    out.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, bundle / "python", symlinks=True)
    for marker in (bundle / "python").rglob("EXTERNALLY-MANAGED"):
        marker.unlink()  # uv marks the Pythons it manages; this copy is the zip's own
    target = interpreter(bundle / "python")
    pins = out / "requirements.txt"
    run("uv", "export", "--project", REPO / "service", "--frozen", "--no-hashes", "--no-dev", "--no-emit-local",
        "--quiet", "--output-file", pins)  # fmt: skip
    run("uv", "pip", "install", "--python", target, "--requirement", pins)
    run("uv", "pip", "install", "--python", target, "--no-deps", REPO / "engine", REPO / "service")
    pins.unlink()
    prune(bundle / "python")
    shutil.copytree(screens, bundle / "screens")
    windows = target.name == "python.exe"
    if windows:
        for item in sorted((REPO / "packaging" / "windows").iterdir()):
            windows_text(item, bundle / item.name)
    python_version = run(target, "-c", "import sys; print(sys.version.split()[0])", capture=True).strip()
    frozen = run("uv", "pip", "freeze", "--python", target, capture=True)
    try:
        commit = run("git", "-C", REPO, "rev-parse", "HEAD", capture=True).strip()
    except (OSError, subprocess.CalledProcessError):
        commit = "unknown"
    named = f"ArthTrace {version}, built" if version else "ArthTrace built"
    built = f"{named} from commit {commit}\nPython {python_version}\n\n{frozen}"
    (bundle / "BUILD.txt").write_text(built.replace("\n", "\r\n") if windows else built, encoding="utf-8")
    system = "windows" if windows else platform.system().lower()
    stem = f"{NAME}-{version}-{system}" if version else f"{NAME}-{system}"
    archive = shutil.make_archive(str(out / stem), "zip", root_dir=out, base_dir=NAME)
    print(f"built {archive}", flush=True)
    return Path(archive)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Builds the folder and zip a CA firm unzips and starts.")
    parser.add_argument("--python", type=Path, required=True, help="the standalone Python's folder or interpreter")
    parser.add_argument("--screens", type=Path, default=REPO / "web" / "out", help="the screens built as plain files")
    parser.add_argument("--out", type=Path, default=REPO / "dist", help="where the folder and the zip go")
    parser.add_argument("--version", default="", help="the version it is, such as v0.1, named in BUILD.txt and the zip")
    args = parser.parse_args(argv)
    build(args.python.resolve(), args.screens.resolve(), args.out.resolve(), args.version)
    return 0


if __name__ == "__main__":
    sys.exit(main())
