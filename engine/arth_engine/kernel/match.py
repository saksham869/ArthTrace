"""Matching: the reconciliation core.

It pairs records from two sides, such as bank lines and ledger entries, payouts and orders, or tax
credits and the books, and records why each pair was made. The pack says what makes two records
comparable: a key that must be equal (put the currency in it), an amount, an optional date and the
tolerances, and, where both sides print one, a reference such as a UTR or an invoice number. A record may
give a span of dates instead of one, such as the window a payment was approved for: two records' dates fit
when their spans come within the window of days, so with a window of 0 a bank line pairs with a payment
only on a day the payment's approval covers. The kernel matches the same way for every module, in passes:

    0. by reference, if both sides       records that print the same reference pair whatever their
       give references                   amounts and dates; the link keeps both totals, so the pack
                                         can raise the difference
    1. one to one, exact amounts         dates within the window, if one is set
    2. one to one, within the tolerance
    3. one to many, then many to one     one record against up to max_group records on the other
                                         side whose amounts add up to it
    4. groups, if the pack asks          everything left in a key, when both sides' totals agree

A pass links records only where its answer is the only one. Where two or more answers fit, the
records are listed together as ambiguous, for a person to decide, and no later pass touches them.
No record is used twice, and the same records give the same result in any order.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from itertools import combinations
from typing import Any

from .ids import value_id

ZERO = Decimal("0")


@dataclass(frozen=True)
class Side:
    """How to read one side's records."""

    name: str  # for people, such as "bank" or "ledger"
    key: Callable[[Any], tuple]  # records match only within an equal key; include the currency
    amount: Callable[[Any], Decimal]
    date: Callable[[Any], date] | None = None  # needed when the spec sets a date window
    # The references a record prints, such as a settlement's UTR, or every word of a bank line's narration.
    # When both sides give them, records that share one pair first (pass 0).
    references: Callable[[Any], Iterable[str]] | None = None
    # The last day of a record's span of dates, such as the end of the window a payment was approved for; its
    # date is then the span's first day. Two records' dates fit when their spans come within the spec's days.
    until: Callable[[Any], date] | None = None


@dataclass(frozen=True)
class MatchSpec:
    rule_id: str
    rule_version: str
    left: Side
    right: Side
    tolerance: Decimal = ZERO  # the largest difference allowed between matched amounts
    days: int | None = None  # the largest gap allowed between matched dates; None: dates not compared
    max_group: int = 3  # the most records one record may match on the other side
    max_candidates: int = 20  # a one-to-many search with more candidates stops, and says so
    groups: bool = False  # match what is left in a key when both sides' totals agree


@dataclass(frozen=True)
class Link:
    id: str
    kind: str  # "one_to_one", "one_to_many", "many_to_one" or "group"
    left: tuple[str, ...]
    right: tuple[str, ...]
    left_total: Decimal
    right_total: Decimal
    rule_id: str
    rule_version: str

    @property
    def difference(self) -> Decimal:
        return self.right_total - self.left_total

    def to_canonical(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "left": list(self.left),
            "right": list(self.right),
            "left_total": self.left_total,
            "right_total": self.right_total,
            "difference": self.difference,
            "rule": {"id": self.rule_id, "version": self.rule_version},
        }


@dataclass(frozen=True)
class Ambiguity:
    id: str
    left: tuple[str, ...]
    right: tuple[str, ...]
    why: str
    rule_id: str
    rule_version: str

    def to_canonical(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "left": list(self.left),
            "right": list(self.right),
            "why": self.why,
            "rule": {"id": self.rule_id, "version": self.rule_version},
        }


@dataclass(frozen=True)
class Unmatched:
    id: str  # the record's own id
    side: str  # "left" or "right"
    reason: str  # "no candidate" or "search limit"

    def to_canonical(self) -> dict[str, Any]:
        return {"id": self.id, "side": self.side, "reason": self.reason}


@dataclass(frozen=True)
class MatchResult:
    links: tuple[Link, ...]
    ambiguous: tuple[Ambiguity, ...]
    unmatched: tuple[Unmatched, ...]

    def to_canonical(self) -> dict[str, Any]:
        return {
            "links": [link.to_canonical() for link in self.links],
            "ambiguous": [item.to_canonical() for item in self.ambiguous],
            "unmatched": [item.to_canonical() for item in self.unmatched],
        }


@dataclass(frozen=True)
class _Item:
    id: str
    side: str
    key: tuple
    amount: Decimal
    day: date | None
    refs: frozenset[str] = frozenset()
    until: date | None = None  # the last day of its span of dates; None: its one date

    def order(self) -> tuple:
        return (self.amount, self.day or date.min, self.id)


def _items(records: Iterable[Any], side: Side, name: str, spec: MatchSpec) -> list[_Item]:
    if spec.days is not None and side.date is None:
        raise ValueError(f"the {side.name} side needs a date, because the match allows {spec.days} days")
    if side.until is not None and side.date is None:
        raise ValueError(f"the {side.name} side gives the last day of a span of dates, so it needs the first day too")
    items = []
    for record in records:
        amount = side.amount(record)
        if not isinstance(amount, Decimal) or not amount.is_finite():
            raise TypeError(f"{side.name} amounts must be exact decimals, not {type(amount).__name__}")
        refs = frozenset(str(ref) for ref in side.references(record) if ref) if side.references else frozenset()
        day = side.date(record) if side.date else None
        until = side.until(record) if side.until else None
        if until is not None and day is not None and until < day:
            raise ValueError(f"the {side.name} record {record.id} has a span of dates that ends before it starts")
        items.append(_Item(record.id, name, tuple(side.key(record)), amount, day, refs, until))
    return items


def _merge(groups: list[list[_Item]]) -> list[list[_Item]]:
    """Groups that share a record become one group, so each ambiguity is listed once, whole."""
    merged: list[dict[str, _Item]] = []
    for group in groups:
        members = {item.id: item for item in group}
        for other in [existing for existing in merged if existing.keys() & members.keys()]:
            members.update(other)
            merged.remove(other)
        merged.append(members)
    return [sorted(members.values(), key=lambda item: item.id) for members in merged]


class _Search:
    """One key's records, matched pass by pass."""

    def __init__(self, spec: MatchSpec, lefts: list[_Item], rights: list[_Item]):
        self.spec = spec
        self.open = {"left": sorted(lefts, key=_Item.order), "right": sorted(rights, key=_Item.order)}
        self.links: list[Link] = []
        self.ambiguous: list[Ambiguity] = []
        self.search_limited: set[str] = set()

    def dates_fit(self, a: _Item, b: _Item) -> bool:
        """Whether two records' dates come within the window: for one date each, the days between them; for a
        span, the days from the end of the earlier to the start of the later, none when the spans overlap."""
        if self.spec.days is None:
            return True
        gap = max(a.day, b.day) - min(a.until or a.day, b.until or b.day)
        return gap.days <= self.spec.days

    def close(self, items: Iterable[_Item]) -> None:
        gone = {item.id for item in items}
        for side in self.open:
            self.open[side] = [item for item in self.open[side] if item.id not in gone]

    def link(self, kind: str, lefts: list[_Item], rights: list[_Item]) -> None:
        left_ids = tuple(sorted(item.id for item in lefts))
        right_ids = tuple(sorted(item.id for item in rights))
        self.links.append(
            Link(
                id=value_id(self.spec.rule_id, self.spec.rule_version, f"link|{kind}", left_ids + right_ids),
                kind=kind,
                left=left_ids,
                right=right_ids,
                left_total=sum((item.amount for item in lefts), ZERO),
                right_total=sum((item.amount for item in rights), ZERO),
                rule_id=self.spec.rule_id,
                rule_version=self.spec.rule_version,
            )
        )
        self.close(lefts + rights)

    def hold(self, items: list[_Item], why: str) -> None:
        lefts = tuple(sorted(item.id for item in items if item.side == "left"))
        rights = tuple(sorted(item.id for item in items if item.side == "right"))
        self.ambiguous.append(
            Ambiguity(
                id=value_id(self.spec.rule_id, self.spec.rule_version, "ambiguous", lefts + rights),
                left=lefts,
                right=rights,
                why=why,
                rule_id=self.spec.rule_id,
                rule_version=self.spec.rule_version,
            )
        )
        self.close(items)

    def by_reference(self) -> None:
        """Pass 0: a record on one side and a record on the other that print the same reference pair, whatever
        their amounts and dates, when each is the other's only such record. Records tied by references to more
        than one record on the other side are listed together as ambiguous. A record that shares no reference
        goes on to the later passes."""
        holders: dict[str, dict[str, list[_Item]]] = {}
        for side in ("left", "right"):
            for item in self.open[side]:
                for ref in item.refs:
                    holders.setdefault(ref, {"left": [], "right": []})[side].append(item)
        parent: dict[str, str] = {}
        items: dict[str, _Item] = {}

        def root(node: str) -> str:
            while parent[node] != node:
                parent[node] = parent[parent[node]]
                node = parent[node]
            return node

        for ref in sorted(holders):
            both = holders[ref]
            if not both["left"] or not both["right"]:
                continue
            members = both["left"] + both["right"]
            for item in members:
                items[item.id] = item
                parent.setdefault(item.id, item.id)
            for item in members[1:]:
                parent[root(item.id)] = root(members[0].id)
        components: dict[str, list[_Item]] = {}
        for node, item in sorted(items.items()):
            components.setdefault(root(node), []).append(item)
        for members in sorted(components.values(), key=lambda group: sorted(item.id for item in group)):
            lefts = [item for item in members if item.side == "left"]
            rights = [item for item in members if item.side == "right"]
            if len(lefts) == 1 and len(rights) == 1:
                self.link("reference", lefts, rights)
            else:
                self.hold(members, f"{len(lefts)} {self.spec.left.name} and {len(rights)} {self.spec.right.name} "
                                   "records print the same reference")  # fmt: skip

    def one_to_one(self, tolerance: Decimal) -> None:
        """Links pairs that are each other's only candidate; a tangle of candidates is ambiguous."""
        rights = self.open["right"]
        amounts = [item.amount for item in rights]
        parent: dict[str, str] = {}

        def root(node: str) -> str:
            while parent[node] != node:
                parent[node] = parent[parent[node]]
                node = parent[node]
            return node

        items: dict[str, _Item] = {}
        for left in self.open["left"]:
            low, high = bisect_left(amounts, left.amount - tolerance), bisect_right(amounts, left.amount + tolerance)
            for right in rights[low:high]:
                if not self.dates_fit(left, right):
                    continue
                for item in (left, right):
                    items[item.id] = item
                    parent.setdefault(item.id, item.id)
                parent[root(left.id)] = root(right.id)
        components: dict[str, list[_Item]] = {}
        for node, item in sorted(items.items()):
            components.setdefault(root(node), []).append(item)
        for members in sorted(components.values(), key=lambda group: sorted(item.id for item in group)):
            lefts = [item for item in members if item.side == "left"]
            rights_here = [item for item in members if item.side == "right"]
            if len(lefts) == 1 and len(rights_here) == 1:
                self.link("one_to_one", lefts, rights_here)
            else:
                self.hold(members, f"{len(lefts)} {self.spec.left.name} and {len(rights_here)} "
                                   f"{self.spec.right.name} records could pair in more than one way")  # fmt: skip

    def one_to_many(self, one: str, many: str, kind: str) -> None:
        """One record against a set of up to max_group records on the other side that adds up to it."""
        tolerance = self.spec.tolerance
        proposals: dict[str, tuple[_Item, tuple[_Item, ...]]] = {}
        tangled: list[list[_Item]] = []
        for record in self.open[one]:
            sign = record.amount >= 0
            candidates = [
                item
                for item in self.open[many]
                if (item.amount >= 0) == sign and abs(item.amount) <= abs(record.amount) + tolerance
                and self.dates_fit(record, item)
            ]  # fmt: skip
            if len(candidates) > self.spec.max_candidates:
                self.search_limited.add(record.id)
                continue
            found = [
                combo
                for size in range(2, self.spec.max_group + 1)
                for combo in combinations(candidates, size)
                if abs(sum((item.amount for item in combo), ZERO) - record.amount) <= tolerance
            ]
            if len(found) == 1:
                proposals[record.id] = (record, found[0])
            elif found:
                tangled.append([record, *{item.id: item for combo in found for item in combo}.values()])
        # A unique answer that shares a record with another answer, or with an ambiguous search, is
        # not unique after all: it joins the tangle, so the order of the records never decides.
        uses: dict[str, int] = {}
        for _, combo in proposals.values():
            for item in combo:
                uses[item.id] = uses.get(item.id, 0) + 1
        tangled_ids = {item.id for group in tangled for item in group}
        clean = []
        for record_id in sorted(proposals):
            record, combo = proposals[record_id]
            if any(uses[item.id] > 1 or item.id in tangled_ids for item in combo):
                tangled.append([record, *combo])
            else:
                clean.append((record, combo))
        for group in _merge(tangled):
            lefts = sum(1 for item in group if item.side == "left")
            self.hold(group, f"{lefts} {self.spec.left.name} and {len(group) - lefts} {self.spec.right.name} "
                             "records could be combined in more than one way")  # fmt: skip
        for record, combo in clean:
            lefts, rights = ([record], list(combo)) if one == "left" else (list(combo), [record])
            self.link(kind, lefts, rights)

    def groups(self) -> None:
        lefts, rights = self.open["left"], self.open["right"]
        if lefts and rights:
            left_total = sum((item.amount for item in lefts), ZERO)
            right_total = sum((item.amount for item in rights), ZERO)
            if abs(right_total - left_total) <= self.spec.tolerance:
                self.link("group", list(lefts), list(rights))

    def run(self) -> None:
        if self.spec.left.references and self.spec.right.references:
            self.by_reference()
        self.one_to_one(ZERO)
        if self.spec.tolerance > 0:
            self.one_to_one(self.spec.tolerance)
        if self.spec.max_group >= 2:
            self.one_to_many("left", "right", "one_to_many")
            self.one_to_many("right", "left", "many_to_one")
        if self.spec.groups:
            self.groups()


def match(left: Iterable[Any], right: Iterable[Any], spec: MatchSpec) -> MatchResult:
    lefts, rights = _items(left, spec.left, "left", spec), _items(right, spec.right, "right", spec)
    ids = [item.id for item in lefts + rights]
    if len(set(ids)) != len(ids):
        raise ValueError("record ids must be unique across both sides")
    keys = {item.key for item in lefts + rights}
    links: list[Link] = []
    ambiguous: list[Ambiguity] = []
    unmatched: list[Unmatched] = []
    for key in sorted(keys, key=repr):
        here = [item for item in lefts if item.key == key], [item for item in rights if item.key == key]
        search = _Search(spec, *here)
        search.run()
        links.extend(search.links)
        ambiguous.extend(search.ambiguous)
        for side, items in search.open.items():
            for item in items:
                reason = "search limit" if item.id in search.search_limited else "no candidate"
                unmatched.append(Unmatched(item.id, side, reason))
    return MatchResult(
        links=tuple(sorted(links, key=lambda link: link.id)),
        ambiguous=tuple(sorted(ambiguous, key=lambda item: item.id)),
        unmatched=tuple(sorted(unmatched, key=lambda item: (item.side, item.id))),
    )
