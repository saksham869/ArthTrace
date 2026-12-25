"""The matching engine (kernel/match.py): bank lines against ledger entries, as any module would use it."""
from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import pytest

from arth_engine.kernel.canonical import canonical_bytes
from arth_engine.kernel.match import MatchSpec, Side, match


@dataclass(frozen=True)
class Line:
    id: str
    amount: Decimal
    day: date = date(2026, 1, 5)
    account: str = "A1"
    currency: str = "INR"


def side(name: str) -> Side:
    def key(line):
        return (line.account, line.currency)

    return Side(name, key=key, amount=lambda line: line.amount, date=lambda line: line.day)


def spec(**changes) -> MatchSpec:
    return MatchSpec(rule_id="MATCH-TEST", rule_version="0.1.0", left=side("bank"), right=side("ledger"), **changes)


def lines(prefix: str, *amounts: str) -> list[Line]:
    return [Line(f"{prefix}{number}", Decimal(amount)) for number, amount in enumerate(amounts, 1)]


def accounted(result) -> list[str]:
    """Every record the result mentions, once per mention."""
    ids = [item for link in result.links for item in link.left + link.right]
    ids += [item for group in result.ambiguous for item in group.left + group.right]
    return ids + [item.id for item in result.unmatched]


def pairs(result) -> list[tuple[str, tuple[str, ...], tuple[str, ...]]]:
    return sorted((link.kind, link.left, link.right) for link in result.links)


def test_exact_pairs_are_linked_with_their_rule_and_totals():
    result = match(lines("b", "100.00", "250.00"), lines("l", "250.00", "100.00"), spec())
    assert pairs(result) == [("one_to_one", ("b1",), ("l2",)), ("one_to_one", ("b2",), ("l1",))]
    link = next(link for link in result.links if link.left == ("b1",))
    assert (link.left_total, link.right_total, link.difference) == (Decimal("100.00"), Decimal("100.00"), Decimal("0"))
    assert (link.rule_id, link.rule_version, len(link.id)) == ("MATCH-TEST", "0.1.0", 64)
    assert result.ambiguous == () and result.unmatched == ()


def test_within_the_tolerance_the_difference_is_recorded():
    result = match(lines("b", "100.00", "200.00"), lines("l", "100.40", "201.00"), spec(tolerance=Decimal("0.50")))
    (link,) = result.links
    assert (link.left, link.right, link.difference) == (("b1",), ("l1",), Decimal("0.40"))
    assert [(item.side, item.id) for item in result.unmatched] == [("left", "b2"), ("right", "l2")]


def test_an_exact_answer_comes_before_a_close_one():
    result = match(lines("b", "100"), lines("l", "100", "100.5"), spec(tolerance=Decimal("1")))
    assert pairs(result) == [("one_to_one", ("b1",), ("l1",))]
    assert [(item.id, item.reason) for item in result.unmatched] == [("l2", "no candidate")]


def test_two_equally_good_answers_are_never_chosen_between():
    result = match(lines("b", "100", "100"), lines("l", "100", "100"), spec())
    assert result.links == () and result.unmatched == ()
    (group,) = result.ambiguous
    assert (group.left, group.right) == (("b1", "b2"), ("l1", "l2"))
    assert "could pair in more than one way" in group.why


def test_dates_outside_the_window_do_not_match():
    bank, ledger = [Line("b1", Decimal("100"), date(2026, 1, 1))], [Line("l1", Decimal("100"), date(2026, 1, 10))]
    assert match(bank, ledger, spec(days=3)).links == ()
    assert pairs(match(bank, ledger, spec(days=9))) == [("one_to_one", ("b1",), ("l1",))]


def test_keys_keep_accounts_and_currencies_apart():
    bank = [Line("b1", Decimal("100"), currency="USD"), Line("b2", Decimal("100"), account="A2")]
    result = match(bank, [Line("l1", Decimal("100"))], spec())
    assert result.links == () and len(result.unmatched) == 3


def test_one_to_many_finds_the_only_set_that_adds_up():
    result = match(lines("b", "300"), lines("l", "100", "200", "75"), spec())
    assert pairs(result) == [("one_to_many", ("b1",), ("l1", "l2"))]
    assert [item.id for item in result.unmatched] == ["l3"]


def test_many_to_one_is_the_same_from_the_other_side():
    result = match(lines("b", "100", "200"), lines("l", "300"), spec())
    assert pairs(result) == [("many_to_one", ("b1", "b2"), ("l1",))]


def test_two_sets_that_add_up_are_ambiguous():
    result = match(lines("b", "300"), lines("l", "100", "200", "150", "150"), spec())
    assert result.links == ()
    (group,) = result.ambiguous
    assert (group.left, group.right) == (("b1",), ("l1", "l2", "l3", "l4"))


def test_answers_that_share_a_record_are_ambiguous_together():
    result = match(lines("b", "300", "250"), lines("l", "100", "200", "50"), spec())
    assert result.links == ()
    (group,) = result.ambiguous
    assert (group.left, group.right) == (("b1", "b2"), ("l1", "l2", "l3"))


def test_groups_match_only_when_asked_and_only_when_totals_agree():
    bank, ledger = lines("b", "50", "70"), lines("l", "60", "60")
    assert match(bank, ledger, spec()).links == ()
    assert pairs(match(bank, ledger, spec(groups=True))) == [("group", ("b1", "b2"), ("l1", "l2"))]
    assert match(bank, lines("l", "60", "61"), spec(groups=True)).links == ()


def test_a_search_too_large_to_finish_says_so():
    result = match(lines("b", "300"), lines("l", "100", "200", "50"), spec(max_candidates=2))
    reasons = {item.id: item.reason for item in result.unmatched}
    assert reasons == {"b1": "search limit", "l1": "no candidate", "l2": "no candidate", "l3": "no candidate"}


def test_every_record_is_accounted_for_once_and_order_never_matters():
    bank = lines("b", "100", "100", "100", "300", "40", "60", "999", "10.10")
    ledger = lines("l", "100", "100", "200", "100", "100", "5", "10.00")
    rules = spec(tolerance=Decimal("0.10"), groups=False)
    result = match(bank, ledger, rules)
    assert sorted(accounted(result)) == sorted(line.id for line in bank + ledger)
    shuffled = random.Random(7)
    for _ in range(5):
        bank_mixed, ledger_mixed = bank[:], ledger[:]
        shuffled.shuffle(bank_mixed)
        shuffled.shuffle(ledger_mixed)
        again = match(bank_mixed, ledger_mixed, rules)
        assert canonical_bytes(again.to_canonical()) == canonical_bytes(result.to_canonical())


def test_duplicate_ids_and_inexact_amounts_are_refused():
    with pytest.raises(ValueError):
        match(lines("b", "1"), [Line("b1", Decimal("1"))], spec())
    with pytest.raises(TypeError):
        match([Line("b1", 1.5)], [], spec())
    with pytest.raises(ValueError):
        no_dates = Side("bank", key=lambda line: (), amount=lambda line: line.amount)
        match([], [], MatchSpec("R", "1", left=no_dates, right=side("ledger"), days=2))


@dataclass(frozen=True)
class Printed:
    """A record that prints references, such as a settlement's UTR or the words of a bank line's narration."""

    id: str
    amount: Decimal
    refs: tuple[str, ...] = ()
    day: date = date(2026, 1, 5)
    currency: str = "INR"


def by_reference(**changes) -> MatchSpec:
    def sided(name: str) -> Side:
        return Side(name, key=lambda record: (record.currency,), amount=lambda record: record.amount,
                    date=lambda record: record.day, references=lambda record: record.refs)  # fmt: skip

    return MatchSpec(rule_id="MATCH-TEST", rule_version="0.1.0", left=sided("settlement"), right=sided("bank"),
                     days=3, max_group=1, **changes)  # fmt: skip


def test_records_that_print_the_same_reference_pair_whatever_their_amounts_and_dates():
    settlements = [Printed("s1", Decimal("1000.00"), ("UTR0001",)), Printed("s2", Decimal("500.00"), ("UTR0002",))]
    bank = [Printed("b1", Decimal("985.00"), ("NEFT", "UTR0001", "EXAMPLE"), date(2026, 2, 1)),
            Printed("b2", Decimal("500.00"), ("NEFT", "EXAMPLE"))]  # fmt: skip
    result = match(settlements, bank, by_reference())
    kinds = {(link.left, link.right): (link.kind, link.difference) for link in result.links}
    assert kinds == {(("s1",), ("b1",)): ("reference", Decimal("-15.00")), (("s2",), ("b2",)): ("one_to_one", 0)}
    assert result.ambiguous == () and result.unmatched == ()


def test_a_reference_two_records_print_on_one_side_is_ambiguous_and_never_falls_through_to_amounts():
    settlements = [Printed("s1", Decimal("1000.00"), ("UTR0001",))]
    bank = [Printed("b1", Decimal("1000.00"), ("UTR0001",)), Printed("b2", Decimal("1000.00"), ("UTR0001",))]
    result = match(settlements, bank, by_reference())
    assert result.links == ()
    assert [(group.left, group.right) for group in result.ambiguous] == [(("s1",), ("b1", "b2"))]
    assert "print the same reference" in result.ambiguous[0].why


def test_references_only_one_side_prints_join_nothing_and_without_references_the_pass_is_skipped():
    settlements = [Printed("s1", Decimal("1000.00"), ("UTR0001",))]
    bank = [Printed("b1", Decimal("1000.00"), ("NEFT",)), Printed("b2", Decimal("1000.00"), ("NEFT",), date(2026, 3, 1))]
    assert [link.kind for link in match(settlements, bank, by_reference()).links] == ["one_to_one"]
    plain = MatchSpec(rule_id="MATCH-TEST", rule_version="0.1.0", left=side("bank"), right=side("ledger"))
    tied = [Line("l1", Decimal("5.00"))], [Line("r1", Decimal("7.00"))]
    assert [item.id for item in match(*tied, plain).unmatched] == ["l1", "r1"]


def test_the_reference_pass_gives_the_same_result_in_any_order():
    settlements = [Printed(f"s{n}", Decimal(100 * n), (f"UTR{n:04d}",)) for n in range(1, 7)]
    bank = [Printed(f"b{n}", Decimal(100 * n - (5 if n == 3 else 0)), ("NEFT", f"UTR{n:04d}")) for n in range(1, 7)]
    bank.append(Printed("b9", Decimal("400.00"), ("NEFT", "UTR0004")))
    first = canonical_bytes(match(settlements, bank, by_reference()).to_canonical())
    for seed in range(5):
        random.Random(seed).shuffle(settlements)
        random.Random(seed + 7).shuffle(bank)
        assert canonical_bytes(match(settlements, bank, by_reference()).to_canonical()) == first


@dataclass(frozen=True)
class Dated:
    id: str
    amount: Decimal
    day: date
    until: date | None = None
    currency: str = "INR"


def by_span(days: int | None = 0) -> MatchSpec:
    """Approved payments, each with the window its approval covers, against bank lines, each with one date."""
    approved = Side("approved payment", key=lambda record: (record.currency,), amount=lambda record: record.amount,
                    date=lambda record: record.day, until=lambda record: record.until)  # fmt: skip
    bank = Side("bank line", key=lambda record: (record.currency,), amount=lambda record: record.amount,
                date=lambda record: record.day)  # fmt: skip
    return MatchSpec(rule_id="MATCH-TEST", rule_version="0.1.0", left=approved, right=bank, days=days, max_group=1)


def test_a_date_inside_a_span_fits_and_one_outside_it_only_within_the_window_of_days():
    approved = [Dated("p1", Decimal("500.00"), date(2026, 3, 10), date(2026, 3, 14))]
    for day in (date(2026, 3, 10), date(2026, 3, 12), date(2026, 3, 14)):
        assert [link.right for link in match(approved, [Dated("b1", Decimal("500.00"), day)], by_span()).links] == [("b1",)]
    late, early = [Dated("b1", Decimal("500.00"), date(2026, 3, 16))], [Dated("b1", Decimal("500.00"), date(2026, 3, 7))]
    assert match(approved, late, by_span()).links == () and match(approved, early, by_span()).links == ()
    assert [link.right for link in match(approved, late, by_span(days=2)).links] == [("b1",)]
    assert match(approved, early, by_span(days=2)).links == ()  # three days before the window opens
    assert [link.right for link in match(approved, late, by_span(days=None)).links] == [("b1",)]


def test_spans_on_both_sides_fit_when_they_overlap_and_a_day_two_spans_cover_is_ambiguous():
    approved = [Dated("p1", Decimal("500.00"), date(2026, 3, 1), date(2026, 3, 10)),
                Dated("p2", Decimal("500.00"), date(2026, 3, 8), date(2026, 3, 20))]  # fmt: skip
    result = match(approved, [Dated("b1", Decimal("500.00"), date(2026, 3, 9))], by_span())
    assert result.links == () and [(item.left, item.right) for item in result.ambiguous] == [(("p1", "p2"), ("b1",))]
    alone = match(approved, [Dated("b1", Decimal("500.00"), date(2026, 3, 15))], by_span())
    assert [(link.left, link.right) for link in alone.links] == [(("p2",), ("b1",))]
    both = Side("other", key=lambda record: (record.currency,), amount=lambda record: record.amount,
                date=lambda record: record.day, until=lambda record: record.until)  # fmt: skip
    spans = MatchSpec(rule_id="MATCH-TEST", rule_version="0.1.0", left=by_span().left, right=both, days=0, max_group=1)
    overlapping = [Dated("q1", Decimal("500.00"), date(2026, 3, 18), date(2026, 3, 25))]
    assert [(link.left, link.right) for link in match(approved[1:], overlapping, spans).links] == [(("p2",), ("q1",))]
    apart = [Dated("q1", Decimal("500.00"), date(2026, 3, 21), date(2026, 3, 25))]
    assert match(approved[1:], apart, spans).links == ()


def test_a_span_that_ends_before_it_starts_or_has_no_first_day_is_refused():
    backwards = [Dated("p1", Decimal("500.00"), date(2026, 3, 10), date(2026, 3, 9))]
    with pytest.raises(ValueError, match="ends before it starts"):
        match(backwards, [], by_span())
    no_start = Side("approved payment", key=lambda record: (record.currency,), amount=lambda record: record.amount,
                    until=lambda record: record.until)  # fmt: skip
    with pytest.raises(ValueError, match="needs the first day too"):
        match([], [], MatchSpec(rule_id="MATCH-TEST", rule_version="0.1.0", left=no_start, right=by_span().right))
