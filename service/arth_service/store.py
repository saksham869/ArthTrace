"""Where the service keeps cases and runs: plain folders under one data directory.

The data directory must sit outside the repository, because client files never enter it. It
defaults to ~/arth-private/service; set ARTH_DATA to move it. A run's folder is named after its
manifest hash and never changes once written (Engine Spec: "a run never changes once finished").

A case belongs to one workflow (ITR-3 F&O unless it says otherwise), and keeps when it was made and when it last
changed. Its documents and its reference files, such as a rate file, sit side by side in its documents folder, so
no two may share a name.

A scanned PDF's OCR reading (kernel/scans.py) sits in the case's readings folder, named by the scan's
SHA-256, with the scan beside it: a CA checks the reading against the scan's pages and corrects it, even
before the scan is one of the case's files, as when a misread header keeps a map from reading it.
Removing a file from the case removes its reading too.

A firm's sign-offs on rule versions sit in firms/, one file per firm, named by a hash of the firm's
reference. A withdrawn sign-off stays in the file with the time it was withdrawn, so the record of who
confirmed what, and when, is never lost. The firm's maps of statement layouts sit beside them, every
version kept: a map is never changed, only followed by a new version or withdrawn.

What this copy of ArthTrace keeps for the firm that uses it, such as the firm's own reference, given once at
first start, sits in settings.json at the top of the data directory.

Deleting a case takes its folder and every run made of it. Each folder is first renamed to a hidden name beside
it (.deleting-...), so a file another program holds open, such as a working paper open in Excel on Windows, stops
the delete before anything goes; then the hidden folders are removed. Nothing lists, counts or backs up a hidden
folder, and one left by a stop part way, as by a power cut, is removed at the next start.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DATA_ENV = "ARTH_DATA"
DEFAULT_WORKFLOW = "itr3_fno"
REPO = Path(__file__).resolve().parents[2]
# A file keeps the name it was uploaded with, so a download such as "Groww Ledger (01 Apr, 2025 - 31 Mar,
# 2026).pdf" works as it is, in any script. A name must start with a letter or digit and may not hold a
# character some systems do not allow in file names, so it can never point outside the case's folder.
_SAFE_NAME = re.compile(r'[^\W_][^/\\:*?"<>|\x00-\x1f\x7f]{0,150}')
_NAME_RULE = 'must start with a letter or digit and may not contain / \\ : * ? " < > or |'


class NotFound(LookupError):
    pass


class Conflict(ValueError):
    pass


class Busy(RuntimeError):
    """A file the change needs is held open by another program, so nothing was changed."""


TRASH = ".deleting-"  # a folder on its way out, which nothing lists, counts or backs up


def _rename(source: Path, target: Path, tries: int = 5, wait: float = 0.2) -> None:
    """os.replace, tried again for a moment when refused: on Windows an antivirus scan or the search indexer can
    hold a file briefly, where a program the CA has open holds it until it closes."""
    for attempt in range(tries):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == tries - 1:
                raise
            time.sleep(wait)


def _remove_tree(path: Path, tries: int = 5, wait: float = 0.2) -> bool:
    """Removes a folder and all it holds, clearing a read-only mark where Windows keeps one and trying again for a
    moment, as _rename does; False when something stays, as a file another program still holds open, which the
    next start removes."""
    def clear_and_retry(function, target, _exception) -> None:
        try:
            os.chmod(target, stat.S_IWRITE)
            function(target)
        except OSError:
            pass

    for attempt in range(tries):
        shutil.rmtree(path, onexc=clear_and_retry)
        if not path.exists():
            return True
        if attempt < tries - 1:
            time.sleep(wait)
    return False


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _file_time(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")


def data_dir() -> Path:
    path = Path(os.environ.get(DATA_ENV) or Path.home() / "arth-private" / "service").expanduser().resolve()
    if path == REPO or REPO in path.parents:
        raise RuntimeError(f"{DATA_ENV} points inside the repository ({path}); client files never live there")
    return path


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, value: Any) -> None:
    text = json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")  # LF on every machine, as the engine writes


class Store:
    def __init__(self, root: Path):
        self.root = root
        self.cases = root / "cases"
        self.runs = root / "runs"
        self.firms = root / "firms"
        for folder in (self.cases, self.runs, self.firms):
            folder.mkdir(parents=True, exist_ok=True)
        for folder in (self.cases, self.runs):
            for left in folder.glob(f"{TRASH}*"):  # a delete stopped part way, as by a power cut: finish it
                _remove_tree(left)

    # Settings: what this copy keeps for the firm that uses it, such as the firm's own reference

    def settings(self) -> dict:
        path = self.root / "settings.json"
        return _read(path) if path.is_file() else {}

    def save_settings(self, settings: dict) -> None:
        _write(self.root / "settings.json", settings)

    # Cases

    def case_folder(self, case_id: str) -> Path:
        folder = self.cases / case_id
        if not re.fullmatch(r"[0-9a-f]{16}", case_id) or not (folder / "case.json").is_file():
            raise NotFound(f"no case {case_id}")
        return folder

    def create_case(
        self, firm_ref: str, case_ref: str, tax_year: str, origin: str, workflow: str = DEFAULT_WORKFLOW
    ) -> dict:
        # ITR-3 F&O cases keep the ids they always had; any other workflow is part of the id, so one
        # client and year can have a case in each workflow.
        identity = f"{firm_ref}|{case_ref}|{tax_year}" + ("" if workflow == DEFAULT_WORKFLOW else f"|{workflow}")
        case_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
        folder = self.cases / case_id
        if (folder / "case.json").is_file():
            return self.load_case(case_id)
        (folder / "documents").mkdir(parents=True)
        case = {
            "id": case_id,
            "firm_ref": firm_ref,
            "case_ref": case_ref,
            "tax_year": tax_year,
            "origin": origin,
            "workflow": workflow,
            "consent": None,
            "documents": [],
            "references": {},
            "ca_inputs": {},
            "decisions": [],
            "runs": [],  # first made first, each once
            "latest_run": None,  # the run the case's inputs gave last, which can be an earlier one again
            "created_at": _now(),
        }
        case["updated_at"] = case["created_at"]  # each save of the case keeps when it last changed
        _write(folder / "case.json", case)
        return case

    def load_case(self, case_id: str) -> dict:
        path = self.case_folder(case_id) / "case.json"
        case = _read(path)
        case.setdefault("workflow", DEFAULT_WORKFLOW)  # cases made before workflows were chosen
        case.setdefault("references", {})
        case.setdefault("ca_inputs", {})  # cases made before the CA could give inputs
        case.setdefault("latest_run", case["runs"][-1] if case["runs"] else None)  # cases made before it was kept
        case.setdefault("created_at", None)  # a case made before its times were kept has no time it was made,
        case.setdefault("updated_at", _file_time(path))  # and last changed when its file did
        return case

    def save_case(self, case: dict) -> None:
        case["updated_at"] = _now()
        _write(self.case_folder(case["id"]) / "case.json", case)

    def delete_case(self, case_id: str) -> dict:
        """Deletes a case and every run made of it, or nothing: its runs' folders and then its own are renamed to
        hidden names, and when another program holds one of their files open, those renamed so far are put back
        and Busy says so. Then the hidden folders are removed. A run another case made is left alone."""
        case = self.load_case(case_id)
        folders = []
        for run_id in dict.fromkeys(case["runs"]):
            kept = self.runs / run_id / "service_run.json"
            if re.fullmatch(r"[0-9a-f]{16}", run_id) and kept.is_file() and _read(kept).get("case_id") == case_id:
                folders.append(self.runs / run_id)
        runs = len(folders)
        folders.append(self.case_folder(case_id))  # last: a run's working paper open in Excel stops it first
        moved: list[tuple[Path, Path]] = []
        try:
            for folder in folders:
                hidden = folder.with_name(f"{TRASH}{folder.name}-{secrets.token_hex(4)}")
                _rename(folder, hidden)
                moved.append((folder, hidden))
        except OSError as exc:
            for folder, hidden in reversed(moved):
                _rename(hidden, folder)
            raise Busy(f"case {case['case_ref']} was not deleted: one of its files is open in another program, such "
                       "as a working paper in Excel. Close it, then delete the case again") from exc  # fmt: skip
        for _, hidden in moved:
            _remove_tree(hidden)
        return {"deleted": case_id, "firm_ref": case["firm_ref"], "case_ref": case["case_ref"],
                "tax_year": case["tax_year"], "documents": len(case["documents"]), "runs": runs}  # fmt: skip

    def all_cases(self) -> list[dict]:
        """Every case in the data folder, as load_case gives it, in no set order."""
        return [self.load_case(folder.name) for folder in self.cases.iterdir()
                if re.fullmatch(r"[0-9a-f]{16}", folder.name) and (folder / "case.json").is_file()]  # fmt: skip

    def add_documents(
        self, case_id: str, items: list[tuple[str, bytes]], unlocked: dict[str, dict] | None = None
    ) -> list[dict]:
        """Add files all or nothing: every name and hash is checked before any file is written. A PDF
        unlocked at upload is kept as its unlocked copy, with the hash and size of the locked file it
        came from under unlocked_from; the password is not given to the store at all."""
        case = self.load_case(case_id)
        known = list(case["documents"])
        taken = {reference["name"] for reference in case["references"].values()}
        entries = []
        for raw_name, blob in items:
            name = Path(raw_name).name
            if not _SAFE_NAME.fullmatch(name) or name == "case.json":
                raise Conflict(f"{name!r} cannot be kept under that name: a file name {_NAME_RULE}; rename the file")
            if name in taken:
                raise Conflict(f"{name} is already this case's reference file; rename one of them")
            sha = hashlib.sha256(blob).hexdigest()
            for document in known:
                if document["sha256"] == sha:
                    raise Conflict(f"{name} is the same file as {document['name']}; upload it once")
                if document["name"] == name:
                    raise Conflict(f"a different file named {name} is already in this case")
            entry = {"name": name, "sha256": sha, "size": len(blob)}
            if unlocked and name in unlocked:
                entry["unlocked_from"] = unlocked[name]
            known.append(entry)
            entries.append((entry, blob))
        folder = self.case_folder(case_id) / "documents"
        for entry, blob in entries:
            (folder / entry["name"]).write_bytes(blob)
        case["documents"] = known
        self.save_case(case)
        return [entry for entry, _ in entries]

    def remove_document(self, case_id: str, name: str) -> None:
        case = self.load_case(case_id)
        if name not in {document["name"] for document in case["documents"]}:
            raise NotFound(f"no file named {name} in case {case_id}")
        (self.case_folder(case_id) / "documents" / name).unlink(missing_ok=True)
        for document in case["documents"]:
            if document["name"] == name:
                self.remove_reading(case_id, document["sha256"])  # a scan's reading goes with it
        case["documents"] = [document for document in case["documents"] if document["name"] != name]
        self.save_case(case)

    # Readings: a scanned PDF's OCR reading, by the scan's SHA-256, with the scan beside it for its pages

    def _reading_path(self, case_id: str, sha: str, suffix: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise NotFound(f"case {case_id} keeps no reading of a file with that hash")
        folder = self.case_folder(case_id) / "readings"
        folder.mkdir(exist_ok=True)
        return folder / f"{sha}{suffix}"

    def reading(self, case_id: str, sha: str) -> dict | None:
        """The reading of the scan with this SHA-256, as kept: the arthtrace.scan_reading/v1 JSON."""
        path = self._reading_path(case_id, sha, ".json")
        return _read(path) if path.is_file() else None

    def readings(self, case_id: str) -> dict[str, dict]:
        """Every reading the case keeps, by its scan's SHA-256."""
        folder = self.case_folder(case_id) / "readings"
        found = sorted(folder.glob("*.json")) if folder.is_dir() else []
        return {path.stem: _read(path) for path in found if re.fullmatch(r"[0-9a-f]{64}", path.stem)}

    def save_reading(self, case_id: str, sha: str, text: str) -> None:
        """The reading's file, written as given: one word to a line (kernel/scans.dumps)."""
        self._reading_path(case_id, sha, ".json").write_text(text, encoding="utf-8", newline="\n")

    def save_scan(self, case_id: str, sha: str, blob: bytes) -> None:
        self._reading_path(case_id, sha, ".pdf").write_bytes(blob)

    def scan(self, case_id: str, sha: str) -> bytes | None:
        """The scan a reading was made from, for its pages; None when the reading came without it."""
        path = self._reading_path(case_id, sha, ".pdf")
        return path.read_bytes() if path.is_file() else None

    def remove_reading(self, case_id: str, sha: str) -> None:
        for suffix in (".json", ".pdf"):
            self._reading_path(case_id, sha, suffix).unlink(missing_ok=True)

    def set_reference(self, case_id: str, kind: str, raw_name: str, blob: bytes) -> dict:
        """The case's file for one kind of reference data, replacing any earlier one."""
        case = self.load_case(case_id)
        name = Path(raw_name).name
        if not _SAFE_NAME.fullmatch(name) or name == "case.json":
            raise Conflict(f"{name!r} cannot be kept under that name: a file name {_NAME_RULE}; rename the file")
        if name in {document["name"] for document in case["documents"]}:
            raise Conflict(f"{name} is already one of this case's documents; rename one of them")
        if any(reference["name"] == name for other, reference in case["references"].items() if other != kind):
            raise Conflict(f"{name} is already this case's file for other reference data")
        folder = self.case_folder(case_id) / "documents"
        earlier = case["references"].get(kind)
        if earlier and earlier["name"] != name:
            (folder / earlier["name"]).unlink(missing_ok=True)
        (folder / name).write_bytes(blob)
        entry = {"name": name, "sha256": hashlib.sha256(blob).hexdigest(), "size": len(blob)}
        case["references"][kind] = entry
        self.save_case(case)
        return entry

    def remove_reference(self, case_id: str, kind: str) -> None:
        case = self.load_case(case_id)
        if kind not in case["references"]:
            raise NotFound(f"case {case_id} has no {kind} reference file")
        (self.case_folder(case_id) / "documents" / case["references"].pop(kind)["name"]).unlink(missing_ok=True)
        self.save_case(case)

    # Runs

    def run_folder(self, run_id: str) -> Path:
        folder = self.runs / run_id
        if not re.fullmatch(r"[0-9a-f]{16}", run_id) or not (folder / "service_run.json").is_file():
            raise NotFound(f"no run {run_id}")
        return folder

    def load_run(self, run_id: str) -> dict:
        return _read(self.run_folder(run_id) / "service_run.json")

    def read_output(self, run_id: str, name: str) -> Any:
        path = self.run_folder(run_id) / name
        if name.endswith(".jsonl"):
            return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        return _read(path)

    def all_runs(self) -> list[str]:
        return sorted(path.name for path in self.runs.iterdir() if (path / "service_run.json").is_file())

    def save_run(self, run_id: str, meta: dict) -> None:
        _write(self.runs / run_id / "service_run.json", meta)

    # Firms: a firm's CA signs off a rule version once, and each later run of the firm's cases records it

    def _firm_file(self, firm_ref: str) -> Path:
        return self.firms / hashlib.sha256(firm_ref.encode("utf-8")).hexdigest()[:16] / "rule_confirmations.json"

    def rule_confirmations(self, firm_ref: str) -> list[dict]:
        """Every sign-off the firm has recorded, oldest first, withdrawn ones included."""
        path = self._firm_file(firm_ref)
        return _read(path)["confirmations"] if path.is_file() else []

    def active_confirmations(self, firm_ref: str) -> list[dict]:
        return [item for item in self.rule_confirmations(firm_ref) if not item.get("withdrawn_at")]

    def add_rule_confirmation(self, firm_ref: str, entry: dict) -> dict:
        """One sign-off at a time for a rule version: a second is refused until the first is withdrawn."""
        key = _rule_key(entry)
        for item in self.active_confirmations(firm_ref):
            if _rule_key(item) == key:
                raise Conflict(
                    f"{entry['rule_id']} {entry['version']} is already confirmed by {item['confirmed_by']} on "
                    f"{item['confirmed_on']}; withdraw that sign-off first to record another; nothing was recorded"
                )
        path = self._firm_file(firm_ref)
        path.parent.mkdir(parents=True, exist_ok=True)
        _write(path, {"firm_ref": firm_ref, "confirmations": [*self.rule_confirmations(firm_ref), entry]})
        return entry

    def withdraw_rule_confirmation(self, firm_ref: str, key: tuple[str, str, str], at: str) -> dict:
        """Marks the firm's sign-off on that rule version withdrawn; the entry itself stays."""
        listed = self.rule_confirmations(firm_ref)
        for item in listed:
            if not item.get("withdrawn_at") and _rule_key(item) == key:
                item["withdrawn_at"] = at
                _write(self._firm_file(firm_ref), {"firm_ref": firm_ref, "confirmations": listed})
                return item
        raise NotFound(f"firm {firm_ref} has no sign-off on {key[0]} {key[1]} with that parameter hash")


    # Maps: a firm's CA writes a map once for a layout no adapter reads, and each later run of the firm's cases uses it

    def _maps_file(self, firm_ref: str) -> Path:
        return self._firm_file(firm_ref).with_name("maps.json")

    def maps(self, firm_ref: str) -> list[dict]:
        """Every map version the firm has recorded, oldest first, withdrawn ones included."""
        path = self._maps_file(firm_ref)
        return _read(path)["maps"] if path.is_file() else []

    def active_maps(self, firm_ref: str) -> list[dict]:
        """Each map's newest version, unless it was withdrawn: a withdrawn map reads nothing until a new version."""
        newest: dict[str, dict] = {}
        for item in self.maps(firm_ref):
            newest[item["id"]] = item
        return [item for item in newest.values() if not item.get("withdrawn_at")]

    def add_map(self, firm_ref: str, entry: dict) -> dict:
        """A map's next version: 1 for a new map, else one more than its newest, so no version is ever replaced."""
        listed = self.maps(firm_ref)
        expected = max((item["version"] for item in listed if item["id"] == entry["id"]), default=0) + 1
        if entry["version"] != expected:
            raise Conflict(
                f"map {entry['id']} is at version {expected - 1}, so the next is version {expected}, not "
                f"{entry['version']}; nothing was recorded"
            )
        path = self._maps_file(firm_ref)
        path.parent.mkdir(parents=True, exist_ok=True)
        _write(path, {"firm_ref": firm_ref, "maps": [*listed, entry]})
        return entry

    def withdraw_map(self, firm_ref: str, map_id: str, at: str) -> dict:
        """Marks the map's newest version withdrawn; every version stays in the file."""
        listed = self.maps(firm_ref)
        versions = [item for item in listed if item["id"] == map_id]
        if not versions or versions[-1].get("withdrawn_at"):
            raise NotFound(f"firm {firm_ref} has no map {map_id} in use")
        versions[-1]["withdrawn_at"] = at
        _write(self._maps_file(firm_ref), {"firm_ref": firm_ref, "maps": listed})
        return versions[-1]


def _rule_key(item: dict) -> tuple[str, str, str]:
    """A rule version as a sign-off names it. A version alone is not enough: one version of a rule can hold
    different parameters for different years, such as FX-SBI-TT under rule 115 and under rule 206."""
    return item["rule_id"], item["version"], item["params_sha256"]
