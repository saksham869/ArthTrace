"""working_paper.xlsx for dividends from abroad: Schedule FSI by country, over each dividend and its
rate, and the foreign tax credit by country, over the tax withheld on each dividend.

Every rupee figure is a live formula. Each dividend's rupee value on the Dividends tab is
ROUND(gross x rate, 2), and each country's total on FSI is a SUMIFS over those values. Every dividend
names its SBI rate (date, value and the rate file's row) and its own file, page (for a PDF) and row
(for a PDF, the line on that page), so a CA can follow any total down to a line of the statement and
a line of the rate file without ArthTrace. The credit works the same way: Withheld converts each
dividend's tax at its own SBI rate and caps it at the treaty rate, and Credit sets each country's
creditable tax against the Indian tax on the same income, at the rate the CA gives. The writer is the
kernel's (export/xlsx.py), so the same run always gives the same bytes.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from arth_engine.export.xlsx import DAY, FONT, MONEY, PRICE, Checkpoint, Sheet, holder_rows, new_workbook, save
from arth_engine.kernel import holders
from arth_engine.kernel.ids import short
from arth_engine.kernel.rules import confirmed_text
from arth_engine.model import CaseInput, RunResult
from arth_engine.version import CODE_DIGEST, ENGINE_VERSION

from .compute import DividendIncome, rupees
from .credit import INDIAN_TAX_RATE, TREATY_RATE

PERCENT = "0.00##"
DIVIDEND_COLUMNS = (
    ("Record", 16), ("Pay date", 13), ("Payer", 28), ("Country", 9), ("ISIN", 15), ("Currency", 9),
    ("Gross", 13), ("Tax withheld", 13), ("Specified date", 13), ("Rate date", 13),
    ("SBI TT buying rate", 13), ("Gross (INR)", 15), ("Rate file row", 9), ("Source file", 26),
    ("Source page", 8), ("Source row", 8), ("Note", 60),
)  # fmt: skip
WITHHELD_COLUMNS = (
    ("Record", 16), ("Pay date", 13), ("Payer", 28), ("Country", 9), ("Currency", 9), ("Gross", 13),
    ("Tax withheld", 13), ("Withheld (%)", 10), ("Treaty rate (%)", 10), ("Treaty allows", 13), ("Creditable", 13),
    ("Specified date", 13), ("Rate date", 13), ("SBI TT buying rate", 13), ("Tax withheld (INR)", 15),
    ("Creditable (INR)", 15), ("Income (INR)", 15), ("Rate file row", 9), ("Note", 60),
)  # fmt: skip
CREDIT_COLUMNS = (
    ("Country", 24), ("Dividends", 12), ("Income (INR)", 16), ("Foreign tax paid (INR)", 16), ("Treaty rate (%)", 12),
    ("Creditable foreign tax (INR)", 16), ("Above the treaty (INR)", 16), ("Indian tax on the income (INR)", 16),
    ("Credit (INR)", 16),
)  # fmt: skip


def _widths(columns) -> dict[str, int]:
    return {get_column_letter(i): width for i, (_, width) in enumerate(columns, 1)}


def _rupees(amount) -> str:
    """₹3,315.09, for words on the Cover."""
    whole, _, paise = f"{amount:.2f}".partition(".")
    digits = whole.lstrip("-")
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    grouped = ",".join(groups + [tail]) if groups else tail
    return f"{'-' if whole.startswith('-') else ''}₹{grouped}.{paise}"


def write(result: RunResult, case: CaseInput, path: Path) -> list[Checkpoint]:
    income: DividendIncome = result.computed
    checkpoints: list[Checkpoint] = []
    names = {document.sha256: document.name for document in result.documents}
    reference_names = {file.sha256: file.name for file in result.references}

    workbook = new_workbook()
    cover = Sheet(workbook, "Cover", {"A": 26, "B": 90})
    fsi = Sheet(workbook, "FSI", {"A": 14, "B": 12, "C": 22})
    credit_tab = Sheet(workbook, "Credit", _widths(CREDIT_COLUMNS))
    dividends = Sheet(workbook, "Dividends", _widths(DIVIDEND_COLUMNS))
    withheld = Sheet(workbook, "Withheld", _widths(WITHHELD_COLUMNS))
    rates = Sheet(workbook, "Rates", {"A": 10, "B": 13, "C": 18, "D": 28, "E": 8, "F": 40})
    exceptions = Sheet(workbook, "Exceptions", {"A": 7, "B": 9, "C": 60, "D": 70, "E": 30, "F": 10})
    sources = Sheet(workbook, "Sources", {"A": 26, "B": 70, "C": 26, "D": 30})

    # Dividends: one row per dividend, its rupee value a formula over its gross amount and rate.
    dividends.row([title for title, _ in DIVIDEND_COLUMNS], header=True)
    dividend_rows: dict[str, int] = {}
    for dividend, conversion in income.lines:
        r = dividends.ws.max_row + 1
        dividend_rows[dividend.id] = r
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

    checkpoints.extend(_credit(income, credit_tab, withheld, dividend_rows))

    # Rates: each SBI rate used, with the rate file's row and the dividends whose income or tax used it.
    rates.row(["Currency", "Rate date", "SBI TT buying rate", "Rate file", "Row", "Used for"], header=True)
    used: dict[str, tuple] = {}
    for dividend, conversion in income.lines:
        used.setdefault(conversion.rate.id, (conversion.rate, []))[1].append(short(dividend.id))
    for line in income.credit.lines:
        uses = used.setdefault(line.conversion.rate.id, (line.conversion.rate, []))[1]
        uses.append(f"tax on {short(line.dividend.id)}")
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
        for line in detail.get("lines", []):
            sha = line["document_sha256"]
            where = f"row {line['row']}" if line["page"] is None else f"page {line['page']}, line {line['row']}"
            places.append(f"{names.get(sha, short(sha))} {where} ({line['role']})")
        exceptions.row([finding.code, finding.severity, detail.get("what", ""), "; ".join(places),
                        ", ".join(short(record) for record in finding.record_ids), decided.get(finding.id, "open")])
    if exceptions.ws.max_row == 1:
        exceptions.row(["", "", "No exceptions in this run.", "", "", ""])

    # Sources: the files, the reference data, the rules and the engine.
    sources.row(["Source file", "SHA-256", "Kind", "Layout"], header=True)
    for document in result.documents:
        sources.row([document.name, document.sha256, document.kind, document.layout])
    sources.blank()
    holder_rows(sources, result.holders, names)
    sources.blank()
    sources.row(["Reference file", "SHA-256", "Kind", ""], header=True)
    for file in result.references:
        sources.row([file.name, file.sha256, file.kind, ""])
    sources.blank()
    sources.row(["Rule", "Parameters SHA-256", "Version", "CA confirmed"], header=True)
    for rule in income.rules:
        sources.row([rule["id"], rule["params_sha256"], rule["version"], confirmed_text(rule)])
    sources.blank()
    sources.row(["CA input", "Value", "", ""], header=True)
    given = result.manifest.get("ca_inputs", {})
    for name, value in sorted(given.items()):
        sources.row([name, value, "", ""])
    if not given:
        sources.row(["none given", "", "", ""])
    sources.blank()
    sources.row(["Engine", f"ArthTrace engine {ENGINE_VERSION}, code {CODE_DIGEST}"])
    sources.row(["Manifest hash", result.manifest_sha256])

    # Cover.
    awaiting = [rule["id"] for rule in income.rules if not rule["ca_confirmed"]]
    status = "Draft for CA review."
    if awaiting:
        status += f" Rules awaiting CA confirmation: {', '.join(awaiting)}."
    figures = income.credit.totals
    if figures["waiting_for"]:
        status += f" The credit for tax withheld abroad waits for the CA's inputs: {', '.join(figures['waiting_for'])}."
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
        ("Foreign tax credit", _credit_words(income)),
        ("Holder", holders.summary_text(result.holders)),
        ("How to check", "Each country's total on FSI is a formula over Dividends; each dividend names its SBI rate, "
                         "with the rate file's row on Rates, and its own file and row (for a PDF, page and line). "
                         "The credit on Credit is a formula over Withheld, where each dividend's tax has its own SBI "
                         "rate, for the last day of the month before it was withheld, and the treaty's limit."),
    ):  # fmt: skip
        cover.row([label, value])
        cover.ws.cell(cover.ws.max_row, 1).font = Font(name=FONT, size=10, bold=True)
        cover.ws.cell(cover.ws.max_row, 2).alignment = Alignment(wrap_text=True, vertical="top")

    save(workbook, path)
    return checkpoints


def _day(on: date) -> str:
    return on.strftime("%d %B %Y").lstrip("0")


def _credit_words(income: DividendIncome) -> str:
    figures = income.credit.totals
    statement = income.credit.statement
    due = f"{statement.form}, due by {_day(statement.due)} if the return is filed on time"
    if figures["dividends"] == 0:
        return "No tax was withheld abroad on these dividends, so there is no credit to claim."
    if figures["waiting_for"]:
        return f"Waits for the CA's inputs ({', '.join(figures['waiting_for'])}); it is claimed in {due}."
    return f"{_rupees(figures['credit_inr'])}, claimed in {due}. See Credit."


def _credit(income: DividendIncome, credit_tab: Sheet, withheld: Sheet, dividend_rows: dict[str, int]) -> list[Checkpoint]:
    """Withheld: each dividend's tax, converted and capped at the treaty rate. Credit: by country, the
    lower of the creditable tax and the Indian tax on the same income, at the CA's rate in B1."""
    credit = income.credit
    figures = credit.totals
    checkpoints: list[Checkpoint] = []

    withheld.row([title for title, _ in WITHHELD_COLUMNS], header=True)
    for line in credit.lines:
        r = withheld.ws.max_row + 1
        d = dividend_rows[line.dividend.id]
        capped = line.allowed is not None
        conversion = line.conversion
        withheld.row(
            [
                short(line.dividend.id),
                date.fromisoformat(line.dividend.pay_date),
                line.dividend.payer,
                line.dividend.country,
                line.dividend.gross.currency,
                f"=Dividends!G{d}",
                f"=Dividends!H{d}",
                f"=ROUND(G{r}/F{r}*100,2)",
                line.treaty_rate if capped else None,
                f"=ROUNDUP(F{r}*I{r}/100,2)" if capped else None,
                f"=MIN(G{r},J{r})" if capped else None,
                date.fromisoformat(conversion.specified_date),
                date.fromisoformat(conversion.rate_date),
                conversion.rate.value,
                f"=ROUND(G{r}*N{r},2)",
                f"=ROUND(K{r}*N{r},2)" if capped else None,
                f"=Dividends!L{d}",
                conversion.rate.source.row,
                conversion.note or ("" if capped else f"waits for the CA input {TREATY_RATE}{line.dividend.country}"),
            ],
            formats={2: DAY, 6: MONEY, 7: MONEY, 8: PERCENT, 9: PERCENT, 10: MONEY, 11: MONEY, 12: DAY, 13: DAY,
                     14: PRICE, 15: MONEY, 16: MONEY, 17: MONEY},
        )  # fmt: skip
        checkpoints.append(("Withheld", f"O{r}", line.rupees))
        checkpoints.append(("Withheld", f"Q{r}", line.income))
        if capped:
            checkpoints.extend([("Withheld", f"J{r}", line.allowed), ("Withheld", f"P{r}", line.creditable_rupees)])
    if not credit.lines:
        withheld.row(["", "", "No tax was withheld abroad on these dividends."])
    first, last = 2, max(withheld.ws.max_row, 2)

    rate = credit.indian_tax_rate
    statement = credit.statement
    credit_tab.row(
        ["Rate of Indian tax (%)", rate, "" if rate is not None else f"waits for the CA input {INDIAN_TAX_RATE}"],
        bold=True,
        formats={2: PERCENT},
    )
    credit_tab.row(["Statement", f"{statement.form} under {statement.law}, due by {_day(statement.due)} "
                                 "if the return is filed on time"])  # fmt: skip
    if statement.accountant_threshold is None:
        law = statement.law[0].upper() + statement.law[1:]
        verification = f"{law} sets no amount above which an accountant verifies {statement.form}."
    else:
        here = "reach" if figures["statement"]["accountant_needed_for_these"] else "do not reach"
        verification = (
            f"An accountant verifies {statement.form} where the foreign tax paid in the year is "
            f"{_rupees(statement.accountant_threshold)} or more: these dividends alone {here} it; count all foreign "
            "tax for the year."
        )
    credit_tab.row(["Accountant", verification])
    credit_tab.row(["CA decides", "the rate of Indian tax (an average or a marginal rate), each country's treaty "
                                  "rate, and that none of the tax is disputed"])  # fmt: skip
    header = credit_tab.row([title for title, _ in CREDIT_COLUMNS], header=True)
    money_formats = {3: MONEY, 4: MONEY, 5: PERCENT, 6: MONEY, 7: MONEY, 8: MONEY, 9: MONEY}
    for country, here in figures["by_country"].items():
        r = credit_tab.ws.max_row + 1
        capped = here["creditable_inr"] is not None
        credit_tab.row(
            [
                country,
                f"=COUNTIFS(Withheld!D{first}:D{last},A{r})",
                f"=SUMIFS(Withheld!Q{first}:Q{last},Withheld!D{first}:D{last},A{r})",
                f"=SUMIFS(Withheld!O{first}:O{last},Withheld!D{first}:D{last},A{r})",
                here["treaty_rate"],
                f"=SUMIFS(Withheld!P{first}:P{last},Withheld!D{first}:D{last},A{r})" if capped else None,
                f"=D{r}-F{r}" if capped else None,
                f"=ROUND(C{r}*$B$1/100,2)" if rate is not None else None,
                f"=MIN(F{r},H{r})" if capped and rate is not None else None,
            ],
            formats=money_formats,
        )
        checkpoints.extend([("Credit", f"C{r}", here["income_inr"]), ("Credit", f"D{r}", here["foreign_tax_inr"])])
        for column, field in (("F", "creditable_inr"), ("H", "indian_tax_inr"), ("I", "credit_inr")):
            if here[field] is not None:
                checkpoints.append(("Credit", f"{column}{r}", here[field]))
    if not figures["by_country"]:
        credit_tab.row(["No foreign tax to credit."])
        return checkpoints
    total = credit_tab.ws.max_row + 1
    top = header + 1

    def summed(column: str, field: str) -> str | None:
        return f"=SUM({column}{top}:{column}{total - 1})" if figures[field] is not None else None

    credit_tab.row(
        [
            "Total",
            f"=SUM(B{top}:B{total - 1})",
            f"=SUM(C{top}:C{total - 1})",
            f"=SUM(D{top}:D{total - 1})",
            None,
            summed("F", "creditable_inr"),
            summed("G", "above_treaty_inr"),
            summed("H", "indian_tax_inr"),
            summed("I", "credit_inr"),
        ],
        bold=True,
        formats=money_formats,
    )
    checkpoints.extend([("Credit", f"C{total}", figures["income_inr"]), ("Credit", f"D{total}", figures["foreign_tax_inr"])])
    for column, field in (("F", "creditable_inr"), ("G", "above_treaty_inr"), ("H", "indian_tax_inr"), ("I", "credit_inr")):
        if figures[field] is not None:
            checkpoints.append(("Credit", f"{column}{total}", figures[field]))
    return checkpoints
