"""A line of tax deducted at source, as Form 26AS gives it.

Each line is one payment or credit to the client from which a deductor deducted tax: the deductor's name and TAN,
the section the tax was deducted under, the date of payment or credit, the amount paid or credited, the tax deducted
and the TDS deposited, and the status of booking Form 26AS prints beside it. The statement's legend says what each
status means: F, final, the deductor's deposit matched its statement; U, unmatched, the deductor has not deposited the
tax or gave wrong details of the payment; P, provisional, a government deductor's statement until its Pay and
Accounts Officer verifies the payment; O, overbooked, the payment matched but the statement claims more against it
than was deposited.

The section says what was paid. Interest and dividends reach the client's bank net of the tax, so the engine compares
those lines with the bank; under the Income-tax Act, 1961 they are sections 193 (interest on securities), 194A
(interest other than on securities) and 194 (dividend), and under the Income-tax Act, 2025 the section codes Form
No. 140 lists in its Note 15 (Income-tax Rules, 2026): 1019 to 1022 for interest and 1029 for dividend, or their
references, 393(1) [Table: Sl. No. 5] for interest and 393(1) [Table: Sl. No. 7] for dividend. Any other section,
such as salary, reaches the bank net of other deductions too, so its lines are listed and not compared.

Like every record the kernel handles, a line carries its id, the id of the raw row it came from and that row's source
location.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from arth_engine.kernel.money import Money
from arth_engine.model import SourceLocation

INTEREST = "interest"
DIVIDEND = "dividend"
STATUSES = {"F": "final", "U": "unmatched", "P": "provisional", "O": "overbooked"}  # Form 26AS's status of booking
FINAL = "F"

# The Income-tax Act, 1961: section 193, interest on securities; 194, dividend; 194A, interest other than on securities.
SECTIONS = {"193": INTEREST, "194": DIVIDEND, "194A": INTEREST}
# The Income-tax Act, 2025, by Form No. 140's section codes: 1019, interest on securities; 1020, 1021 and 1022,
# interest other than on securities; 1029, dividend.
CODES = {"1019": INTEREST, "1020": INTEREST, "1021": INTEREST, "1022": INTEREST, "1029": DIVIDEND}
# ... or by its references: 393(1) [Table: Sl. No. 5 (i)], (ii) and (iii), interest, and 393(1) [Table: Sl. No. 7],
# dividend, written with or without spaces, a colon or the L of Sl.
_REFERENCE = re.compile(r"393\(1\)\[TABLE:?SL?\.?NO\.?(\d+)(?:\([IVX]+\))?(?:\.D\([AB]\))?\]")
_ITEMS = {"5": INTEREST, "7": DIVIDEND}
_PREFIX = re.compile(r"^(?:TDS-|SECTION|SEC\.?|U/S)")
_TAN = re.compile(r"[A-Z]{4}[0-9]{5}[A-Z]")


def income_kind(section: str) -> str:
    """interest or dividend for a section whose payments reach the bank net of the tax, or "" for any other."""
    text = _PREFIX.sub("", re.sub(r"\s+", "", section.upper()))
    if text in SECTIONS:
        return SECTIONS[text]
    if text in CODES:
        return CODES[text]
    found = _REFERENCE.fullmatch(text)
    return _ITEMS.get(found.group(1), "") if found else ""


def tan_problem(text: str) -> str:
    """Why a text is not a TAN, or "" when it is: four letters, five digits and a letter, as the department forms it."""
    if not _TAN.fullmatch(text):
        return f"{text!r} is not a TAN: four letters, five digits, then a letter"
    return ""


@dataclass(frozen=True)
class TdsLine:
    id: str
    raw_row_id: str
    sequence: int  # its place in its file, from 1
    deductor: str  # the deductor's name as printed
    tan: str  # the deductor's TAN, checked, upper case
    section: str  # the section or section code as printed, such as 194A or 1029
    kind: str  # interest, dividend, or "" for a section not compared with the bank
    paid_on: str  # YYYY-MM-DD: the date of payment or credit
    status: str  # the status of booking: F, U, P or O, or "" where the file gives none
    booked_on: str  # YYYY-MM-DD, the date of booking, or "" where the file gives none
    amount_paid: Money  # the amount paid or credited, in rupees
    tax_deducted: Money  # the tax deducted from it
    tds_deposited: Money | None  # the TDS deposited, where the file gives it
    remarks: str  # as printed, or ""
    source: SourceLocation

    @property
    def net(self) -> Decimal:
        """What reached the client after the tax: the amount paid or credited less the tax deducted."""
        return self.amount_paid.amount - self.tax_deducted.amount

    @property
    def final(self) -> bool:
        return self.status == FINAL

    def to_canonical(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "raw_row_id": self.raw_row_id,
            "sequence": self.sequence,
            "deductor": self.deductor,
            "tan": self.tan,
            "section": self.section,
            "kind": self.kind,
            "paid_on": self.paid_on,
            "status": self.status,
            "booked_on": self.booked_on,
            "amount_paid": self.amount_paid.to_canonical(),
            "tax_deducted": self.tax_deducted.to_canonical(),
            "tds_deposited": self.tds_deposited.to_canonical() if self.tds_deposited is not None else None,
            "remarks": self.remarks,
            "source": self.source.to_canonical(),
        }
