"""working_paper.xlsx for the AIS's sales against the tradebooks: every sale the department records, and where it is.

The AIS tab lists every sale the AIS records: its date, ISIN, quantity and the values the AIS gives, its status, the
delivery sale it was found as, and that sale's value and the difference as formulas over Trades. The Trades tab lists
every delivery sale the tradebooks show, per ISIN and day, with its status, the trades it is made of and the AIS's
value as a formula over AIS. The Summary tab counts and adds up both sides by status, every figure a formula over the
other tabs. Every line names its file and its row, so a CA can follow any figure to both files without ArthTrace.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from arth_engine.export.xlsx import (
    DAY,
    FONT,
    MONEY,
    PRICE,
    Checkpoint,
    Sheet,
    holder_rows,
    map_rows,
    new_workbook,
    place_text,
    save,
)
from arth_engine.kernel import holders
from arth_engine.kernel.ids import short
from arth_engine.kernel.rules import confirmed_text
from arth_engine.model import CaseInput, RunResult
from arth_engine.version import CODE_DIGEST, ENGINE_VERSION

from ..capital_markets.model import Trade
from .ais_totals import AisTradesTotals
from .ais_trades import DAYS, DeliverySale

AIS_COLUMNS = (
    ("No.", 6), ("Record", 16), ("Sold on", 13), ("ISIN", 15), ("Security", 30), ("Class", 8), ("Quantity", 12),
    ("Value (AIS)", 15), ("Cost (AIS)", 15), ("Information code", 14), ("Reported by", 22), ("Fund units", 9),
    ("Status", 16), ("Found as", 16), ("Trades' value", 15), ("Difference", 14), ("Source file", 26), ("Source row", 8),
)  # fmt: skip
TRADE_COLUMNS = (
    ("No.", 6), ("Record", 16), ("Sold on", 13), ("ISIN", 15), ("Symbol", 14), ("Quantity", 10), ("Value", 15),
    ("Trades", 34), ("Status", 16), ("Found as", 16), ("Value (AIS)", 15), ("Source file", 26), ("Source rows", 14),
)  # fmt: skip
AIS_WORDS = {
    "found": "found in the tradebooks", "not in the files": "not in any file of the case (E33)",
    "ambiguous": "that could pair more than one way (E16)",
}  # fmt: skip
TRADE_WORDS = {
    "found": "found in the AIS", "not in the AIS": "not in the AIS (E34)",
    "ambiguous": "that could pair more than one way (E16)", "no ISIN": "with no ISIN in the tradebook, so not compared",
}  # fmt: skip


def _columns(columns: tuple[tuple[str, int], ...]) -> dict[str, int]:
    return {get_column_letter(index): width for index, (_, width) in enumerate(columns, 1)}


def write(result: RunResult, case: CaseInput, path: Path) -> list[Checkpoint]:
    recon: AisTradesTotals = result.computed
    matched = recon.matched
    totals = recon.totals["ais"]
    checkpoints: list[Checkpoint] = []
    names = {document.sha256: document.name for document in result.documents}
    trades = {record.id: record for record in result.records if isinstance(record, Trade)}

    workbook = new_workbook()
    cover = Sheet(workbook, "Cover", {"A": 26, "B": 90})
    summary = Sheet(workbook, "Summary", {"A": 62, "B": 10, "C": 16})
    ais = Sheet(workbook, "AIS", _columns(AIS_COLUMNS))
    sold = Sheet(workbook, "Trades", _columns(TRADE_COLUMNS))
    exceptions = Sheet(workbook, "Exceptions", {"A": 7, "B": 9, "C": 70, "D": 60, "E": 30, "F": 10})
    sources = Sheet(workbook, "Sources", {"A": 26, "B": 70, "C": 26, "D": 34})

    def span(sheet: str, column: str, rows: tuple[int, int]) -> str:
        return f"{sheet}!${column}${rows[0]}:${column}${rows[1]}"

    ais_count = len(matched.ais)
    trade_count = len(matched.sales)
    ais_rows = (2, max(ais_count + 1, 2))
    trade_rows = (2, max(trade_count + 1, 2))
    ais_record, ais_value, ais_found_as = (span("AIS", column, ais_rows) for column in ("B", "H", "N"))
    trade_record, trade_value = span("Trades", "B", trade_rows), span("Trades", "G", trade_rows)

    # AIS: every sale the AIS records, with what it was found as and the difference, as formulas over Trades.
    ais.row([title for title, _ in AIS_COLUMNS], header=True)
    for number, sale in enumerate(matched.ais, start=1):
        r = ais.ws.max_row + 1
        partner = matched.partner_of(sale.id)
        ais.row(
            [number, short(sale.id), date.fromisoformat(sale.sold_on), sale.isin, sale.security or None,
             sale.security_class or None, sale.quantity, sale.consideration.amount,
             sale.cost.amount if sale.cost is not None else None, sale.information_code or None, sale.reported_by or None,
             "yes" if sale.fund_units else "no", matched.status(sale.id),
             short(partner.id) if isinstance(partner, DeliverySale) else None,
             f"=SUMIFS({trade_value},{trade_record},N{r})", f'=IF(M{r}="found",H{r}-O{r},0)',
             names.get(sale.source.document_sha256, ""), sale.source.row],
            formats={3: DAY, 8: MONEY, 9: MONEY, 15: MONEY, 16: MONEY},
        )  # fmt: skip
        checkpoints.append(("AIS", f"P{r}", matched.difference(sale)))

    # Trades: every delivery sale, with the AIS's value as a formula over AIS.
    sold.row([title for title, _ in TRADE_COLUMNS], header=True)
    for number, sale in enumerate(matched.sales, start=1):
        r = sold.ws.max_row + 1
        partner = matched.partner_of(sale.id)
        legs = [trades[trade] for trade in sale.trades if trade in trades]
        files = sorted({names.get(leg.source.document_sha256, "") for leg in legs})
        sold.row(
            [number, short(sale.id), date.fromisoformat(sale.sold_on), sale.isin or None, sale.symbol, sale.quantity,
             sale.value, ", ".join(leg.trade_id for leg in legs), matched.status(sale.id),
             short(partner.id) if partner is not None and not isinstance(partner, DeliverySale) else None,
             f"=SUMIFS({ais_value},{ais_found_as},B{r})", "; ".join(files), ", ".join(str(leg.source.row) for leg in legs)],
            formats={3: DAY, 7: PRICE, 11: MONEY},
        )  # fmt: skip
        found_ais = next((item for item in matched.ais if matched.partner_of(item.id) == sale), None)
        checkpoints.append(("Trades", f"K{r}", found_ais.consideration.amount if found_ais else Decimal("0.00")))
    states, trade_states = span("AIS", "M", ais_rows), span("Trades", "I", trade_rows)

    # Summary: both sides by status, then the sales found on both, every figure a formula over AIS and Trades.
    summary.row(["What the AIS says was sold", "Count", "Value (AIS)"], header=True)
    r = summary.row(["Sales the AIS records", f"=COUNTA({ais_record})", f"=SUM({ais_value})"], bold=True, formats={3: MONEY})
    checkpoints.append(("Summary", f"C{r}", totals["ais"]["sales"]["consideration"]))
    for status, words in AIS_WORDS.items():
        r = summary.row([f"  {words}", f'=COUNTIFS({states},"{status}")', f'=SUMIFS({ais_value},{states},"{status}")'],
                        formats={3: MONEY})  # fmt: skip
        checkpoints.append(("Summary", f"C{r}", totals["ais"][status]["consideration"]))
    funds = span("AIS", "L", ais_rows)
    r = summary.row(["  of them, sales of a mutual fund's units (an ISIN that starts INF)", f'=COUNTIFS({funds},"yes")',
                     f'=SUMIFS({ais_value},{funds},"yes")'], formats={3: MONEY})  # fmt: skip
    checkpoints.append(("Summary", f"C{r}", totals["ais"]["fund_units"]["consideration"]))
    summary.blank()

    summary.row(["Delivery sales in the tradebooks", "Count", "Value"], header=True)
    r = summary.row(["Delivery sales, per ISIN and day, at the prices sold", f"=COUNTA({trade_record})",
                     f"=SUM({trade_value})"], bold=True, formats={3: MONEY})  # fmt: skip
    checkpoints.append(("Summary", f"C{r}", totals["trades"]["delivery_sales"]["value"]))
    for status, words in TRADE_WORDS.items():
        r = summary.row([f"  {words}", f'=COUNTIFS({trade_states},"{status}")',
                         f'=SUMIFS({trade_value},{trade_states},"{status}")'], formats={3: MONEY})  # fmt: skip
        checkpoints.append(("Summary", f"C{r}", totals["trades"][status]["value"]))
    summary.blank()

    summary.row(["The sales found on both sides", "Count", "Amount"], header=True)
    ais_total = summary.row(["What the AIS says they sold for", f'=COUNTIFS({states},"found")',
                             f'=SUMIFS({ais_value},{states},"found")'], formats={3: MONEY})  # fmt: skip
    checkpoints.append(("Summary", f"C{ais_total}", totals["found"]["ais"]))
    trade_total = summary.row(["What the trades sold them for, before charges", f'=COUNTIFS({trade_states},"found")',
                               f'=SUMIFS({trade_value},{trade_states},"found")'], formats={3: MONEY})  # fmt: skip
    checkpoints.append(("Summary", f"C{trade_total}", totals["found"]["trades"]))
    r = summary.row(["  difference, the AIS less the trades: shown, never raised, since the AIS's value is often an "
                     "estimate at a day's price", "", f"=C{ais_total}-C{trade_total}"], formats={3: MONEY})  # fmt: skip
    checkpoints.append(("Summary", f"C{r}", totals["found"]["difference"]))

    # Exceptions: every finding, open until the CA decides.
    decided = {decision.exception_id: decision.decision for decision in case.decisions}
    exceptions.row(["Code", "Severity", "What", "Where", "Record IDs", "Status"], header=True)
    for finding in result.findings:
        places = [place_text(item, names) for item in finding.detail.get("lines", [])]
        record_ids = ", ".join(short(record) for record in finding.record_ids)
        exceptions.row([finding.code, finding.severity, finding.detail.get("what", ""), "; ".join(places), record_ids,
                        decided.get(finding.id, "open")])  # fmt: skip
    if exceptions.ws.max_row == 1:
        exceptions.row(["", "", "No exceptions in this run.", "", "", ""])

    # Sources: the files, the rules and the engine.
    sources.row(["Source file", "SHA-256", "Kind", "Layout"], header=True)
    for document in result.documents:
        sources.row([document.name, document.sha256, document.kind, document.layout])
    sources.blank()
    map_rows(sources, result.maps)
    holder_rows(sources, result.holders, names)
    sources.blank()
    sources.row(["Rule", "Parameters SHA-256", "Version", "CA confirmed"], header=True)
    for rule in recon.rules:
        sources.row([rule["id"], rule["params_sha256"], rule["version"], confirmed_text(rule)])
    sources.blank()
    sources.row(["Engine", f"ArthTrace engine {ENGINE_VERSION}, code {CODE_DIGEST}"])
    sources.row(["Manifest hash", result.manifest_sha256])

    # Cover.
    awaiting = [rule["id"] for rule in recon.rules if not rule["ca_confirmed"]]
    status = "Draft for CA review."
    if awaiting:
        status += f" Rules awaiting CA confirmation: {', '.join(awaiting)}."
    if result.findings:
        status += f" {len(result.findings)} exception(s) to review on the Exceptions tab."
    listed, delivered = totals["ais_period"], totals["trades_period"]
    files = f"The AIS's sales run from {listed['first']} to {listed['last']}; "
    files += (f"the tradebooks' delivery sales from {delivered['first']} to {delivered['last']}." if delivered["first"]
              else "the tradebooks show no delivery sale.")  # fmt: skip
    cover.row(["ArthTrace working paper: the AIS's sales of securities against the tradebooks"], bold=True)
    cover.blank()
    for label, value in (
        ("Firm", case.firm_ref),
        ("Client reference", case.case_ref),
        ("Tax year", case.tax_year),
        ("Workflow", f"{result.manifest['pack']['id']} {result.manifest['pack']['version']}"),
        ("Engine", f"ArthTrace engine {ENGINE_VERSION} (code {short(CODE_DIGEST)})"),
        ("Manifest hash", result.manifest_sha256),
        ("Status", status),
        ("Files", files),
        ("Delivery sales", "A share bought and sold on the same day never leaves the demat account, so the AIS lists only "
                           "what was delivered out of it. The engine finds those sales in the tradebooks as PNL-FIFO "
                           "does: per ISIN and day, the day's sales less what that day's buys pair with."),
        ("How it pairs", f"An AIS sale pairs with the one delivery sale of its ISIN and exactly its quantity within "
                         f"{DAYS} days, since a depository records a sale when the shares leave the account, a day or "
                         "more after the trade; a pairing the engine cannot choose is listed as ambiguous."),
        ("What it checks", "A sale the AIS records that no tradebook shows, which may have gone through another broker or "
                           "demat account, or be wrong in the AIS; and a delivery sale the AIS does not list."),
        ("Values", "The AIS's value of a sale is often an estimate at a day's price, so the difference from what the "
                   "trades sold for is shown beside each pair and never raised."),
        ("Holder", holders.summary_text(result.holders)),
        ("How to check", "Each figure on Summary is a formula over AIS and Trades. Every sale names its file and row, and "
                         "every delivery sale the trades it is made of."),
    ):  # fmt: skip
        cover.row([label, value])
        cover.ws.cell(cover.ws.max_row, 1).font = Font(name=FONT, size=10, bold=True)
        cover.ws.cell(cover.ws.max_row, 2).alignment = Alignment(wrap_text=True, vertical="top")

    save(workbook, path)
    return checkpoints
