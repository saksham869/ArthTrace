"""MATCH-PAYMENT-EXECUTION: each payment the bank made, checked against the payment the company approved.

Each line of the bank's payment report pairs with the approved payment whose payment id it gives back, in
any case. A payment can have more than one line: a payment the bank rejected and the company sent again has
a rejected line and a paid one. Only a paid line moved money. A paid line that gives no payment id, or one
the approved list does not have, may still be a payment the company approved, made another way: the
kernel's matcher pairs it with the one approved payment, not yet paid by its id, to the same account and bank
code, of exactly its amount, whose approval covers the day it was paid. Every paid line paired is then
checked against its approval:

    E26, beneficiary changed (high): the bank paid an account or a bank code other than the approved one.
    E27, amount differs (high): the bank paid more or less than the approved amount.
    E32, paid from another account (high): the bank paid it from an account other than the approved one;
         checked where both files name the account, as a list or a report a CA's map reads may not.
    E31, paid before it was approved (high): the bank paid it before the day it was approved.
    E30, paid outside its window (medium): the bank paid it after it was approved, but before or after the
         days its approval covers.

And the payments and lines as a whole:

    E28, paid more than once (high): an approved payment with two or more paid lines; the money left the
         account more than once for one approval.
    E29, approved but not paid (medium): an approved payment with no paid line, once its window has closed by
         the report's last day. A rejection or return the report gives for it is in the finding.
    E25, paid without approval (high): a paid line that pairs with no approved payment.
    E16, ambiguous match (medium): a paid line that could pair with more than one approved payment by account
         and amount, or the other way; the engine lists them, picks none, and the CA decides.

An approved payment whose window is still open on the report's last day, with no paid line, is not due yet
and raises nothing. Rejected and returned lines raise nothing of their own.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from arth_engine.errors import CaseFileError
from arth_engine.kernel.canonical import digest
from arth_engine.kernel.ids import finding_id, value_id
from arth_engine.kernel.match import Link, MatchResult, MatchSpec, Side, match
from arth_engine.kernel.rules import RuleInfo
from arth_engine.model import CaseInput, Finding
from arth_engine.workflow import Matching

from ..assurance.approvals import place
from ..assurance.model import PAID, ApprovedPayment, BankPayment

ID = "MATCH-PAYMENT-EXECUTION"
VERSION = "0.1.0"
AMBIGUOUS = "E16"
NOT_APPROVED = "E25"
BENEFICIARY = "E26"
AMOUNT = "E27"
TWICE = "E28"
NOT_PAID = "E29"
OUTSIDE = "E30"
BEFORE = "E31"
SOURCE = "E32"
BY_ID = "payment id"
BY_ACCOUNT = "account and amount"
PAYMENT_STATUSES = (
    "paid as approved", "paid with differences", "paid more than once", "not paid", "not due yet", "ambiguous",
)  # fmt: skip
LINE_STATUSES = ("matched", "not approved", "ambiguous", "rejected", "returned")
ZERO = Decimal("0.00")

PARAMS = {
    "pairs": "each line of the bank's payment report with the approved payment whose payment id it gives back, in any "
    "case; only a paid line moved money",
    "otherwise": "a paid line with no payment id the list approved pairs with the one approved payment, not paid by "
    "its id, to the same account and bank code, of exactly its amount, whose approval covers the day it was paid",
    "checks": "each paid line paired: the account and bank code it was paid to, its amount, the account it was paid "
    "from, and the day it was paid against the day the payment was approved and the days its approval covers",
    "not_paid": "an approved payment with no paid line once its window has closed by the report's last day",
    "statuses": "paid, rejected or returned, as the bank's report gives them",
}

INFO = RuleInfo(
    id=ID,
    version=VERSION,
    basis="each payment the bank made paired with the approved payment of its payment id, or else with the one approved "
    "payment to the same account, of the same amount, whose approval covers that day; each then checked against its "
    "approval, and a pairing that could go more than one way listed, never picked",
    params=PARAMS,
)


def rule() -> dict[str, Any]:
    # No CA has confirmed this rule yet, so every value it makes is labelled that way.
    return {"id": ID, "version": VERSION, "params_sha256": digest(PARAMS), "ca_confirmed": False}


def _day(text: str) -> date:
    return date.fromisoformat(text)


def _key(record: ApprovedPayment | BankPayment) -> tuple[str, str, str]:
    return (record.amount.currency, record.account, record.bank_code)


SPEC = MatchSpec(
    rule_id=ID,
    rule_version=VERSION,
    left=Side("approved", key=_key, amount=lambda record: record.amount.amount,
              date=lambda record: _day(record.pay_from), until=lambda record: _day(record.pay_until)),
    right=Side("bank", key=_key, amount=lambda record: record.amount.amount, date=lambda record: _day(record.executed_on)),
    days=0,
    max_group=1,
)  # fmt: skip


def _id(text: str) -> str:
    return text.strip().casefold()


@dataclass(frozen=True)
class PaymentExecutionMatch:
    """What MATCH-PAYMENT-EXECUTION hands to the computation and the working paper."""

    payments: tuple[ApprovedPayment, ...]  # every approved payment, list by list in the order each gives them
    lines: tuple[BankPayment, ...]  # every line of the bank's reports, report by report in their order
    paired: dict[str, str]  # a bank line's id: the id of the approved payment it pairs with, any status
    links: tuple[Link, ...]  # each approved payment and its paid lines, by payment id or by account and amount
    result: MatchResult  # the kernel's pass by account and amount
    runs_to: str  # the reports' last day: the latest day any line was paid, rejected or returned

    def lines_of(self, payment: ApprovedPayment) -> tuple[BankPayment, ...]:
        return tuple(line for line in self.lines if self.paired.get(line.id) == payment.id)

    def paid_lines(self, payment: ApprovedPayment) -> tuple[BankPayment, ...]:
        return tuple(line for line in self.lines_of(payment) if line.status == PAID)

    def payment_of(self, line: BankPayment) -> ApprovedPayment | None:
        return next((payment for payment in self.payments if payment.id == self.paired.get(line.id)), None)

    def held(self, record_id: str) -> bool:
        return any(record_id in item.left + item.right for item in self.result.ambiguous)

    def link_of(self, record_id: str) -> Link | None:
        return next((link for link in self.links if record_id in link.left + link.right), None)

    def paired_by(self, record_id: str) -> str:
        """How a paid line, or an approved payment's paid lines, were paired: BY_ID or BY_ACCOUNT; "" if not."""
        link = self.link_of(record_id)
        if link is None:
            return ""
        return BY_ID if link.kind == "payment_id" else BY_ACCOUNT

    def differences(self, payment: ApprovedPayment, line: BankPayment) -> tuple[str, ...]:
        """The codes a paid line raises against its approval, in the order the module's docstring gives them."""
        codes = []
        if (line.account, line.bank_code) != (payment.account, payment.bank_code):
            codes.append(BENEFICIARY)
        if line.amount.amount != payment.amount.amount:
            codes.append(AMOUNT)
        if payment.source_account and line.debit_account and line.debit_account != payment.source_account:
            codes.append(SOURCE)
        if line.executed_on < payment.approved_on:
            codes.append(BEFORE)
        elif not payment.pay_from <= line.executed_on <= payment.pay_until:
            codes.append(OUTSIDE)
        return tuple(codes)

    def status(self, record_id: str) -> str:
        """An approved payment's status, one of PAYMENT_STATUSES, or a bank line's, one of LINE_STATUSES."""
        payment = next((item for item in self.payments if item.id == record_id), None)
        if payment is None:
            line = next(item for item in self.lines if item.id == record_id)
            if line.status != PAID:
                return line.status
            if record_id in self.paired:
                return "matched"
            return "ambiguous" if self.held(record_id) else "not approved"
        if self.held(record_id):
            return "ambiguous"
        paid = self.paid_lines(payment)
        if len(paid) > 1:
            return "paid more than once"
        if paid:
            return "paid with differences" if self.differences(payment, paid[0]) else "paid as approved"
        return "not due yet" if payment.pay_until > self.runs_to else "not paid"

    def paid(self, payment: ApprovedPayment) -> Decimal:
        """What the bank paid for an approved payment: its paid lines' amounts together."""
        return sum((line.amount.amount for line in self.paid_lines(payment)), ZERO)

    def difference(self, payment: ApprovedPayment) -> Decimal:
        """Each paid line less the approved amount, together: zero for a payment paid as approved, or not paid."""
        return sum((line.amount.amount - payment.amount.amount for line in self.paid_lines(payment)), ZERO)

    def paid_again(self, payment: ApprovedPayment) -> Decimal:
        """The approved amount once for each paid line after the first."""
        return max(len(self.paid_lines(payment)) - 1, 0) * payment.amount.amount


def _sorted(records: list[Any]) -> tuple[Any, ...]:
    return tuple(sorted(records, key=lambda record: (record.source.document_sha256, record.sequence)))


def _refuse_repeats(payments: tuple[ApprovedPayment, ...], lines: tuple[BankPayment, ...]) -> None:
    """A payment id in two approved lists, or a bank reference in two reports, would count one payment twice."""
    for what, values in (
        ("the payment id", [(_id(payment.payment_id), payment.payment_id, payment.source.document_sha256)
                            for payment in payments]),
        ("the bank reference", [(_id(line.bank_reference), line.bank_reference, line.source.document_sha256)
                                for line in lines if line.bank_reference]),
    ):  # fmt: skip
        seen: dict[str, str] = {}
        for key, written, document in values:
            if key in seen and seen[key] != document:
                raise CaseFileError(f"{what} {written} is in two of the case's files; give each payment once per case")
            seen[key] = document
    currencies = sorted({record.amount.currency for record in (*payments, *lines)})
    if len(currencies) > 1:
        raise CaseFileError(f"the approved payments and the bank's report are in {', '.join(currencies)}; check one "
                            "currency per case")  # fmt: skip


def _paid_text(line: BankPayment) -> str:
    reference = f" (bank reference {line.bank_reference})" if line.bank_reference else ""
    return f"{line.amount.amount} on {line.executed_on}{reference}"


def _finding(code: str, severity: str, records: tuple[Any, ...], what: str, **detail: Any) -> Finding:
    record_ids = tuple(record.id for record in records)
    lines = [place(record, "the approved payment" if isinstance(record, ApprovedPayment) else "the bank's line")
             for record in records]  # fmt: skip
    return Finding(id=finding_id(ID, VERSION, code, record_ids), check_id=ID, check_version=VERSION, code=code,
                   severity=severity, record_ids=record_ids, detail={"what": what, **detail, "lines": lines})  # fmt: skip


def _against(matched: PaymentExecutionMatch, payment: ApprovedPayment, line: BankPayment) -> list[Finding]:
    """What a paid line raises against its approval."""
    findings = []
    pid, paid_on = payment.payment_id, line.executed_on
    for code in matched.differences(payment, line):
        if code == BENEFICIARY:
            changed = " and ".join(words for words, same in (("account", line.account == payment.account),
                                                             ("bank code", line.bank_code == payment.bank_code)) if not same)  # fmt: skip
            findings.append(_finding(code, "high", (payment, line), (
                f"the payment {pid} was approved to {payment.beneficiary}'s account {payment.account} at "
                f"{payment.bank_code}, and the bank paid it on {paid_on} to account {line.account} at {line.bank_code}, "
                f"a different {changed}"), payment_id=pid, approved_account=payment.account,
                approved_bank_code=payment.bank_code, paid_account=line.account, paid_bank_code=line.bank_code))
        elif code == AMOUNT:
            difference = line.amount.amount - payment.amount.amount
            findings.append(_finding(code, "high", (payment, line), (
                f"the payment {pid} was approved for {payment.amount.amount}, and the bank paid {line.amount.amount} on "
                f"{paid_on}: {abs(difference)} {'more' if difference > 0 else 'less'} than approved"),
                payment_id=pid, approved=str(payment.amount.amount), paid=str(line.amount.amount),
                difference=str(difference)))
        elif code == SOURCE:
            findings.append(_finding(code, "high", (payment, line), (
                f"the payment {pid} was approved to be paid from account {payment.source_account}, and the bank paid it "
                f"from account {line.debit_account} on {paid_on}"), payment_id=pid,
                approved_account=payment.source_account, paid_from=line.debit_account))
        elif code == BEFORE:
            days = (_day(payment.approved_on) - _day(paid_on)).days
            findings.append(_finding(code, "high", (payment, line), (
                f"the payment {pid} was approved on {payment.approved_on}, and the bank paid it on {paid_on}, {days} "
                f"day{'s' if days != 1 else ''} before it was approved"), payment_id=pid, days=days))
        else:
            early = paid_on < payment.pay_from
            days = (_day(payment.pay_from) - _day(paid_on)).days if early else (_day(paid_on) - _day(payment.pay_until)).days
            when = f"before its window opened on {payment.pay_from}" if early else f"after its window closed on {payment.pay_until}"
            findings.append(_finding(code, "medium", (payment, line), (
                f"the payment {pid} was approved for {payment.pay_from} to {payment.pay_until}, and the bank paid it on "
                f"{paid_on}, {days} day{'s' if days != 1 else ''} {when}"), payment_id=pid, days=days,
                side="before" if early else "after"))
    return findings  # fmt: skip


def run(records: tuple[Any, ...], case: CaseInput) -> Matching:
    """Stage 5: the bank's payment report against the approved payments."""
    payments = _sorted([record for record in records if isinstance(record, ApprovedPayment)])
    lines = _sorted([record for record in records if isinstance(record, BankPayment)])
    _refuse_repeats(payments, lines)
    by_id = {_id(payment.payment_id): payment for payment in payments}
    paired = {line.id: by_id[_id(line.payment_id)].id for line in lines if line.payment_id and _id(line.payment_id) in by_id}

    def paid_by_id(payment: ApprovedPayment) -> list[BankPayment]:
        return [line for line in lines if line.status == PAID and paired.get(line.id) == payment.id]

    left = [payment for payment in payments if not paid_by_id(payment)]
    right = [line for line in lines if line.status == PAID and line.id not in paired]
    result = match(left, right, SPEC)
    links = []
    for payment in payments:
        found = paid_by_id(payment)
        if found:
            ids = tuple(sorted(line.id for line in found))
            links.append(Link(id=value_id(ID, VERSION, "link|payment_id", (payment.id, *ids)), kind="payment_id",
                              left=(payment.id,), right=ids, left_total=payment.amount.amount,
                              right_total=sum((line.amount.amount for line in found), ZERO), rule_id=ID,
                              rule_version=VERSION))  # fmt: skip
    for link in result.links:
        paired[link.right[0]] = link.left[0]
    matched = PaymentExecutionMatch(
        payments=payments,
        lines=lines,
        paired=paired,
        links=tuple(sorted((*links, *result.links), key=lambda link: link.id)),
        result=result,
        runs_to=max(line.executed_on for line in lines),
    )

    findings: list[Finding] = []
    for payment in payments:
        paid = matched.paid_lines(payment)
        if len(paid) > 1:
            extra = matched.paid_again(payment)
            findings.append(_finding(TWICE, "high", (payment, *paid), (
                f"the payment {payment.payment_id} of {payment.amount.amount} to {payment.beneficiary} was paid "
                f"{len(paid)} times: {'; '.join(_paid_text(line) for line in paid)}; one approval covers one payment, so "
                f"{extra} left the account that no approval covers"), payment_id=payment.payment_id, times=len(paid),
                paid_again=str(extra)))  # fmt: skip
        for line in paid:
            findings += _against(matched, payment, line)
        if matched.status(payment.id) == "not paid":
            said = "; ".join(f"the bank {line.status} it on {line.executed_on}" + (f": {line.reason}" if line.reason else "")
                             for line in matched.lines_of(payment))  # fmt: skip
            findings.append(_finding(NOT_PAID, "medium", (payment, *matched.lines_of(payment)), (
                f"the payment {payment.payment_id} of {payment.amount.amount} to {payment.beneficiary}, approved for "
                f"{payment.pay_from} to {payment.pay_until}, has no paid line in the bank's report, which runs to "
                f"{matched.runs_to}" + (f"; {said}" if said else "")), payment_id=payment.payment_id,
                amount=str(payment.amount.amount)))  # fmt: skip
    for line in lines:
        if matched.status(line.id) != "not approved":
            continue
        given = (f"gives the payment id {line.payment_id}, which the approved list does not have" if line.payment_id
                 else "gives no payment id")  # fmt: skip
        whom = line.beneficiary or "a beneficiary the report does not name"
        # An approved payment this line fits, by account, amount and day, is one paid already by its payment id:
        # the line may be that payment made a second time, with no approval of its own.
        repeats = [payment for payment in payments if _key(payment) == _key(line) and payment.amount.amount ==
                   line.amount.amount and payment.pay_from <= line.executed_on <= payment.pay_until
                   and matched.paid_lines(payment)]  # fmt: skip
        if repeats:
            first = repeats[0]
            said = (f"the approved payment {first.payment_id} to that account of that amount, which covers that day, is paid "
                    f"already on {matched.paid_lines(first)[0].executed_on}, so this line may pay it a second time with no "
                    "approval of its own")  # fmt: skip
        else:
            said = "no approved payment to that account of that amount covers that day"
        reference = f" (bank reference {line.bank_reference})" if line.bank_reference else ""
        findings.append(_finding(NOT_APPROVED, "high", (line, *repeats[:1]), (
            f"the bank paid {line.amount.amount} to {whom}, account {line.account} at {line.bank_code}, on "
            f"{line.executed_on}{reference}; the line {given}, and {said}"), amount=str(line.amount.amount),
            account=line.account, repeats=repeats[0].payment_id if repeats else ""))  # fmt: skip
    payments_by_id = {payment.id: payment for payment in payments}
    lines_by_id = {line.id: line for line in lines}
    for item in result.ambiguous:
        held_payments = [payments_by_id[record] for record in item.left]
        held_lines = [lines_by_id[record] for record in item.right]
        ids = " and ".join(payment.payment_id for payment in held_payments)
        if len(held_lines) == 1:
            line = held_lines[0]
            said = (f"the bank's line of {line.amount.amount} on {line.executed_on} to account {line.account} fits "
                    f"{len(held_payments)} approved payments, {ids}, each of that amount to that account on a day its "
                    "approval covers")  # fmt: skip
        elif len(held_payments) == 1:
            payment = held_payments[0]
            said = (f"the approved payment {payment.payment_id} fits {len(held_lines)} of the bank's paid lines, on "
                    f"{' and '.join(line.executed_on for line in held_lines)}, each of its amount to its account")  # fmt: skip
        else:
            said = f"{item.why}: the approved payments {ids} and {len(held_lines)} of the bank's paid lines"
        findings.append(_finding(AMBIGUOUS, "medium", (*held_payments, *held_lines), f"{said}; the engine picks none, so "
                                 "the CA decides which pair", payments=[payment.payment_id for payment in held_payments]))  # fmt: skip

    counts = {code: sum(1 for finding in findings if finding.code == code) for code in (NOT_APPROVED, TWICE, NOT_PAID)}
    by_account = len(result.links)
    note = (
        f"{len(paired)} of {len(lines)} bank lines paired with an approved payment ({by_account} by account and amount); "
        f"{counts[NOT_APPROVED]} paid without approval; {counts[TWICE]} paid more than once; {counts[NOT_PAID]} not paid; "
        f"{len(result.ambiguous)} ambiguous"
    )
    return Matching(
        result=matched,
        groups={"links": matched.links, "ambiguities": result.ambiguous, "unmatched": result.unmatched},
        findings=tuple(findings),
        note=note,
    )
