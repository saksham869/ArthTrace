"""Backups of a data folder, and restoring one onto another computer.

A backup is one zip of every case, run, firm file (sign-offs and maps) and the settings, each under its path in the
data folder, with backup.json listing every file's SHA-256 and size. Its entries carry a fixed date, so the same
files and backup.json give the same zip.

Restoring adds what the backup holds and this data folder lacks, and never changes a file already here. It is
checked whole before anything is written: every file against backup.json, and every path against the places a data
folder has. A file that is here with the same bytes is passed over. One that is here with other bytes is kept as it
is when it belongs to a run (a run's id is its inputs, so the run is the same one), to the sample cases (made up,
under the firm reference SAMPLE) or to the settings (this copy's firm reference stays). Anywhere else, in a case or
a firm's sign-offs or maps, it is a clash: nothing is restored, and each clash is named.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

FORMAT = "arthtrace.backup/v1"
MANIFEST = "backup.json"
SAMPLE_FIRM = "SAMPLE"
_ID = re.compile(r"[0-9a-f]{16}")
_DATE = (1980, 1, 1, 0, 0, 0)  # every entry's date in the zip, so the same files give the same bytes
_CHUNK = 1 << 20
_ORDER = {"runs": 0, "firms": 1, "cases": 2, "settings.json": 3}  # a case is written after the runs it lists


class BadBackup(ValueError):
    """The file is not a backup this version reads, or it does not match its own backup.json."""


def _firm_folder(firm_ref: str) -> str:
    return hashlib.sha256(firm_ref.encode("utf-8")).hexdigest()[:16]  # as the store names a firm's folder


def _allowed(path: str) -> bool:
    """A path a data folder has: settings.json, or a file in a case's, a run's or a firm's folder."""
    if path == "settings.json":
        return True
    parts = path.split("/")
    if len(parts) < 3 or parts[0] not in ("cases", "runs", "firms") or not _ID.fullmatch(parts[1]):
        return False
    return all(part and not part.startswith(".") and "\\" not in part and ":" not in part for part in parts)


def _ids(paths: list[str], top: str) -> set[str]:
    return {path.split("/")[1] for path in paths if path.startswith(f"{top}/")}


def files_of(root: Path) -> list[str]:
    """Every file a backup holds, by its path in the data folder, in order: hidden files are left out."""
    found = ["settings.json"] if (root / "settings.json").is_file() else []
    for top in ("cases", "runs", "firms"):
        if (root / top).is_dir():
            found += [path.relative_to(root).as_posix() for path in (root / top).rglob("*")
                      if path.is_file() and _allowed(path.relative_to(root).as_posix())]  # fmt: skip
    return sorted(found)


def _copy(source, sink=None, limit: int | None = None) -> tuple[str, int]:
    """SHA-256 and size of what source holds, written to sink if given; reading stops past limit bytes."""
    digest, size = hashlib.sha256(), 0
    while chunk := source.read(_CHUNK):
        digest.update(chunk)
        size += len(chunk)
        if limit is not None and size > limit:
            break
        if sink is not None:
            sink.write(chunk)
    return digest.hexdigest(), size


def write_backup(root: Path, target: Path, made_at: str, engine: str) -> dict:
    """Write the data folder's backup to target, and return its backup.json."""
    listed = []
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
        for relative in files_of(root):
            info = zipfile.ZipInfo(relative, date_time=_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            with (root / relative).open("rb") as source, archive.open(info, "w", force_zip64=True) as sink:
                sha, size = _copy(source, sink)
            listed.append({"path": relative, "sha256": sha, "size": size})
        paths = [item["path"] for item in listed]
        counts = {top: len(_ids(paths, top)) for top in ("cases", "runs", "firms")}
        manifest = {"format": FORMAT, "made_at": made_at, "engine": engine, "counts": counts, "files": listed}
        info = zipfile.ZipInfo(MANIFEST, date_time=_DATE)
        info.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(info, json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    return manifest


@dataclass
class Plan:
    """What restoring a backup here would do, file by file, and what stops it."""

    manifest: dict
    add: list[str] = field(default_factory=list)  # files the backup holds and this folder lacks
    same: list[str] = field(default_factory=list)  # files here already, the same bytes
    kept: list[str] = field(default_factory=list)  # files here with other bytes, kept: runs, sample cases, settings
    clashes: list[dict] = field(default_factory=list)  # each case or firm here and in the backup, with other bytes

    def view(self) -> dict:
        here = self.same + self.kept
        return {
            "format": self.manifest["format"],
            "made_at": self.manifest.get("made_at"),
            "engine": self.manifest.get("engine"),
            "holds": self.manifest.get("counts", {}),
            "files": len(self.manifest["files"]),
            "add": {
                "files": len(self.add),
                "cases": len(_ids(self.add, "cases") - _ids(here, "cases")),
                "runs": len(_ids(self.add, "runs") - _ids(here, "runs")),
                "firms": len(_ids(self.add, "firms") - _ids(here, "firms")),
                "settings": "settings.json" in self.add,
            },
            "same": len(self.same),
            "kept": {
                "files": len(self.kept),
                "settings": "settings.json" in self.kept,
                "sample_cases": len(_ids(self.kept, "cases")),
                "runs": len(_ids(self.kept, "runs")),
            },
            "clashes": self.clashes,
            "can_restore": not self.clashes,
        }


def _manifest(archive: zipfile.ZipFile) -> dict:
    try:
        manifest = json.loads(archive.read(MANIFEST))
    except KeyError as exc:
        raise BadBackup(f"it has no {MANIFEST}, so it is not an ArthTrace backup") from exc
    except ValueError as exc:
        raise BadBackup(f"its {MANIFEST} cannot be read") from exc
    if not isinstance(manifest, dict):
        raise BadBackup(f"its {MANIFEST} is not an ArthTrace backup's")
    if manifest.get("format") != FORMAT:
        raise BadBackup(f"it says it is {manifest.get('format')!r}, and this version of ArthTrace reads {FORMAT!r}")
    files = manifest.get("files")
    shaped = isinstance(files, list) and all(
        isinstance(item, dict) and isinstance(item.get("path"), str) and isinstance(item.get("sha256"), str)
        and isinstance(item.get("size"), int) for item in files
    )  # fmt: skip
    if not shaped:
        raise BadBackup(f"its {MANIFEST} does not list its files as a backup does")
    return manifest


def check(root: Path, backup: Path) -> Plan:
    """Read the backup whole, check every file against backup.json, and work out what restoring it would do."""
    try:
        archive = zipfile.ZipFile(backup)
    except (zipfile.BadZipFile, OSError) as exc:
        raise BadBackup("it is not a zip file") from exc
    with archive:
        manifest = _manifest(archive)
        listed = {item["path"]: item for item in manifest["files"]}
        if len(listed) != len(manifest["files"]):
            raise BadBackup(f"its {MANIFEST} lists a file twice")
        for path in listed:
            if not _allowed(path):
                raise BadBackup(f"it holds {path!r}, which is no place in a data folder")
        entries = {info.filename: info for info in archive.infolist()
                   if not info.is_dir() and info.filename != MANIFEST}  # fmt: skip
        if set(entries) != set(listed):
            extra, missing = sorted(set(entries) - set(listed)), sorted(set(listed) - set(entries))
            said = [f"not listed: {', '.join(extra[:3])}" if extra else "",
                    f"missing: {', '.join(missing[:3])}" if missing else ""]  # fmt: skip
            raise BadBackup(f"it does not match its {MANIFEST} ({'; '.join(part for part in said if part)})")
        plan = Plan(manifest)
        for path, item in sorted(listed.items()):
            if entries[path].file_size != item["size"]:
                raise BadBackup(f"{path} is not the size its {MANIFEST} gives, so the backup is damaged")
            with archive.open(path) as source:
                sha, size = _copy(source, limit=item["size"])
            if sha != item["sha256"] or size != item["size"]:
                raise BadBackup(f"{path} is not the file its {MANIFEST} names (its SHA-256 differs), so the backup "
                                "is damaged")  # fmt: skip
            here = root / Path(*path.split("/"))
            if not here.is_file():
                plan.add.append(path)
                continue
            with here.open("rb") as source:
                ours, _ = _copy(source)
            if ours == sha:
                plan.same.append(path)
            elif path == "settings.json" or path.startswith("runs/") or _sample(root, path):
                plan.kept.append(path)
            else:
                plan.clashes.append(_clash(root, archive, path))
        plan.clashes = _merge(plan.clashes)
        return plan


def _sample(root: Path, path: str) -> bool:
    """Whether a path belongs to a sample case here, or to the sample cases' firm: made up, so kept as here."""
    top, folder = path.split("/")[:2]
    if top == "firms":
        return folder == _firm_folder(SAMPLE_FIRM)
    try:
        case = json.loads((root / "cases" / folder / "case.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return top == "cases" and isinstance(case, dict) and case.get("firm_ref") == SAMPLE_FIRM


def _clash(root: Path, archive: zipfile.ZipFile, path: str) -> dict:
    """A case or a firm that is here and in the backup with other contents, named as a CA knows it."""
    top, folder = path.split("/")[:2]
    named: dict = {}
    record = f"{top}/{folder}/case.json" if top == "cases" else path
    try:
        value = json.loads((root / Path(*record.split("/"))).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        value = json.loads(archive.read(record)) if record in archive.namelist() else {}
    if isinstance(value, dict):
        keys = ("case_ref", "firm_ref", "tax_year") if top == "cases" else ("firm_ref",)
        named = {key: value.get(key) for key in keys}
    return {"kind": "case" if top == "cases" else "firm", "id": folder, **named, "files": [path]}


def _merge(clashes: list[dict]) -> list[dict]:
    """One clash per case or firm, with every file of it that differs."""
    merged: dict[tuple[str, str], dict] = {}
    for clash in clashes:
        key = (clash["kind"], clash["id"])
        if key in merged:
            merged[key]["files"].extend(clash["files"])
        else:
            merged[key] = clash
    return list(merged.values())


def restore(root: Path, backup: Path) -> Plan:
    """Restore the backup here when it has no clashes; with any, write nothing. The plan says which happened."""
    plan = check(root, backup)
    if plan.clashes:
        return plan
    with zipfile.ZipFile(backup) as archive:
        for path in sorted(plan.add, key=lambda item: (_ORDER.get(item.split("/")[0], 4), item)):
            target = root / Path(*path.split("/"))
            target.parent.mkdir(parents=True, exist_ok=True)
            part = target.with_name(f".{target.name}.restoring")
            with archive.open(path) as source, part.open("wb") as sink:
                _copy(source, sink)
            os.replace(part, target)  # a file is whole or absent, never half written
    for case_id in _ids(plan.add, "cases"):
        (root / "cases" / case_id / "documents").mkdir(parents=True, exist_ok=True)  # as a new case has
    return plan
