"""One key per instrument (Engine Spec, design rules).

    Equity   NSE|EQ|INFY
    Future   NFO|FUT|NIFTY|2025-04-24
    Option   NFO|OPT|NIFTY|2025-04-24|22500|CE

For derivatives the expiry comes from the tradebook's expiry column. The trading symbol is read only
to find the underlying, strike and option type, and it must agree with that expiry: monthly
contracts are written NIFTY25APR..., weekly ones NIFTY25417... (year, month code, day). These are
NSE's own contract names; the parser agreed with NSE's expiry, strike and type on all 310,993 F&O
rows of the bhavcopy files behind the test pack.

NSE can move a live contract's expiry date without renaming it. NIFTY25SEPFUT showed 25 September
2025 on 9 July and 30 September from 20 August, when expiries moved to Tuesdays. A position held
across such a move gets two keys here, so FIFO (compute/fifo.py) pairs F&O by exchange and trading
symbol instead. A real Zerodha file will show which expiry date Console prints. See testpack/README.md.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

_MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
_WEEKLY_MONTH = {1: "1", 2: "2", 3: "3", 4: "4", 5: "5", 6: "6", 7: "7", 8: "8", 9: "9", 10: "O", 11: "N", 12: "D"}
_UNDERLYING = re.compile(r"[A-Z0-9&\-]+")
_OPTION_TAIL = re.compile(r"(\d+(?:\.\d+)?)(CE|PE)")

_DERIVATIVE_VENUE = {"NSE": "NFO", "NFO": "NFO", "BSE": "BFO", "BFO": "BFO"}
_EQUITY_VENUE = {"NSE", "BSE"}


class InstrumentKeyError(ValueError):
    """A symbol, exchange or expiry that does not give one clear instrument."""


@dataclass(frozen=True)
class DerivativeParts:
    underlying: str
    expiry: date
    kind: str  # "FUT" or "OPT"
    strike: Decimal | None
    option_type: str | None  # "CE" or "PE"


def expiry_codes(expiry: date) -> dict[str, str]:
    year = f"{expiry.year % 100:02d}"
    return {
        "monthly": f"{year}{_MONTHS[expiry.month - 1]}",
        "weekly": f"{year}{_WEEKLY_MONTH[expiry.month]}{expiry.day:02d}",
    }


def parse_derivative_symbol(symbol: str, expiry: date) -> DerivativeParts:
    text = symbol.strip().upper()
    readings: set[DerivativeParts] = set()
    for code in expiry_codes(expiry).values():
        start = text.find(code)
        while start != -1:
            underlying, tail = text[:start], text[start + len(code):]
            if start > 0 and _UNDERLYING.fullmatch(underlying):
                if tail == "FUT":
                    readings.add(DerivativeParts(underlying, expiry, "FUT", None, None))
                else:
                    match = _OPTION_TAIL.fullmatch(tail)
                    if match:
                        readings.add(
                            DerivativeParts(underlying, expiry, "OPT", Decimal(match.group(1)), match.group(2))
                        )
            start = text.find(code, start + 1)
    if not readings:
        codes = " or ".join(expiry_codes(expiry).values())
        raise InstrumentKeyError(
            f"symbol {symbol!r} does not match expiry {expiry.isoformat()} (expected {codes} after the underlying)"
        )
    if len(readings) > 1:
        raise InstrumentKeyError(f"symbol {symbol!r} can be read more than one way for expiry {expiry.isoformat()}")
    return readings.pop()


def _plain(value: Decimal) -> str:
    return format(value.normalize(), "f")


def derivative_key(exchange: str, parts: DerivativeParts) -> str:
    venue = _DERIVATIVE_VENUE.get(exchange.strip().upper())
    if venue is None:
        raise InstrumentKeyError(f"exchange {exchange!r} is not a derivatives venue this engine knows")
    base = f"{venue}|{parts.kind}|{parts.underlying}|{parts.expiry.isoformat()}"
    if parts.kind == "FUT":
        return base
    assert parts.strike is not None and parts.option_type is not None
    return f"{base}|{_plain(parts.strike)}|{parts.option_type}"


def equity_key(exchange: str, symbol: str) -> str:
    venue = exchange.strip().upper()
    if venue not in _EQUITY_VENUE:
        raise InstrumentKeyError(f"exchange {exchange!r} is not an equity venue this engine knows")
    text = symbol.strip().upper()
    if not _UNDERLYING.fullmatch(text):
        raise InstrumentKeyError(f"symbol {symbol!r} is not a plain equity symbol")
    return f"{venue}|EQ|{text}"
