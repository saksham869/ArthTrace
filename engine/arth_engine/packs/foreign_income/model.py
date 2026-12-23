"""A dividend paid abroad: one line of the dividend schedule.

Like every record the kernel handles, it carries its id, the id of the raw row it came from and that
row's source location. Its amounts are Money, in the currency the dividend was paid in.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from arth_engine.kernel.money import Money
from arth_engine.model import SourceLocation


@dataclass(frozen=True)
class Dividend:
    id: str
    raw_row_id: str
    pay_date: str  # YYYY-MM-DD
    payer: str
    isin: str
    country: str  # the source country, ISO 3166 two-letter code, as Schedule FSI groups income
    gross: Money
    tax_withheld: Money  # in the same currency, as the statement shows it
    source: SourceLocation
    # A report that lists the tax on a row of its own: that row, paired with this dividend by date, ISIN and currency
    tax_raw_row_id: str | None = None
    tax_source: SourceLocation | None = None

    def to_canonical(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "raw_row_id": self.raw_row_id,
            "pay_date": self.pay_date,
            "payer": self.payer,
            "isin": self.isin,
            "country": self.country,
            "gross": self.gross.to_canonical(),
            "tax_withheld": self.tax_withheld.to_canonical(),
            "source": self.source.to_canonical(),
            # only where a row of its own gave the tax, so the runs before keep their bytes
            **({} if self.tax_source is None else {
                "tax_raw_row_id": self.tax_raw_row_id,
                "tax_source": self.tax_source.to_canonical(),
            }),
        }  # fmt: skip
