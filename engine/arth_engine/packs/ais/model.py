"""A sale of securities as the AIS records it.

The AIS's "Sale of securities and units of mutual fund" lists sales that depositories and the registrars of mutual
funds report: a depository reports the shares that leave a demat account at the client's instruction. The
department's handbook says the sale's value is an estimate at the best price it has, such as the day's closing
price, and the cost of acquisition an estimate first in, first out (Annual Information Statement Handbook, version
2.0, March 2022, Directorate of Income Tax (Systems)). So an AIS sale is dated the day the shares left the account,
and its values are estimates: ArthTrace pairs sales by ISIN, quantity and date, and shows the values side by side.

Like every record the kernel handles, a sale carries its id, the id of the raw row it came from and that row's
source location.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from arth_engine.kernel.money import Money
from arth_engine.model import SourceLocation

_ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]")
FUND_UNITS = "INF"  # an Indian ISIN that starts INF is a mutual fund's units


def isin_problem(text: str) -> str:
    """Why a text is not an ISIN, or "" when it is: two letters for the country, nine letters or digits, and a check
    digit that agrees with them (ISO 6166, its letters read as 10 to 35 and its digits checked by Luhn's rule)."""
    if not _ISIN.fullmatch(text):
        return f"{text!r} is not an ISIN: two letters, nine letters or digits, then a digit, such as INE002A01018"
    digits = "".join(str(int(character, 36)) for character in text[:11])
    total = 0
    for place, character in enumerate(reversed(digits)):
        digit = int(character) * (2 if place % 2 == 0 else 1)
        total += digit - 9 if digit > 9 else digit
    if (10 - total % 10) % 10 != int(text[11]):
        return f"{text!r} is not an ISIN: its last digit does not check against the eleven before it"
    return ""


@dataclass(frozen=True)
class AisSale:
    id: str
    raw_row_id: str
    sequence: int  # its place in its file, from 1
    sold_on: str  # YYYY-MM-DD: the date of sale or transfer the AIS gives
    isin: str  # checked, upper case
    security: str  # the security's name as the AIS prints it; "" where the file gives none
    security_class: str  # its class as printed, such as LES for a listed equity share; "" where the file gives none
    quantity: Decimal  # the units sold, more than zero; a fund's units may come in parts
    consideration: Money  # the sale's value as the AIS gives it, in rupees: often an estimate
    cost: Money | None  # the cost of acquisition the AIS estimates, where the file gives one
    information_code: str  # such as SFT-017, where the file gives one
    reported_by: str  # who reported the sale, such as a depository, where the file gives it
    source: SourceLocation

    @property
    def fund_units(self) -> bool:
        """Whether these are a mutual fund's units, by an ISIN that starts INF: a broker's tradebook holds them only
        when they were bought on an exchange, as an ETF's are."""
        return self.isin.startswith(FUND_UNITS)

    def to_canonical(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "raw_row_id": self.raw_row_id,
            "sequence": self.sequence,
            "sold_on": self.sold_on,
            "isin": self.isin,
            "security": self.security,
            "security_class": self.security_class,
            "quantity": self.quantity,
            "consideration": self.consideration.to_canonical(),
            "cost": self.cost.to_canonical() if self.cost is not None else None,
            "information_code": self.information_code,
            "reported_by": self.reported_by,
            "source": self.source.to_canonical(),
        }
