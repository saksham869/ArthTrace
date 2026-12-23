"""A list of dividends in a layout a CA has mapped (kernel/maps.py), such as a broker's own report or a
firm's own register, read into the same dividends as ArthTrace's schedule (dividend_schedule.py), with
the same checks (fields.py).

A map of kind foreign.dividends names the column for each of pay_date, payer, isin, country, gross and
tax_withheld, and for currency where the file prints one. Where it prints none, the map gives the one
currency every dividend in the file is paid in; a map gives one or the other, never both. One row is
one dividend with its tax beside it: a report that lists the tax on a row of its own, as some brokers'
do, is not one a map reads yet. A dividend map has no order and no balance marks.

A report in PDF has a PDF map ("form": "pdf"), which may let the payer's name wrap onto the lines below
it; no other field's column may wrap. A dividend in a PDF is cited by its page and its line on the page.

The raw rows keep every cell under the file's own titles, exactly as printed, a wrapped name with its
line breaks. The map reads each value when the rows become dividends, the payer as one line, and a
refusal names the file's own column. An empty tax cell is refused, never read as zero: a file shows 0
where no tax was withheld.
"""
from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

from arth_engine.errors import RowError
from arth_engine.kernel import maps
from arth_engine.kernel.ids import record_id
from arth_engine.model import RawRow, SourceLocation, StatementMap
from arth_engine.workflow import MapSummary

from ..model import Dividend
from . import dividend_schedule, fields

KIND = dividend_schedule.KIND
REQUIRED = ("pay_date", "payer", "isin", "country", "gross", "tax_withheld")
OPTIONAL = ("currency",)
FIELDS = "pay_date, payer, isin, country, gross and tax_withheld; currency where the file prints it"
WRAPPING = ("payer",)  # the one field a PDF map may let wrap onto the lines below


def check(statement_map: StatementMap) -> str:
    """Why a map cannot read a list of dividends, or "" when it can."""
    definition = statement_map.definition
    named = set(definition["columns"])
    unknown = named - set(REQUIRED + OPTIONAL)
    if unknown:
        return f"a dividend list has no field {', '.join(sorted(unknown))}; a map names {FIELDS}"
    missing = [field for field in REQUIRED if field not in named]
    if missing:
        return f"the map names no column for {', '.join(missing)}"
    if definition["balance_marks"] or definition["sides"]:
        return "balance_marks and sides are for bank statements; a dividend map has neither"
    if definition["order"]:
        return "order is for a statement whose lines follow one another; a dividend map has none"
    if "currency" in named and definition["currency"]:
        return "the map gives a currency and a currency column; give the column, or the one currency when the file prints none"
    if "currency" not in named and not definition["currency"]:
        return "the map needs the dividends' currency: a currency column, or the one currency they are all paid in"
    if definition["currency"] == "INR":
        return "a dividend paid in rupees is not foreign income: give the currency the dividends are paid in"
    wraps = definition.get("wraps", [])
    held = sorted(field for field, title in definition["columns"].items() if title in wraps and field not in WRAPPING)
    if held:
        return f"only the payer may wrap onto the lines below; {', '.join(held)} may not"
    return ""


class MappedDividends:
    kind = KIND

    def __init__(self, statement_map: StatementMap):
        self.statement_map = statement_map

    def detect(self, blob: bytes) -> str | None:
        try:
            maps.locate(blob, self.statement_map)
        except maps.NotThisLayout:
            return None
        return self.statement_map.layout

    def explain(self, blob: bytes) -> str:
        try:
            maps.locate(blob, self.statement_map)
        except maps.NotThisLayout as exc:
            return f"map {self.statement_map.id} v{self.statement_map.version}: {exc}"
        return f"map {self.statement_map.id} v{self.statement_map.version}: it fits"

    def parse(self, blob: bytes, layout: str, document_sha256: str, name: str) -> list[RawRow]:
        """Every dividend row exactly as printed, under the file's own titles, with its row number (and a PDF's
        page)."""
        table = maps.locate(blob, self.statement_map)
        rows = [
            RawRow(
                id=record_id("raw", document_sha256, page, number),
                kind=KIND,
                source=SourceLocation(document_sha256, page, number),
                cells=tuple(zip(table.titles, cells)),
            )
            for page, number, cells in table.records(name)
        ]
        if not rows:
            said = "the list has no dividends under its header"
            raise RowError(name, table.header_row, None, said, page=table.header_page)
        return rows

    def map(self, rows: list[RawRow], layout: str, name: str) -> list[Dividend]:
        definition = self.statement_map.definition
        at = {field: definition["header"].index(title) for field, title in definition["columns"].items()}
        return [self._dividend(row, name, at) for row in rows]

    def _dividend(self, row: RawRow, name: str, at: dict[str, int]) -> Dividend:
        definition = self.statement_map.definition
        titles = [title for title, _ in row.cells]
        cells = [value.strip() for _, value in row.cells]
        columns = {field: titles[index] for field, index in at.items()}

        def cell(field: str) -> str:
            return cells[at[field]] if field in at else ""

        def read(field: str, reader: Callable[[str], object]) -> str:
            text = cell(field)
            if not text:
                return ""  # fields.dividend refuses an empty value at its column
            try:
                value = reader(text)
            except ValueError as exc:
                raise fields.refuse(row, name, columns[field], str(exc)) from exc
            return value if isinstance(value, str) else format(value, "f")

        dates, numbers = definition["dates"], definition["numbers"]
        values = {
            "pay_date": read("pay_date", lambda text: maps.read_date(text, dates)),
            "payer": maps.one_line(cell("payer")),
            "isin": cell("isin"),
            "country": cell("country"),
            "currency": cell("currency") if "currency" in at else definition["currency"],
            "gross": read("gross", lambda text: maps.read_number(text, numbers)),
            "tax_withheld": read("tax_withheld", lambda text: maps.read_number(text, numbers)),
        }
        if "currency" not in at:
            columns["currency"] = "currency (the map's)"
        return fields.dividend(row, name, values, columns)


def summary(dividends: list[Dividend]) -> MapSummary:
    """What a map read from a list, in the file's order: each dividend, and the gross and tax by currency."""
    ordered = sorted(dividends, key=lambda dividend: (dividend.source.page or 0, dividend.source.row))
    totals: dict[str, list[Decimal]] = {}
    for dividend in ordered:
        gross, tax = totals.setdefault(dividend.gross.currency, [Decimal(0), Decimal(0)])
        totals[dividend.gross.currency] = [gross + dividend.gross.amount, tax + dividend.tax_withheld.amount]
    by_currency = [
        {"currency": currency, "gross": str(gross), "tax_withheld": str(tax),
         "count": sum(1 for dividend in ordered if dividend.gross.currency == currency)}
        for currency, (gross, tax) in sorted(totals.items())
    ]  # fmt: skip

    def text(dividend: Dividend) -> str:
        money = f"{dividend.gross.amount} {dividend.gross.currency}, tax {dividend.tax_withheld.amount}"
        where = maps.at(dividend.source.page, dividend.source.row)
        return f"{where} {dividend.pay_date}  {money:<28} {dividend.country} {dividend.isin}  {dividend.payer}"

    return MapSummary(
        lines=tuple(
            {"page": dividend.source.page, "row": dividend.source.row, "pay_date": dividend.pay_date,
             "payer": dividend.payer, "isin": dividend.isin, "country": dividend.country,
             "currency": dividend.gross.currency, "gross": str(dividend.gross.amount),
             "tax_withheld": str(dividend.tax_withheld.amount)}
            for dividend in ordered
        ),
        text=tuple(text(dividend) for dividend in ordered),
        facts={"totals": by_currency},
        said="; ".join(f"{item['currency']}: gross {item['gross']}, tax withheld {item['tax_withheld']}" for item in by_currency),
    )
