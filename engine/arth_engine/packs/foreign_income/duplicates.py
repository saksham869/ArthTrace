"""FSI-DUP: the same dividend given more than once. Raises E4, the duplicate exception.

Two dividends are the same payment when they share ISIN, payment date, currency and gross amount.
The same dividend can reach a case twice: in the dividend schedule and in a statement PDF, or in a
statement and its unlocked copy. Across files it is counted once: the file that lists it most often
is counted (on a tie, the file the case gives first), and its copies in other files are set aside.
The CA sees every copy and which one counts (Engine Spec, E4). If the copies disagree on the source
country or the tax withheld, the finding is raised as high severity, because then the files tell
different stories about one payment.

Inside one file, two identical lines can be two real payments, such as two holdings paid the same
amount on the same day. Both stay counted, and the finding asks the CA to confirm.

A CA decides each finding. Rejecting it reverses the treatment: copies across files all count, and
lines repeated inside one file count once (detail "excluded_if_rejected", read by model.set_aside).
"""
from __future__ import annotations

from decimal import Decimal

from arth_engine.kernel.ids import finding_id
from arth_engine.model import Finding

from .model import Dividend

ID = "FSI-DUP"
VERSION = "0.1.0"
CODE = "E4"


def run(dividends: tuple[Dividend, ...]) -> list[Finding]:
    order: dict[str, int] = {}  # the files, in the order the case gives them
    for dividend in dividends:
        order.setdefault(dividend.source.document_sha256, len(order))
    groups: dict[tuple[str, str, str, Decimal], list[Dividend]] = {}
    for dividend in dividends:
        key = (dividend.isin, dividend.pay_date, dividend.gross.currency, dividend.gross.amount)
        groups.setdefault(key, []).append(dividend)

    findings: list[Finding] = []
    for key in sorted(groups):
        copies = sorted(groups[key], key=lambda d: (order[d.source.document_sha256], d.source.page or 0, d.source.row))
        if len(copies) < 2:
            continue
        by_file: dict[str, list[Dividend]] = {}
        for copy in copies:
            by_file.setdefault(copy.source.document_sha256, []).append(copy)
        if len(by_file) == 1:
            counted, excluded = copies, []
            what = (
                f"the same dividend {len(copies)} times in one file; "
                "all counted until a CA confirms they are separate payments"
            )
        else:
            kept = max(by_file, key=lambda sha: (len(by_file[sha]), -order[sha]))
            counted = by_file[kept]
            excluded = [copy for copy in copies if copy.source.document_sha256 != kept]
            times = "once" if len(counted) == 1 else f"{len(counted)} times, as the file listing it most often has it"
            what = f"the same dividend in {len(by_file)} files; counted {times}"
        agree = len({(copy.country, copy.tax_withheld) for copy in copies}) == 1
        if not agree:
            what += "; the copies disagree on the source country or the tax withheld"
        record_ids = tuple(copy.id for copy in copies)
        findings.append(
            Finding(
                id=finding_id(ID, VERSION, CODE, record_ids),
                check_id=ID,
                check_version=VERSION,
                code=CODE,
                severity="medium" if agree else "high",
                record_ids=record_ids,
                detail={
                    "what": what,
                    "isin": key[0],
                    "pay_date": key[1],
                    "currency": key[2],
                    "gross": str(key[3]),
                    "copies": [
                        {"record": copy.id, "document_sha256": copy.source.document_sha256,
                         "page": copy.source.page, "row": copy.source.row}
                        for copy in copies
                    ],
                    "counted": [copy.id for copy in counted],
                    "excluded": [copy.id for copy in excluded],
                    "excluded_if_rejected": [] if excluded else [copy.id for copy in copies[1:]],
                },  # fmt: skip
            )
        )
    return findings
