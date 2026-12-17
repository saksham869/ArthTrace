"""working_paper.xlsx for dividends from abroad: Schedule FSI by country, over each dividend and its rate.

Every rupee figure is a live formula. Each dividend's rupee value on the Dividends tab is
ROUND(gross x rate, 2), and each country's total on FSI is a SUMIFS over those values. Every dividend
names its SBI rate (date, value and the rate file's row) and its own file, page (for a PDF) and row
(for a PDF, the line on that page), so a CA can follow any total down to a line of the statement and
a line of the rate file without ArthTrace. The writer is the kernel's (export/xlsx.py), so the same
run always gives the same bytes.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from arth_engine.export.xlsx import DAY, FONT, MONEY, PRICE, Checkpoint, Sheet, new_workbook, save
from arth_engine.kernel.ids import short
from arth_engine.model import CaseInput, RunResult
from arth_engine.version import CODE_DIGEST, ENGINE_VERSION

from .compute import DividendIncome, rupees

DIVIDEND_COLUMNS = (
    ("Record", 16), ("Pay date", 13), ("Payer", 28), ("Country", 9), ("ISIN", 15), ("Currency", 9),
    ("Gross", 13), ("Tax withheld", 13), ("Specified date", 13), ("Rate date", 13),
    ("SBI TT buying rate", 13), ("Gross (INR)", 15), ("Rate file row", 9), ("Source file", 26),
    ("Source page", 8), ("Source row", 8), ("Note", 60),
)  # fmt: skip


def write(result: RunResult, case: CaseInput, path: Path) -> list[Checkpoint]:
    income: DividendIncome = result.computed
    checkpoints: list[Checkpoint] = []
    names = {document.sha256: document.name for document in result.documents}
    reference_names = {file.sha256: file.name for file in result.references}

    workbook = new_workbook()
    cover = Sheet(workbook, "Cover", {"A": 26, "B": 90})
    fsi = Sheet(workbook, "FSI", {"A": 14, "B": 12, "C": 22})
    dividends = Sheet(workbook, "Dividends", {get_column_letter(i): w for i, (_, w) in enumerate(DIVIDEND_COLUMNS, 1)})
    rates = Sheet(workbook, "Rates", {"A": 10, "B": 13, "C": 18, "D": 28, "E": 8, "F": 40})
    exceptions = Sheet(workbook, "Exceptions", {"A": 7, "B": 9, "C": 60, "D": 70, "E": 30, "F": 10})
    sources = Sheet(workbook, "Sources", {"A": 26, "B": 70, "C": 26, "D": 30})

    # Dividends: one row per dividend, its rupee value a formula over its gross amount and rate.
    dividends.row([title for title, _ in DIVIDEND_COLUMNS], header=True)
    for dividend, conversion in income.lines:
        r = dividends.ws.max_row + 1
        dividends.row(
            [
                short(dividend.id),
                date.fromisoformat(dividend.pay_date),
                dividend.payer,
                dividend.country,
                dividend.isin,
                dividend.gross.currency,
                dividend.gross.amount,
                dividend.tax_withheld.amount,
                date.fromisoformat(conversion.specified_date),
                date.fromisoformat(conversion.rate_date),
                conversion.rate.value,
                f"=ROUND(G{r}*K{r},2)",
                conversion.rate.source.row,
                names.get(dividend.source.document_sha256, short(dividend.source.document_sha256)),
                dividend.source.page,
                dividend.source.row,
                conversion.note,
            ],
            formats={2: DAY, 7: MONEY, 8: MONEY, 9: DAY, 10: DAY, 11: PRICE, 12: MONEY},
        )
        checkpoints.append(("Dividends", f"L{r}", rupees(conversion)))
    first, last = 2, max(dividends.ws.max_row, 2)

    # FSI: each source country's dividends and rupee income, as formulas over the Dividends tab.
    fsi.row(["Country", "Dividends", "Gross income (INR)"], header=True)
    for country, figures in income.totals["dividends"]["by_country"].items():
        r = fsi.ws.max_row + 1
        fsi.row(
            [
                country,
                f"=COUNTIFS(Dividends!D{first}:D{last},A{r})",
                f"=SUMIFS(Dividends!L{first}:L{last},Dividends!D{first}:D{last},A{r})",
            ],
            formats={3: MONEY},
        )
        checkpoints.append(("FSI", f"C{r}", figures["gross_inr"]))
    total = fsi.ws.max_row + 1
    fsi.row(["Total", f"=SUM(B2:B{total - 1})", f"=SUM(C2:C{total - 1})"], bold=True, formats={3: MONEY})
    checkpoints.append(("FSI", f"C{total}", income.totals["dividends"]["gross_inr"]))

    # Rates: each SBI rate used, with the rate file's row and the dividends that used it.
    rates.row(["Currency", "Rate date", "SBI TT buying rate", "Rate file", "Row", "Used for"], header=True)
    used: dict[str, tuple] = {}
    for dividend, conversion in income.lines:
        used.setdefault(conversion.rate.id, (conversion.rate, []))[1].append(short(dividend.id))
    for rate, uses in sorted(used.values(), key=lambda item: (item[0].base, item[0].on)):
        sha = rate.source.document_sha256
        rates.row(
            [
                rate.base,
                date.fromisoformat(rate.on),
                rate.value,
                reference_names.get(sha, short(sha)),
                rate.source.row,
                ", ".join(uses),
            ],
            formats={2: DAY, 3: PRICE},
        )

    # Exceptions: every finding, open until the CA decides. A dividend set aside is not on Dividends.
    decided = {decision.exception_id: decision.decision for decision in case.decisions}
    counted_ids = {dividend.id for dividend, _ in income.lines}
    exceptions.row(["Code", "Severity", "What", "Where", "Record IDs", "Status"], header=True)
    for finding in result.findings:
        detail = finding.detail
        places = []
        for copy in detail.get("copies", []):
            sha = copy["document_sha256"]
            where = f"row {copy['row']}" if copy["page"] is None else f"page {copy['page']}, line {copy['row']}"
            state = "counted" if copy["record"] in counted_ids else "set aside"
            places.append(f"{names.get(sha, short(sha))} {where} ({state})")
        exceptions.row([finding.code, finding.severity, detail.get("what", ""), "; ".join(places),
                        ", ".join(short(record) for record in finding.record_ids), decided.get(finding.id, "open")])
    if exceptions.ws.max_row == 1:
        exceptions.row(["", "", "No exceptions in this run.", "", "", ""])

    # Sources: the files, the reference data, the rules and the engine.
    sources.row(["Source file", "SHA-256", "Kind", "Layout"], header=True)
    for document in result.documents:
        sources.row([document.name, document.sha256, document.kind, document.layout])
    sources.blank()
    sources.row(["Reference file", "SHA-256", "Kind", ""], header=True)
    for file in result.references:
        sources.row([file.name, file.sha256, file.kind, ""])
    sources.blank()
    sources.row(["Rule", "Parameters SHA-256", "Version", "CA confirmed"], header=True)
    for rule in income.rules:
        sources.row([rule["id"], rule["params_sha256"], rule["version"], "yes" if rule["ca_confirmed"] else "not yet"])
    sources.blank()
    sources.row(["Engine", f"ArthTrace engine {ENGINE_VERSION}, code {CODE_DIGEST}"])
    sources.row(["Manifest hash", result.manifest_sha256])

    # Cover.
    awaiting = [rule["id"] for rule in income.rules if not rule["ca_confirmed"]]
    status = "Draft for CA review."
    if awaiting:
        status += f" Rules awaiting CA confirmation: {', '.join(awaiting)}."
    status += " The credit for tax withheld abroad is not computed yet."
    if result.findings:
        status += f" {len(result.findings)} exception(s) to review on the Exceptions tab."
    cover.row(["ArthTrace working paper: dividends from abroad (Schedule FSI)"], bold=True)
    cover.blank()
    for label, value in (
        ("Firm", case.firm_ref),
        ("Client reference", case.case_ref),
        ("Tax year", case.tax_year),
        ("Workflow", f"{result.manifest['pack']['id']} {result.manifest['pack']['version']}"),
        ("Engine", f"ArthTrace engine {ENGINE_VERSION} (code {short(CODE_DIGEST)})"),
        ("Manifest hash", result.manifest_sha256),
        ("Status", status),
        ("How to check", "Each country's total on FSI is a formula over Dividends; each dividend names its SBI rate, "
                         "with the rate file's row on Rates, and its own file and row (for a PDF, page and line)."),
    ):  # fmt: skip
        cover.row([label, value])
        cover.ws.cell(cover.ws.max_row, 1).font = Font(name=FONT, size=10, bold=True)
        cover.ws.cell(cover.ws.max_row, 2).alignment = Alignment(wrap_text=True, vertical="top")

    save(workbook, path)
    return checkpoints
