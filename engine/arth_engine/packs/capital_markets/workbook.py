"""working_paper.xlsx: the CA's working paper (Engine Spec, outputs).

Every schedule figure is a live formula over the record tabs, using only SUM, SUMIFS, IF and ROUND,
and every record row carries its record ID and its source file and row. CAs review in Excel, so a
partner can follow any total down to the line of the broker's file it came from without ArthTrace.

The same run always gives the same bytes: no clock, fixed document properties, fixed zip times.
write() returns the checkpoints: each schedule cell with the engine's value it must recalculate to.
"""
from __future__ import annotations

import io
import re
import zipfile
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from arth_engine.kernel.ids import short
from arth_engine.model import RunResult
from arth_engine.version import CODE_DIGEST, ENGINE_VERSION

from .compute.fifo import DELIVERY, FO, INTRADAY

FONT = "Arial"
MONEY = "#,##0.00;-#,##0.00;0.00"
PRICE = "#,##0.00####"
WHOLE = "#,##0"
DAY = "dd-mmm-yyyy"
FIXED_TIME = datetime(2000, 1, 1)
HEADER_FILL = PatternFill("solid", fgColor="E7E6E6")

Checkpoint = tuple[str, str, Decimal]  # sheet, cell, the engine's value


def _day(text: str | None) -> date | None:
    return date.fromisoformat(text) if text else None


class _Sheet:
    """A tab written row by row, in Arial, with a bold grey header row for tables."""

    def __init__(self, workbook: Workbook, title: str, widths: dict[str, int] | None = None):
        self.ws = workbook.create_sheet(title)
        self.title = title
        for column, width in (widths or {}).items():
            self.ws.column_dimensions[column].width = width
        # Printed or saved as PDF, each tab fits the page width.
        self.ws.sheet_properties.pageSetUpPr.fitToPage = True
        self.ws.page_setup.fitToWidth = 1
        self.ws.page_setup.fitToHeight = 0
        self.ws.page_setup.orientation = "landscape"

    def row(self, values: list, *, bold: bool = False, header: bool = False, formats: dict[int, str] | None = None) -> int:
        self.ws.append(values)
        number = self.ws.max_row
        for index, cell in enumerate(self.ws[number], start=1):
            cell.font = Font(name=FONT, size=10, bold=bold or header)
            if header:
                cell.fill = HEADER_FILL
                cell.alignment = Alignment(wrap_text=True, vertical="top")
            if formats and index in formats:
                cell.number_format = formats[index]
        return number

    def blank(self) -> None:
        self.row([])


def _ref(sheet: str, column: str, row: int) -> str:
    return f"'{sheet}'!{column}{row}" if " " in sheet else f"{sheet}!{column}{row}"


def _contract(match) -> str:
    return f"{match.group}|{match.buy.date}" if match.bucket == INTRADAY else match.group


def write(
    result: RunResult, firm_ref: str, case_ref: str, tax_year: str, path: Path, decisions: tuple = ()
) -> list[Checkpoint]:
    assert result.computed is not None
    pnl = result.computed
    totals = pnl.totals
    checkpoints: list[Checkpoint] = []
    names = {document.sha256: document.name for document in result.documents}
    excluded = result.excluded_record_ids
    # Rows join on the first 12 characters of an ID, so those must be unique in this run.
    shown = [short(trade.id) for trade in result.records] + [short(match.id) for match in pnl.matches]
    if len(set(shown)) != len(shown):
        raise ValueError("two records share the first 12 characters of their IDs; the workbook cannot join them")

    workbook = Workbook()
    workbook.remove(workbook.active)
    cover = _Sheet(workbook, "Cover", {"A": 26, "B": 90})
    bp = _Sheet(workbook, "BP", {"A": 46, "B": 26, "C": 26})
    cg = _Sheet(workbook, "CG", {get_column_letter(i): w for i, w in enumerate([18, 38, 10, 13, 13, 9, 8, 16, 16, 18, 16], 1)})
    os_ = _Sheet(workbook, "OS", {"A": 100})
    exceptions = _Sheet(workbook, "Exceptions", {"A": 7, "B": 9, "C": 60, "D": 44, "E": 30, "F": 10})
    matches = _Sheet(workbook, "Matches", {get_column_letter(i): w for i, w in enumerate(
        [18, 16, 30, 40, 9, 18, 13, 13, 18, 13, 13, 14, 9, 18, 40, 9, 7, 16, 16], 1)})
    closing = _Sheet(workbook, "Closing trades", {"A": 16, "B": 18, "C": 16, "D": 16})
    contracts = _Sheet(workbook, "Contracts", {"A": 16, "B": 44, "C": 16, "D": 16})
    trades = _Sheet(workbook, "Trades", {get_column_letter(i): w for i, w in enumerate(
        [18, 28, 6, 6, 12, 18, 12, 10, 24, 40, 8, 6, 10, 14, 12, 16], 1)})
    notes = _Sheet(workbook, "Contract notes", {"A": 100})
    ledger = _Sheet(workbook, "Ledger", {"A": 100})
    ais = _Sheet(workbook, "AIS", {"A": 100})
    sources = _Sheet(workbook, "Sources", {"A": 26, "B": 70, "C": 26, "D": 26})

    # Trades: every row read from the files, with where it came from.
    trades.row(["Record ID", "Source file", "Page", "Row", "Trade ID", "Order ID", "Date", "Time", "Symbol",
                "Instrument key", "Segment", "Side", "Quantity", "Price", "Expiry", "Counted"], header=True)
    for trade in sorted(result.records, key=lambda t: (t.source.document_sha256, t.source.page or 0, t.source.row)):
        trades.row(
            [short(trade.id), names.get(trade.source.document_sha256, ""), trade.source.page, trade.source.row,
             trade.trade_id, trade.order_id, _day(trade.trade_date), trade.trade_time[11:19], trade.symbol,
             trade.instrument_key, trade.segment, trade.side, trade.quantity, trade.price, _day(trade.expiry_date),
             "set aside (E4)" if trade.id in excluded else "yes"],
            formats={7: DAY, 13: WHOLE, 14: PRICE, 15: DAY},
        )
    trades.ws.freeze_panes = "A2"

    # Matches: every closed quantity, first in, first out, with its P&L as a formula.
    matches.row(["Match ID", "Bucket", "Group", "Instrument key", "Quantity", "Buy trade", "Buy date", "Buy price",
                 "Sell trade", "Sell date", "Sell price", "P&L", "Opened by", "Closing trade", "Contract",
                 "Holding days", "Term", "Sale value", "Cost"], header=True)
    order = sorted(pnl.matches, key=lambda m: (m.bucket, m.sell.date, m.buy.date, m.id))
    match_row: dict[str, int] = {}
    for match in order:
        r = matches.ws.max_row + 1
        match_row[match.id] = r
        matches.row(
            [short(match.id), match.bucket, match.group, match.instrument_key, match.quantity,
             short(match.buy.trade), _day(match.buy.date), match.buy.price,
             short(match.sell.trade), _day(match.sell.date), match.sell.price,
             f"=(K{r}-H{r})*E{r}", match.opened_by, short(match.closing_trade), _contract(match),
             match.holding_days, match.term, f"=K{r}*E{r}", f"=H{r}*E{r}"],
            formats={5: WHOLE, 7: DAY, 8: PRICE, 10: DAY, 11: PRICE, 12: MONEY, 16: WHOLE, 18: MONEY, 19: MONEY},
        )
    matches.ws.freeze_panes = "A2"

    # Closing trades and contracts: the two turnover bases, each an absolute value over the matches.
    closing.row(["Bucket", "Closing trade", "P&L", "Absolute"], header=True)
    contracts.row(["Bucket", "Contract", "Net P&L", "Absolute"], header=True)
    for bucket in (FO, INTRADAY):
        chosen = [m for m in pnl.matches if m.bucket == bucket]
        for trade_id in sorted({short(m.closing_trade) for m in chosen}):
            r = closing.ws.max_row + 1
            closing.row([bucket, trade_id, f"=SUMIFS(Matches!$L:$L,Matches!$N:$N,B{r},Matches!$B:$B,A{r})",
                         f"=IF(C{r}<0,-C{r},C{r})"], formats={3: MONEY, 4: MONEY})
        for contract in sorted({_contract(m) for m in chosen}):
            r = contracts.ws.max_row + 1
            contracts.row([bucket, contract, f"=SUMIFS(Matches!$L:$L,Matches!$O:$O,B{r},Matches!$B:$B,A{r})",
                           f"=IF(C{r}<0,-C{r},C{r})"], formats={3: MONEY, 4: MONEY})

    # BP: business income, before charges.
    awaiting = [rule["id"] for rule in pnl.rules if not rule.get("ca_confirmed")]
    awaiting_note = f"Awaiting CA confirmation: rules {', '.join(awaiting)} have not been confirmed by a CA." if awaiting else ""
    bp.row(["Schedule BP: business income from trading, before charges"], bold=True)
    bp.row([awaiting_note])
    bp.row(["Line", "Non-speculative: F&O", "Speculative: same-day equity"], header=True)
    lines = [
        ("Turnover, trade basis", "turnover_trade_basis",
         "=ROUND(SUMIFS('Closing trades'!$D:$D,'Closing trades'!$A:$A,\"{b}\"),2)"),
        ("Turnover, contract basis", "turnover_contract_basis",
         "=ROUND(SUMIFS(Contracts!$D:$D,Contracts!$A:$A,\"{b}\"),2)"),
        ("Gross profit or loss", "realised_pnl", "=ROUND(SUMIFS(Matches!$L:$L,Matches!$B:$B,\"{b}\"),2)"),
    ]
    for label, key, formula in lines:
        r = bp.row([label, formula.format(b=FO), formula.format(b=INTRADAY)], formats={2: MONEY, 3: MONEY})
        checkpoints += [("BP", f"B{r}", totals[FO][key]), ("BP", f"C{r}", totals[INTRADAY][key])]
    gross = bp.ws.max_row
    charges = bp.row(["Charges (from the contract notes; none supplied yet)", 0, 0], formats={2: MONEY, 3: MONEY})
    r = bp.row(["Net profit or loss", f"=B{gross}-B{charges}", f"=C{gross}-C{charges}"], bold=True, formats={2: MONEY, 3: MONEY})
    checkpoints += [("BP", f"B{r}", totals[FO]["realised_pnl"]), ("BP", f"C{r}", totals[INTRADAY]["realised_pnl"])]
    bp.blank()
    for line in (
        "Turnover follows the ICAI Guidance Note on Tax Audit (2022 revision): the absolute sum of profits and losses, with no option premium.",
        "Trade basis: each closing trade's P&L made positive, then added. Contract basis: each contract netted first. The CA firm picks one.",
        "Charges come from the contract notes. Until they are supplied, every figure here is before charges.",
    ):
        bp.row([line])

    # CG: one row per delivery sale, each pointing at its match.
    cg.row(["Schedule CG: listed equity shares, before expenses"], bold=True)
    cg.row([awaiting_note])
    cg.row(["Match ID", "Instrument", "Quantity", "Bought", "Sold", "Holding days", "Term", "Sale value", "Cost",
            "Expenses", "Gain"], header=True)
    first = cg.ws.max_row + 1
    for match in [m for m in order if m.bucket == DELIVERY]:
        m = match_row[match.id]
        r = cg.ws.max_row + 1
        cg.row([f"=Matches!A{m}", f"=Matches!D{m}", f"=Matches!E{m}", f"=Matches!G{m}", f"=Matches!J{m}",
                f"=E{r}-D{r}", f"=Matches!Q{m}", f"=Matches!R{m}", f"=Matches!S{m}", 0, f"=H{r}-I{r}-J{r}"],
               formats={3: WHOLE, 4: DAY, 5: DAY, 6: WHOLE, 8: MONEY, 9: MONEY, 10: MONEY, 11: MONEY})
    last = max(cg.ws.max_row, first)
    cg.blank()
    delivery = totals[DELIVERY]
    for label, key, formula in (
        ("Sale value", "sale_value", f"=ROUND(SUM(H{first}:H{last}),2)"),
        ("Cost", "cost", f"=ROUND(SUM(I{first}:I{last}),2)"),
        ("Short-term gain", "short_term_gain", f"=ROUND(SUMIFS(K{first}:K{last},G{first}:G{last},\"short\"),2)"),
        ("Long-term gain", "long_term_gain", f"=ROUND(SUMIFS(K{first}:K{last},G{first}:G{last},\"long\"),2)"),
    ):
        r = cg.row(["", "", "", "", "", "", "", "", "", label, formula], bold=True, formats={11: MONEY})
        checkpoints.append(("CG", f"K{r}", delivery[key]))
    cg.blank()
    cg.row(["Long term means held more than 12 months, trade date to trade date. Expenses come from the contract notes; none supplied yet."])
    if pnl.unmatched_sales:
        cg.row([f"{len(pnl.unmatched_sales)} sale(s) had no purchase in these files, such as shares bought in an earlier year: their cost is needed (see Exceptions)."])

    # OS: nothing to show until a dividend source arrives.
    os_.row(["Schedule OS: dividends"], bold=True)
    os_.blank()
    os_.row(["No dividend source was supplied for this run. Dividends come from the Tax P&L or the AIS."])

    # Exceptions: every finding, open until the CA decides.
    decided = {decision.exception_id: decision.decision for decision in decisions}
    exceptions.row(["Code", "Severity", "What", "Where", "Record IDs", "Status"], header=True)
    for finding in result.findings:
        detail = finding.detail
        if "rows" in detail:
            where = "rows " + ", ".join(str(row) for row in detail["rows"])
        else:
            where = f"{detail.get('instrument_key', '')} {detail.get('side', '')} {detail.get('quantity', '')}".strip()
        status = decided.get(finding.id, "open")
        exceptions.row([finding.code, finding.severity, detail.get("what", ""), where,
                        ", ".join(short(record) for record in finding.record_ids), status])
    for sale in pnl.unmatched_sales:
        exceptions.row(["", "", "sale with no purchase in these files; cost needed",
                        f"{sale.instrument_key} {sale.quantity} on {sale.date}", short(sale.trade), "open"])
    if exceptions.ws.max_row == 1:
        exceptions.row(["", "", "No exceptions in this run.", "", "", ""])

    notes.row(["No contract notes were supplied for this run."])
    ledger.row(["No funds ledger was supplied for this run."])
    ais.row(["No AIS was supplied for this run."])

    # Sources: the files, the rules and the engine.
    sources.row(["Source file", "SHA-256", "Kind", "Layout"], header=True)
    for document in result.documents:
        sources.row([document.name, document.sha256, document.kind, document.layout])
    sources.blank()
    sources.row(["Rule", "Parameters SHA-256", "Version", ""], header=True)
    for rule in pnl.rules:
        sources.row([rule["id"], rule["params_sha256"], rule["version"], ""])
    sources.blank()
    sources.row(["Engine", f"ArthTrace engine {ENGINE_VERSION}, code {CODE_DIGEST}"])
    sources.row(["Manifest hash", result.manifest_sha256])

    # Cover.
    cover.row(["ArthTrace working paper"], bold=True)
    cover.blank()
    for label, value in (
        ("Firm", firm_ref),
        ("Client reference", case_ref),
        ("Tax year", tax_year),
        ("Workflow", f"{result.manifest['pack']['id']} {result.manifest['pack']['version']}"),
        ("Engine", f"ArthTrace engine {ENGINE_VERSION} (code {short(CODE_DIGEST)})"),
        ("Manifest hash", result.manifest_sha256),
        ("Status", "Draft for CA review. Figures are before charges until contract notes are supplied."
                   + (" Awaiting CA confirmation of the treatment rules." if awaiting else "")),
        ("How to check", "Every figure on BP and CG is a formula over Matches; every match names its two trades; every trade names its file and row."),
    ):
        cover.row([label, value])
        cover.ws.cell(cover.ws.max_row, 1).font = Font(name=FONT, size=10, bold=True)
        cover.ws.cell(cover.ws.max_row, 2).alignment = Alignment(wrap_text=True, vertical="top")

    workbook.properties.creator = "ArthTrace"
    workbook.properties.created = FIXED_TIME
    workbook.properties.modified = FIXED_TIME
    buffer = io.BytesIO()
    workbook.save(buffer)
    path.write_bytes(_steady(buffer.getvalue()))
    return checkpoints


_TIMES = re.compile(rb"(<dcterms:(?:created|modified)[^>]*>)[^<]*(</dcterms:(?:created|modified)>)")


def _steady(blob: bytes) -> bytes:
    """Rewrite the zip with fixed entry times and fixed document times, so equal runs give equal bytes."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(blob)) as source, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "docProps/core.xml":
                data = _TIMES.sub(rb"\g<1>2000-01-01T00:00:00Z\g<2>", data)
            info = zipfile.ZipInfo(item.filename, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            target.writestr(info, data)
    return out.getvalue()
