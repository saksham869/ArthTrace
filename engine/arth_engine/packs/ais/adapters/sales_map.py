"""The AIS's own download of a client's sales of securities, in a layout a CA has mapped (kernel/maps.py), read into
the same sales as ArthTrace's template (sales.py), with the same checks.

The department publishes no layout for its downloads, so ArthTrace ships none: a firm's CA maps the AIS's download
of "Sale of securities and units of mutual fund" once, on a real file, and every case after reads by that map. A
map of kind ais.sale_of_securities names the column for each of sold_on, isin, quantity and sale_consideration, and
for security, security_class, cost_of_acquisition, information_code and reported_by where the file prints them. The
AIS gives rupees, so the map gives INR as its currency, or none. A list of sales has no order, no balance marks, no
sides and no markers; on a PDF, only the security's name and who reported it may wrap onto the lines below.

The raw rows keep every cell under the file's own titles, exactly as printed. The map reads each value when the rows
become sales, and a refusal names the file's own column.
"""
from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

from arth_engine.errors import RowError
from arth_engine.kernel import maps
from arth_engine.kernel.ids import record_id
from arth_engine.model import RawRow, SourceLocation, StatementMap
from arth_engine.workflow import MapSummary

from ..model import AisSale
from . import sales

KIND = sales.KIND
REQUIRED = ("sold_on", "isin", "quantity", "sale_consideration")
OPTIONAL = ("security", "security_class", "cost_of_acquisition", "information_code", "reported_by")
FIELDS = (
    "sold_on, isin, quantity and sale_consideration; security, security_class, cost_of_acquisition, information_code "
    "and reported_by where the file prints them"
)
TEXTS = ("isin", "security", "security_class", "information_code", "reported_by")
NUMBERS = ("quantity", "sale_consideration", "cost_of_acquisition")
WRAPPING = ("security", "reported_by")


def check(statement_map: StatementMap) -> str:
    """Why a map cannot read the AIS's sales of securities, or "" when it can."""
    definition = statement_map.definition
    named = set(definition["columns"])
    unknown = named - set(REQUIRED + OPTIONAL)
    if unknown:
        return f"an AIS sale has no field {', '.join(sorted(unknown))}; a map names {FIELDS}"
    missing = [field for field in REQUIRED if field not in named]
    if missing:
        return f"the map names no column for {', '.join(missing)}"
    if definition["order"]:
        return "order is for a statement whose lines follow one another; a map of AIS sales has none"
    if definition["balance_marks"] or definition["sides"]:
        return "balance_marks and sides are for bank statements; a map of AIS sales has neither"
    if definition.get("types"):
        return "types are for a column of markers; a map of AIS sales has none"
    if definition.get("tax_sign"):
        return "tax_sign is for a dividend report; a map of AIS sales has none"
    if definition["currency"] not in ("", sales.CURRENCY):
        return f"the AIS gives rupees: a map of AIS sales gives {sales.CURRENCY} as its currency, or none"
    wraps = definition.get("wraps", [])
    held = sorted(field for field, title in definition["columns"].items() if title in wraps and field not in WRAPPING)
    if held:
        return f"only the security's name and who reported the sale may wrap onto the lines below; {', '.join(held)} may not"
    return ""


class MappedAisSales:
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
        """Every sale exactly as printed, under the file's own titles, with its row (and a PDF's page)."""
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
            raise RowError(name, table.header_row, None, "the file lists no sales under its header", page=table.header_page)
        return rows

    def map(self, rows: list[RawRow], layout: str, name: str) -> list[AisSale]:
        definition = self.statement_map.definition
        at = {field: definition["header"].index(title) for field, title in definition["columns"].items()}
        columns = {field: rows[0].cells[index][0] for field, index in at.items()} if rows else {}
        return sales.sales_of(rows, lambda row, sequence: self._sale(row, name, sequence, at, columns))

    def _sale(self, row: RawRow, name: str, sequence: int, at: dict[str, int], columns: dict[str, str]) -> AisSale:
        definition = self.statement_map.definition
        cells = [value.strip() for _, value in row.cells]

        def cell(field: str) -> str:
            return cells[at[field]] if field in at else ""

        def read(field: str, reader: Callable[[str], object]) -> str:
            text = cell(field)
            if not text:
                return ""  # sales.sale refuses an empty date, ISIN, quantity or value, and keeps an empty cost
            try:
                value = reader(text)
            except ValueError as exc:
                raise RowError(name, row.source.row, columns[field], str(exc), page=row.source.page) from exc
            return value if isinstance(value, str) else format(value, "f")

        values = {field: maps.one_line(cell(field)) for field in TEXTS}
        values["sold_on"] = read("sold_on", lambda text: maps.read_date(text, definition["dates"]))
        for field in NUMBERS:
            values[field] = read(field, lambda text: maps.read_number(text, definition["numbers"]))
        return sales.sale(row, name, sequence, values, columns)


def summary(found: list[AisSale]) -> MapSummary:
    """What a map read from the AIS's download, in the file's order: each sale, how many securities and how many of
    them a mutual fund's units, the days they cover and what the AIS says they sold for."""
    ordered = sorted(found, key=lambda item: (item.source.page or 0, item.source.row))
    total = sum((item.consideration.amount for item in ordered), Decimal("0.00"))
    funds = [item for item in ordered if item.fund_units]
    isins = sorted({item.isin for item in ordered})
    days = sorted(item.sold_on for item in ordered)
    said = (f"{len(ordered)} {'sale' if len(ordered) == 1 else 'sales'} of {len(isins)} "
            f"{'security' if len(isins) == 1 else 'securities'} from {days[0]} to {days[-1]}, for {total} in rupees "
            "as the AIS values them")  # fmt: skip
    if funds:
        said += ("; it sells a mutual fund's units" if len(ordered) == 1
                 else f"; {len(funds)} of them {'sells' if len(funds) == 1 else 'sell'} a mutual fund's units")

    def text(item: AisSale) -> str:
        where = maps.at(item.source.page, item.source.row)
        named = f"  {item.security}" if item.security else ""
        return f"{where} {item.sold_on}  {item.isin}  {item.quantity:>12}  {item.consideration.amount:>14} INR{named}"

    return MapSummary(
        lines=tuple(
            {"page": item.source.page, "row": item.source.row, "sold_on": item.sold_on, "isin": item.isin,
             "security": item.security, "security_class": item.security_class, "quantity": str(item.quantity),
             "sale_consideration": str(item.consideration.amount),
             "cost_of_acquisition": str(item.cost.amount) if item.cost is not None else "",
             "information_code": item.information_code, "reported_by": item.reported_by, "fund_units": item.fund_units}
            for item in ordered
        ),
        text=tuple(text(item) for item in ordered),
        facts={"sales": len(ordered), "securities": len(isins), "fund_units": len(funds), "first": days[0],
               "last": days[-1], "consideration": str(total)},
        said=said,
    )  # fmt: skip
