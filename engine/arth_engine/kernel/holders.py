"""HOLDER-MATCH: every file that names its holder names the same one.

A file can say whom it belongs to: a tax id (a PAN in India), the holder's name, or an account an issuer
gave the holder (a broker's client code, a platform's account number). An adapter reads these marks
(Adapter.holder, in workflow.py) and this check compares them across the case's files. The check never
keeps a mark's value: a run keeps where each one is printed and how the files compare, so the check adds
no name, tax id or account number to the manifest or to any file a run writes. A finding names the file,
page and line, and the CA reads the value there. A record still keeps its own columns as its file prints
them: a real Groww statement's settlement numbers begin with the client's code, and keep it.

How two files compare, by the marks both give (version 0.1.0):

- Tax ids from one issuer: equal, the same holder; different, different holders, whatever else agrees.
  A masked id, which an adapter gives with "*" for each hidden character, is compared on the characters
  it shows: one that differs is a different id, and ids that agree where both show link nothing.
- An account from one issuer, printed in full and equal on both, links them. Accounts that differ are
  no conflict: one holder can have several.
- Names, normalised first: case, punctuation, spacing, word order and honorifics (Mr, Mrs, Ms, Miss, Dr,
  Shri, Smt, Kumari and the like) do not count. Equal names link two files that no tax id tells apart.
  Names that could be one person's (an initial for a word, or a word on one only) link nothing, and the
  CA confirms. Names with no such reading tell two holders apart, unless a tax id or an account links
  their files.

Files linked to each other are one holder. The check raises:

- E17 (high): the files name different holders. Each pair of holders that a tax id or a name tells
  apart is one finding, pointing at the marks that differ. The engine cannot tell which holder is the
  client: the CA removes the other person's files, or records a decision if they belong in one case.
- E18 (medium): files that may be one holder's say so in a way the CA must confirm: names that could be
  one person's with nothing to link or separate them, or one tax id or account with names that cannot
  be one person's (a change of name, or a file that is not this holder's).

A file that names no holder, such as a tradebook, is listed as not checked.
"""
from __future__ import annotations

import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from itertools import combinations
from typing import Any

from ..errors import InvariantBroken
from ..model import Document, Finding, SourceLocation
from .canonical import sha256_hex
from .ids import finding_id

ID = "HOLDER-MATCH"
VERSION = "0.1.0"
DIFFERENT = "E17"  # the files name different holders
DIFFERS = "E18"  # the files may name one holder, which the CA confirms

TAX_ID, NAME, ACCOUNT = "tax_id", "name", "account"
KINDS = (TAX_ID, NAME, ACCOUNT)
WORDS = {TAX_ID: "tax id", NAME: "name", ACCOUNT: "account"}
HIDDEN = "*"  # how an adapter writes a character its file hides
HONORIFICS = frozenset(
    {"mr", "mrs", "ms", "miss", "mx", "dr", "prof", "shri", "sri", "smt", "shrimati", "kumari", "km", "master", "late"}
)
TAX_ID_NAMES = {"IN": "PAN"}  # what each issuer's tax id is called, for people

SAME, APART, SIMILAR, CONSISTENT = "same", "different", "similar", "consistent"


@dataclass(frozen=True)
class HolderMark:
    """One thing a file prints about its holder, and where. The value is held only while the check runs:
    it is never printed (repr), compared as part of the mark, or written anywhere."""

    kind: str  # TAX_ID, NAME or ACCOUNT
    issuer: str  # "IN" for a PAN; for an account, who issued it, such as "groww.ucc"; "" for a name
    label: str  # what the file calls it, such as "PAN" or "Client Name", for people
    source: SourceLocation
    value: str = field(repr=False, compare=False)
    masked: bool = False  # the file hides some characters, which the adapter gives as HIDDEN

    @property
    def id(self) -> str:
        """From the mark's place and what it is, never from its value."""
        place = self.source
        page = "-" if place.page is None else str(place.page)
        return sha256_hex(f"mark|{self.kind}|{self.issuer}|{self.label}|{place.document_sha256}|{page}|{place.row}".encode())

    def place(self) -> dict[str, Any]:
        """The mark as a finding points at it: a line of the file, with what the file calls the mark."""
        return {
            "record": self.id,
            "document_sha256": self.source.document_sha256,
            "page": self.source.page,
            "row": self.source.row,
            "role": self.label,
        }

    def to_canonical(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "issuer": self.issuer,
            "label": self.label,
            "page": self.source.page,
            "row": self.source.row,
            "masked": self.masked,
        }


def normalised_id(value: str) -> str:
    """A tax id or an account as compared: capitals, letters, digits and hidden characters only."""
    return "".join(char for char in value.upper() if char.isalnum() or char == HIDDEN)


def name_words(value: str) -> tuple[str, ...]:
    """A name as compared: its words in any order, without case, punctuation, symbols or honorifics."""
    text = unicodedata.normalize("NFKC", value).casefold()
    spaced = "".join(char if unicodedata.category(char)[0] in "LMN" else " " for char in text)
    return tuple(sorted(word for word in spaced.split() if word not in HONORIFICS))


def usable(mark: HolderMark) -> bool:
    """A mark with something left to compare once normalised: a name of honorifics only gives nothing."""
    if mark.kind == NAME:
        return bool(name_words(mark.value))
    return bool(normalised_id(mark.value).strip(HIDDEN))


def compare_ids(left: str, right: str) -> str:
    """SAME or APART for ids printed in full; for a masked one, APART when a shown character differs and
    CONSISTENT when nothing shown differs, which links nothing."""
    if HIDDEN not in left and HIDDEN not in right:
        return SAME if left == right else APART
    if len(left) == len(right):
        return APART if any(a != b for a, b in zip(left, right) if HIDDEN not in (a, b)) else CONSISTENT
    tails = [value.lstrip(HIDDEN) for value in (left, right)]  # a statement often shows only the last digits
    if all(HIDDEN not in tail for tail in tails):
        shorter, longer = sorted(tails, key=len)
        return CONSISTENT if longer.endswith(shorter) else APART
    return CONSISTENT


def _within(words: Sequence[str], other: Sequence[str]) -> str | None:
    """How every word of one name finds a word of the other, each word once, or None when one cannot: a
    word finds itself, and a single letter finds a word it begins."""
    remaining = list(other)
    initials = whole = 0
    for word in sorted(words, key=len, reverse=True):  # whole words first, so an initial takes no word they need
        if word in remaining:
            remaining.remove(word)
            whole += len(word) > 1
            continue
        start = next((candidate for candidate in remaining if len(word) == 1 and candidate.startswith(word)), None)
        if start is None:
            return None
        remaining.remove(start)
        initials += 1
    if not whole:  # initials alone do not make two names one person's
        return None
    how = []
    if initials:
        how.append("one gives an initial where the other gives the word in full")
    if remaining:
        how.append("one has a word the other does not")
    return "; ".join(how)


def compare_names(left: Sequence[str], right: Sequence[str]) -> tuple[str, str]:
    """SAME, SIMILAR (with how they differ, in words that copy no name) or APART. Either name may be the
    one with the initials or the missing word, so both are tried."""
    if tuple(left) == tuple(right):
        return SAME, ""
    how = _within(left, right)
    if how is None:
        how = _within(right, left)
    return (APART, "") if how is None else (SIMILAR, how)


@dataclass(frozen=True)
class Comparison:
    kind: str
    issuer: str
    left: HolderMark
    right: HolderMark
    outcome: str
    how: str = ""

    def to_canonical(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "issuer": self.issuer,
            "documents": [self.left.source.document_sha256, self.right.source.document_sha256],
            "marks": [self.left.id, self.right.id],
            "outcome": self.outcome,
            "how": self.how,
        }


def _compare(left: Sequence[HolderMark], right: Sequence[HolderMark]) -> tuple[Comparison, ...]:
    """Every pair of comparable marks on two files: tax ids and accounts within one issuer, names with names."""
    found: list[Comparison] = []
    for a in left:
        for b in right:
            if a.kind != b.kind or (a.kind != NAME and a.issuer != b.issuer):
                continue
            if a.kind == NAME:
                outcome, how = compare_names(name_words(a.value), name_words(b.value))
                found.append(Comparison(NAME, "", a, b, outcome, how))
            else:
                found.append(Comparison(a.kind, a.issuer, a, b, compare_ids(normalised_id(a.value), normalised_id(b.value))))
    return tuple(found)


@dataclass(frozen=True)
class _Pair:
    comparisons: tuple[Comparison, ...]

    def by(self, kind: str, outcome: str) -> list[Comparison]:
        return [item for item in self.comparisons if item.kind == kind and item.outcome == outcome]

    @property
    def separated(self) -> bool:  # tax ids tell the holders apart
        return bool(self.by(TAX_ID, APART))

    @property
    def linked(self) -> bool:  # a tax id or an account printed in full says one holder
        return bool(self.by(TAX_ID, SAME) or self.by(ACCOUNT, SAME))

    @property
    def names(self) -> str:  # the best reading of the names: SAME, SIMILAR, APART, or "" with none to compare
        outcomes = {item.outcome for item in self.comparisons if item.kind == NAME}
        return next((outcome for outcome in (SAME, SIMILAR, APART) if outcome in outcomes), "")


def _place_order(mark: HolderMark) -> tuple[int, int]:
    """By page and line; marks on one line keep the order their adapter read them in, as the file prints them."""
    return (mark.source.page or 0, mark.source.row)


def holder_id(documents: Iterable[str]) -> str:
    return sha256_hex(("holder|" + ",".join(sorted(documents))).encode())


def _finding(code: str, severity: str, what: str, comparisons: Iterable[Comparison], compared: str) -> Finding:
    marks = {mark.id: mark for item in comparisons for mark in (item.left, item.right)}
    chosen = [marks[key] for key in sorted(marks)]
    record_ids = tuple(mark.id for mark in chosen)
    lines = sorted((mark.place() for mark in chosen), key=lambda p: (p["document_sha256"], p["page"] or 0, p["row"]))
    return Finding(
        id=finding_id(ID, VERSION, code, record_ids),
        check_id=ID,
        check_version=VERSION,
        code=code,
        severity=severity,
        record_ids=record_ids,
        detail={"what": what, "compared": compared, "lines": lines},
    )


TOLD_APART = ("ArthTrace cannot tell which is the client's: remove the other person's files from the case, or record a "
              "decision if they belong in it")  # fmt: skip


def check(documents: Sequence[Document], marks: Sequence[HolderMark]) -> tuple[list[Finding], dict[str, Any]]:
    """The findings, and what the manifest keeps: each file's marks by place, the holders the files make
    and every comparison, all without a single value."""
    order = [document.sha256 for document in documents]
    by_document: dict[str, list[HolderMark]] = {sha: [] for sha in order}
    for mark in marks:
        if mark.kind not in KINDS or mark.source.document_sha256 not in by_document:
            raise InvariantBroken(f"a holder mark is a {', '.join(KINDS)} printed in one of the case's files")
        if usable(mark):
            by_document[mark.source.document_sha256].append(mark)
    named = [sha for sha in order if by_document[sha]]
    pairs = {(a, b): _Pair(_compare(by_document[a], by_document[b])) for a, b in combinations(named, 2)}

    def pair(a: str, b: str) -> _Pair:
        return pairs[(a, b) if order.index(a) < order.index(b) else (b, a)]

    group = {sha: sha for sha in named}

    def root(sha: str) -> str:
        while group[sha] != sha:
            sha = group[sha]
        return sha

    def members(sha: str) -> list[str]:
        return [other for other in named if root(other) == root(sha)]

    def joinable(a: str, b: str) -> bool:  # not one holder already, and no tax id tells their files apart
        return root(a) != root(b) and not any(pair(x, y).separated for x in members(a) for y in members(b))

    for (a, b), found in pairs.items():  # tax ids and accounts printed in full first
        if found.linked and joinable(a, b):
            group[root(b)] = root(a)
    for (a, b), found in pairs.items():  # then equal names
        if found.names == SAME and joinable(a, b):
            group[root(b)] = root(a)

    holders: dict[str, list[str]] = {}
    for sha in named:
        holders.setdefault(root(sha), []).append(sha)
    roots = list(holders)  # in the order the case gives the files

    findings: list[Finding] = []
    for left, right in combinations(roots, 2):  # two holders: told apart, or maybe one
        across = [pair(a, b) for a in holders[left] for b in holders[right]]
        by_id = [item for found in across for item in found.by(TAX_ID, APART)]
        names = [item for found in across if not found.linked for item in found.comparisons if item.kind == NAME]
        alike = [item for item in names if item.outcome == SIMILAR]
        apart = [item for item in names if item.outcome == APART]
        if by_id:
            word = " and ".join(sorted({TAX_ID_NAMES.get(item.issuer, "tax id") for item in by_id}))
            what = f"these files name different holders: their {word} differs. {TOLD_APART}"
            findings.append(_finding(DIFFERENT, "high", what, by_id, TAX_ID))
        elif alike:
            how = "; ".join(sorted({item.how for item in alike}))
            what = (f"these files may name one holder: their names differ ({how}), and no tax id or account links or "
                    "separates them. A CA confirms they are one person")  # fmt: skip
            findings.append(_finding(DIFFERS, "medium", what, alike, NAME))
        elif apart:
            what = ("these files name different holders: their names cannot be one person's, and no tax id or "
                    f"account links them. {TOLD_APART}")
            findings.append(_finding(DIFFERENT, "high", what, apart, NAME))

    for top in roots:  # one holder, by a tax id or an account, whose files give names that cannot be one person's
        clashing = [
            item
            for a, b in combinations(holders[top], 2)
            if pair(a, b).linked and pair(a, b).names == APART
            for item in pair(a, b).by(NAME, APART)
        ]
        if clashing:
            what = ("these files give one tax id or account but names that cannot be one person's: a change of name, "
                    "or a file that is not this holder's. A CA confirms")  # fmt: skip
            findings.append(_finding(DIFFERS, "medium", what, clashing, NAME))

    ids = {top: holder_id(holders[top]) for top in roots}
    linked_by = sorted(
        {item.kind for (a, b), found in pairs.items() if root(a) == root(b)
         for item in found.comparisons if item.outcome == SAME}  # fmt: skip
    )
    raised = sorted({finding.code for finding in findings})
    if not named:
        verdict = "none"
    elif len(named) == 1:
        verdict = "single"
    elif DIFFERENT in raised:
        verdict = "different"
    elif len(roots) == 1:
        verdict = "same"
    else:
        verdict = "unsure"
    summary = {
        "check": {"id": ID, "version": VERSION},
        "verdict": verdict,
        "linked_by": linked_by,
        "raised": raised,
        "documents": [
            {
                "document_sha256": sha,
                "holder": ids[root(sha)] if by_document[sha] else None,
                "marks": [mark.to_canonical() for mark in sorted(by_document[sha], key=_place_order)],
            }
            for sha in sorted(order)
        ],
        "holders": sorted(({"id": ids[top], "documents": sorted(holders[top])} for top in roots), key=lambda h: h["id"]),
        "comparisons": sorted(
            (item.to_canonical() for found in pairs.values() for item in found.comparisons),
            key=lambda item: (item["documents"], item["kind"], item["marks"]),
        ),
    }
    return sorted(findings, key=lambda finding: finding.id), summary


def summary_text(summary: dict[str, Any] | None) -> str:
    """One sentence for a working paper's Cover: what the holder check found, in words."""
    if not summary:
        return "This run was made before ArthTrace checked that a case's files are one holder's."
    documents = summary["documents"]
    named = [item for item in documents if item["marks"]]
    unnamed = len(documents) - len(named)
    rest = f" {unnamed} of the {len(documents)} files name no holder and were not checked." if unnamed and named else ""
    verdict = summary["verdict"]
    if verdict == "none":
        return "No file in this case names its holder, so ArthTrace could not check that the files are one person's."
    if verdict == "single":
        return "One file names its holder; no other file names one to check it against." + rest
    if verdict == "different":
        return "The files name different holders: see E17 on the Exceptions tab before using these figures." + rest
    if verdict == "same":
        how = " and ".join(WORDS[kind] for kind in summary["linked_by"])
        text = f"Every file that names its holder names the same one: {len(named)} files, linked by {how}."
        if "E18" in summary["raised"]:
            text += " Their names differ: see E18 on the Exceptions tab."
        return text + rest
    return (f"{len(named)} files name their holder, but ArthTrace could not confirm it is one person: see E18 on the "
            "Exceptions tab, or the files share no detail that can be compared." + rest)  # fmt: skip
