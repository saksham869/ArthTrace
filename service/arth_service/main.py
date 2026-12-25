"""The service: the engine's API (Engine Spec), for the demo screens and for other systems.

Only ArthTrace's own pages use it (guard.py): each request must name this computer as its host, each change must
come from ArthTrace's own address or from no page at all, and no other website may show its pages in a frame.

    GET  /workflows                  the workflows this engine runs, what they read and need
    GET  /settings                   what this copy keeps for the firm that uses it: the firm's own reference,
                                     given once at first start, and the data folder its cases are kept in
    PUT  /settings                   save the firm's reference; new cases start with it
    GET  /ocr                        whether scans can be read on this computer: the Tesseract found and where,
                                     its languages, and when there is none, why and how to install it
    GET  /about                      this copy: its version, the computer's system, how many cases and runs the
                                     data folder has, the tools found (Tesseract, LibreOffice), and the report
    GET  /about/report               the support report: the same as plain text, with no client's name, reference
                                     or file, and paths under the user's folder written from ~
    POST /samples/{workflow}         the workflow's sample case of made-up files, made and run under the firm
                                     reference SAMPLE; asked again, it answers with the same case
    GET  /backup                     a backup of the data folder: one zip of every case, run, sign-off, map and
                                     the settings, with each file's SHA-256 in its backup.json
    POST /restore/check              what restoring a backup here would add, keep and clash with; nothing is written
    POST /restore                    restore it: it adds what this data folder lacks and never changes a file here,
                                     and with any clash it restores nothing (409)
    GET  /cases                      every case in the data folder, last changed first, with its files, runs and
                                     the exceptions of its latest run still open; ?firm= keeps one firm's
    POST /cases                      create a case for a client reference, year and workflow
    POST /cases/{id}/consent         record consent; runs are refused without it
    POST /cases/{id}/documents       upload files; a file the case's workflow cannot read is refused here.
                                     A password-protected PDF comes with its password: the service keeps
                                     an unlocked copy and the locked file's hash, never the password
                                     A scanned PDF is read once by OCR here, and the case keeps the reading
    DELETE /cases/{id}/documents/{n} take a file out of the case, and a scan's reading with it
    DELETE /cases/{id}?confirm=      delete the case and every run made of it, once confirm names its client
                                     reference; a file another program holds open stops it, and nothing goes (409)
    GET  /cases/{id}/readings/{sha}  a scan's reading as a CA checks it: its lines of words, corrections made
    PUT  /cases/{id}/readings/{sha}/corrections
                                     the CA's corrections to the words OCR misread; a run reads them from then on
    GET  /cases/{id}/readings/{sha}/pages/{n}
                                     a scan's page as a picture, to check the reading against
    PUT  /cases/{id}/readings        a reading made with arth ocr elsewhere, for a scan this computer cannot read
    DELETE /cases/{id}/readings/{sha} forget a reading of a scan that is not one of the case's files
    PUT  /cases/{id}/references/{k}  upload the case's reference file of kind k, such as SBI's rates
    DELETE /cases/{id}/references/{k} take it out again
    PUT  /cases/{id}/ca_inputs       the CA's inputs the workflow takes, such as the rate of Indian tax
                                     for the foreign tax credit; checked as a run checks them
    POST /cases/{id}/runs            run the engine; returns the run
    GET  /runs/{id}                  status, counts, figures and the formula check
    GET  /runs/{id}/exceptions       the exception list, with the CA's decisions
    GET  /values/{id}/evidence       the trail behind one figure or one closed quantity
    POST /runs/{id}/exceptions/{exception}/decisions
                                     record the CA's decision on an exception as that run shows it; a
                                     decision starts the case's next run
    POST /exceptions/{id}/decisions  the same, by the exception id alone; refused when two cases share it
    POST /runs/{id}/export           the evidence pack: working paper, manifest and records
    GET  /rules                      every rule version the workflows apply: its basis, parameters and hash
    GET  /firms/{firm}/rules         the same, with the firm's sign-off on each, and every sign-off it recorded
    POST /firms/{firm}/rule_confirmations
                                     a CA of the firm signs off one rule version, by its parameter hash;
                                     each later run of the firm's cases records who confirmed it and when
    DELETE /firms/{firm}/rule_confirmations/{rule}/{version}/{params_sha256}
                                     withdraw it; the record of it stays, and runs made before keep it
    GET  /firms/{firm}/maps          the firm's maps of statement layouts no adapter reads, every version kept,
                                     and the kinds of document a map can read
    POST /firms/{firm}/maps          a CA of the firm records a map, or its next version: from then on, uploads
                                     and runs of the firm's cases read files in that layout
    DELETE /firms/{firm}/maps/{id}   withdraw the map's newest version; runs made before keep it
    POST /firms/{firm}/maps/check    try a map on a file before anyone confirms it: the lines it reads and
                                     whether their balances follow, or why it does not fit; nothing is kept

Eight workflows run today: ITR-3 F&O (tradebooks), Schedule FSI dividends (a dividend schedule or
statement, and SBI's rates), the funds ledger (a broker's record of a client's money), the funds
ledger against the bank (each deposit and withdrawal matched to the bank statement), the AIS against
the tradebooks (each sale of securities the AIS records found among the client's delivery sales, by its
ISIN and quantity), tax deducted at source against the bank (each line of Form 26AS checked for its
status of booking, and each payment of interest or a dividend found in the bank by its net), a payment
gateway's settlements against the bank (each settlement matched to the
bank line it was paid in, by its UTR or its amount), the first workflow of Banking and Settlement, and a
company's approved payments against its bank's payment report (each payment the bank made checked
against its approval, paired by its payment id or by account and amount), the first workflow of Payment
Assurance. It only reads: it holds, stops or changes no payment.

A run's ID is the first 16 characters of its manifest hash, so the same inputs give the same run.
Runs never change once written. Every response says whether the case holds real or synthetic data,
which workflow ran, and which figures come from rules no CA has confirmed yet. A CA's sign-off is an
input like a decision: it makes the case's next run a new one, and earlier runs keep what they had. A case's workflow is
ITR-3 F&O unless it was created with another one, so existing clients and screens work unchanged.

    uv run arth-service              serves on http://127.0.0.1:8000
"""
from __future__ import annotations

import io
import json
import os
import platform
import re
import tempfile
import zipfile
from dataclasses import replace
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, Response
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from arth_engine import registry
from arth_engine.errors import AmbiguousLayout, ArthError, CaseFileError, ConsentMissing, DuplicateDocument, UnknownLayout
from arth_engine.export import formula_check
from arth_engine.kernel import pdf, scans, templates
from arth_engine.kernel import maps as statement_maps
from arth_engine.kernel.ids import document_id
from arth_engine.model import set_aside
from arth_engine.local import (
    DirectoryReader,
    EventList,
    SystemClock,
    check_case_refs,
    looks_like_pan,
    parse_ca_inputs,
    parse_consent,
    parse_decisions,
    parse_rule_confirmations,
)
from arth_engine.model import CaseInput, StatementMap
from arth_engine.outputs import write_all
from arth_engine.packs import (
    AIS_TRADES, FSI_DIVIDENDS, FUNDS_LEDGER, ITR3_FNO, LEDGER_BANK, PACKS, PAYMENT_EXECUTION, SETTLEMENT_BANK, TDS_BANK,
)  # fmt: skip
from arth_engine.ports import Ports
from arth_engine.runner import mapped_adapters, run
from arth_engine.version import ENGINE_VERSION
from arth_engine.workflow import WorkflowPack, check_ca_inputs

from . import about as this_copy
from . import backups, guard, samples
from .store import Busy, Conflict, NotFound, Store, data_dir

FIGURES = {
    "fo.realised_pnl": ("F&O gross profit or loss", "PNL-FIFO"),
    "fo.turnover_trade_basis": ("F&O turnover, trade basis", "TURNOVER-ICAI"),
    "fo.turnover_contract_basis": ("F&O turnover, contract basis", "TURNOVER-ICAI"),
    "equity_intraday.realised_pnl": ("Same-day equity profit or loss", "PNL-FIFO"),
    "equity_intraday.turnover_trade_basis": ("Same-day equity turnover, trade basis", "TURNOVER-ICAI"),
    "equity_intraday.turnover_contract_basis": ("Same-day equity turnover, contract basis", "TURNOVER-ICAI"),
    "equity_delivery.short_term_gain": ("Short-term capital gain", "PNL-FIFO"),
    "equity_delivery.long_term_gain": ("Long-term capital gain", "PNL-FIFO"),
    "equity_delivery.sale_value": ("Delivery sale value", "PNL-FIFO"),
    "equity_delivery.cost": ("Delivery cost", "PNL-FIFO"),
}


# The files each workflow adds to the evidence pack, beside the working paper, manifest, findings and
# documents every run has.
PACK_FILES = {
    ITR3_FNO.id: ("pnl.json",),
    FSI_DIVIDENDS.id: ("dividends.json", "references.json"),
    FUNDS_LEDGER.id: ("ledger.json",),
    LEDGER_BANK.id: ("recon.json",),
    SETTLEMENT_BANK.id: ("settlements.json",),
    PAYMENT_EXECUTION.id: ("payments.json",),
    AIS_TRADES.id: ("ais.json",),
    TDS_BANK.id: ("tds.json",),
}

# The funds ledger's figures, in the order a CA reads a statement: what each is, and how it is shown.
LEDGER_FIGURES = (
    ("opening_balance", "Opening balance, before the oldest entry"),
    ("deposit", "Deposits: money paid in"),
    ("withdrawal", "Withdrawals: money paid out"),
    ("settlement", "Settlement bills, net: cash, not profit"),
    ("other", "Other entries, net: for the CA to classify"),
    ("closing_balance", "Closing balance, after the newest entry"),
    ("difference", "Difference: zero when the statement adds up"),
)

# The ledger against the bank: for deposits and withdrawals, each status a figure shows, and its words.
RECON_STATUSES = (
    ("", None, "in the ledger"),
    ("matched", "matched", "matched to the bank"),
    ("missing", "missing from the bank", "with no bank line (E15)"),
    ("ambiguous", "ambiguous", "that could pair more than one way (E16)"),
)

# A gateway's settlements against the bank: how the money flowed, in the order the working paper shows it.
SETTLEMENT_FLOW = (
    ("payments", "Payments taken"),
    ("fees", "Gateway fees, without tax"),
    ("tax", "Tax on the gateway's fees"),
    ("refunds", "Refunds"),
    ("chargebacks", "Chargebacks"),
    ("adjustments_in", "Adjustments in"),
    ("adjustments_out", "Adjustments out"),
    ("from_amounts", "Net the amounts, fees and tax give"),
    ("reported", "Net the report gives, credit less debit"),
    ("difference", "Difference: zero when every line adds up (E20)"),
)
# Each settlement status a figure shows: its key in a figure's field, the status, and its words.
SETTLEMENT_STATUSES = (
    ("matched", "matched", "Settlements matched to their bank line"),
    ("short", "credited short", "Settlements the bank credited short (E22)"),
    ("over", "credited over", "Settlements the bank credited over (E22)"),
    ("missing", "missing from the bank", "Settlements with no bank line (E15)"),
    ("ambiguous", "ambiguous", "Settlements that could pair more than one way (E16)"),
    ("disagree", "lines disagree", "Settlements whose lines disagree (E21)"),
)

# Approved payments against the bank's payment report: from the approved total to what the bank paid, in the order
# the working paper shows it.
PAYMENT_FLOW = (
    ("approved", "Approved payments"),
    ("not_paid", "Approved, not paid once their window closed (E29)"),
    ("not_due", "Approved, not due yet: their window is still open"),
    ("held", "Approved, held as ambiguous (E16)"),
    ("paid_again", "Paid again, for payments paid more than once (E28)"),
    ("differences", "Paid more or less than approved (E27)"),
    ("not_approved", "Paid with no approval (E25)"),
    ("held_lines", "Paid lines held as ambiguous (E16)"),
    ("paid", "Paid, as the bank's report gives it"),
)
# Each approved payment status a figure shows: its key in a figure's field, the status, and its words.
PAYMENT_STATUSES = (
    ("as_approved", "paid as approved", "Payments paid as approved"),
    ("differences", "paid with differences", "Payments paid, with a difference from their approval"),
    ("twice", "paid more than once", "Payments paid more than once (E28)"),
)
# The bank's lines that left no money paid, by what the bank did: its key in a figure's field, and its words.
PAYMENT_LINES = (
    ("rejected", "Lines the bank rejected: no money left"),
    ("returned", "Lines the bank returned: the money came back"),
)
# The AIS against the tradebooks: each figure's group and key in its field, its words, and the status of the sales it
# is made of (None: all of them), on the AIS's side, the tradebooks' side, or the sales found on both.
AIS_FIGURES = (
    ("flow", "stated", "Sales the AIS records, at its values", "ais", None),
    ("flow", "found", "AIS sales found in the tradebooks", "ais", "found"),
    ("flow", "not_in_files", "AIS sales not in any file of the case (E33)", "ais", "not in the files"),
    ("flow", "ambiguous", "AIS sales that could pair more than one way (E16)", "ais", "ambiguous"),
    ("trades", "delivered", "Delivery sales in the tradebooks, at the prices sold", "trades", None),
    ("trades", "found", "Delivery sales found in the AIS", "trades", "found"),
    ("trades", "not_in_ais", "Delivery sales the AIS does not list (E34)", "trades", "not in the AIS"),
    ("found", "difference", "Sales found on both sides: the AIS's values less the trades'", "ais", "found"),
)
# Tax deducted at source against the bank: each figure's group and key in its field, its words, and the lines it is
# made of, by the field of a line in tds.json and its value (None: every line; "short": a line shown deposited short).
TDS_FIGURES = (
    ("tax", "deducted", "Tax deducted, as Form 26AS gives it", None, None),
    ("tax", "deposited", "TDS deposited, as Form 26AS gives it", None, None),
    ("tax", "final", "TDS deposited on lines marked final (F)", "credit", "final"),
    ("tax", "not_final", "Tax deducted on lines not marked final (E35)", "credit", "not final"),
    ("tax", "not_deposited", "Tax deducted that Form 26AS does not show as deposited", "short", None),
    ("income", "interest", "Interest paid or credited, before the tax", "kind", "interest"),
    ("income", "dividend", "Dividends paid, before the tax", "kind", "dividend"),
    ("income", "other", "Other payments with tax deducted, not compared with the bank", "kind", ""),
    ("bank", "found", "Interest and dividends found in the bank, at their net", "bank", "found"),
    ("bank", "no_credit", "Interest and dividends with no bank credit (E36)", "bank", "no bank credit"),
    ("bank", "ambiguous", "Interest and dividends that could pair more than one way (E16)", "bank", "ambiguous"),
)

# What a paid line can differ in from its approval, in words, by its exception's code.
PAYMENT_DIFFERENCES = {
    "E26": "paid to another account or bank (E26)",
    "E27": "a different amount (E27)",
    "E32": "paid from another of the company's accounts (E32)",
    "E31": "paid before it was approved (E31)",
    "E30": "paid outside the days its approval covers (E30)",
}


class NewCase(BaseModel):
    firm_ref: str
    case_ref: str
    tax_year: str
    origin: Literal["real", "synthetic"] = "real"
    workflow: str = ITR3_FNO.id


class NewSettings(BaseModel):
    firm_ref: str


# The firm's own reference, saved once at first start: a short code with no spaces, so never a person's name
FIRM_REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{1,39}")


def firm_ref_problem(value: str) -> str | None:
    """Why a firm's reference cannot be saved, or None. The screens give the same reasons in their words."""
    if not value:
        return "firm_ref is missing"
    if not FIRM_REF.fullmatch(value):
        return ("firm_ref must be 2 to 40 letters, digits, dots, dashes or underscores, starting with a letter "
                "or digit, such as FIRM-001")  # fmt: skip
    if looks_like_pan(value):
        return "firm_ref looks like a PAN; use a short code for the firm instead"
    if value.upper() == samples.FIRM:
        return f"{samples.FIRM} is the firm reference of the sample cases; use another"
    return None


class NewConsent(BaseModel):
    notice_version: str
    purposes: list[str]
    data_categories: list[str]
    given_at: str
    channel: str
    withdrawn_at: str | None = None


class NewCorrections(BaseModel):
    corrections: list[dict] = Field(default_factory=list)  # each {"page", "words", "text", "by"} (kernel/scans.py)


class NewCaInputs(BaseModel):
    ca_inputs: dict[str, str] = Field(description='each name and its value as a string: {"indian_tax_rate": "31.2"}')


class NewDecision(BaseModel):
    decision: Literal["accepted", "rejected", "noted"]
    note: str = ""
    reviewer_ref: str = Field("", description="a reference for the reviewer, never a name")


class NewRuleConfirmation(BaseModel):
    rule_id: str
    version: str
    params_sha256: str = Field(description="the hash of the parameters the CA reviewed, from GET /rules")
    confirmed_by: str = Field(description="the CA's reference, such as a membership number, never a name")
    note: str = ""
    reviewed: bool = Field(False, description="true when the CA has read the rule's basis and parameters")


class NewMap(BaseModel):
    map: dict = Field(description="the map, as the engine's kernel/maps.py describes it; the service adds the day")
    confirmed_by: str = Field(description="the CA's reference, such as a membership number, never a name")
    note: str = ""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


PDF_PREVIEW_HEAD = 150  # a PDF's first lines shown, to choose the header from: a cover page may come first
PDF_BEFORE_HEADER = 10  # the lines shown above a chosen header, once the PDF's lines are split under it
PREVIEW_HEAD = statement_maps.MAX_PREAMBLE + 30  # every row a header may be in, and the first lines under it
PREVIEW_TAIL = 20  # the last rows, where a statement's summary usually starts
PREVIEW_CELLS = 100  # cells shown of a row: a map's header has at most 100 columns
PREVIEW_TEXT = 1000  # characters shown of a cell: a column title has at most 200


def _preview_row(number: int, cells: tuple[str, ...]) -> dict:
    """A row as the preview shows it: empty cells at its end dropped, as a map compares a header row, and
    "cut" when a cell, or the row, is longer than the preview shows, so it cannot be a header."""
    kept = list(cells)
    while kept and not kept[-1].strip():
        kept.pop()
    row: dict = {"row": number, "cells": [cell[:PREVIEW_TEXT] for cell in kept[:PREVIEW_CELLS]]}
    if len(kept) > PREVIEW_CELLS or any(len(cell) > PREVIEW_TEXT for cell in kept):
        row["cut"] = True
    return row


def create_app(root: Path | None = None) -> FastAPI:
    store = Store(root or data_dir())
    app = FastAPI(title="ArthTrace service", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(guard.DEV_ORIGINS),  # the screens' dev server alone may read answers from another port
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(guard.LocalOnly)  # added last, so it runs first: before CORS answers anything

    def fail(exc: Exception) -> HTTPException:
        if isinstance(exc, NotFound):
            return HTTPException(404, str(exc))
        if isinstance(exc, (Conflict, ConsentMissing, DuplicateDocument)):
            return HTTPException(409, str(exc))
        return HTTPException(422, str(exc))

    def is_scan(blob: bytes) -> bool:
        """A PDF with no text on any page: a scan, which reads only through its reading (kernel/scans.py)."""
        if not pdf.is_pdf(blob):
            return False
        try:
            pdf.read(blob)
        except pdf.Scanned:
            return True
        except pdf.PdfRefused:
            return False
        return False

    def kept_reading(case_id: str, sha: str, where: str) -> scans.ScanReading | None:
        raw = store.reading(case_id, sha)
        return None if raw is None else scans.parse(raw, where)

    def scan_text(case_id: str, name: str, blob: bytes) -> tuple[str, pdf.PdfText]:
        """A scan's text from the reading the case keeps, made now by OCR when it has none: the reading is kept,
        with the scan, whether or not the file is then added, so a CA can check and correct it."""
        sha = document_id(blob)
        if store.reading(case_id, sha) is None:
            try:
                raw = scans.read(blob)
            except scans.ScanRefused as exc:
                raise HTTPException(
                    422,
                    f"{name} is a scan, a PDF of pictures with no text, and ArthTrace cannot read it on this computer: "
                    f"{exc}. A reading made with arth ocr elsewhere can be uploaded for it; nothing was added",
                ) from exc
            store.save_reading(case_id, sha, scans.dumps(raw))
        if store.scan(case_id, sha) is None:
            store.save_scan(case_id, sha, blob)
        reading = kept_reading(case_id, sha, f"case {case_id}, the reading of {name}")
        assert reading is not None
        return sha, scans.text(reading)

    def scan_texts(case_id: str | None, blob: bytes) -> dict[str, pdf.PdfText]:
        """The scan's text for the map screens, from the reading its case keeps; none for any other file."""
        if not case_id or not is_scan(blob):
            return {}
        try:
            reading = kept_reading(case_id, document_id(blob), f"case {case_id}, a reading")
        except NotFound as exc:
            raise fail(exc) from exc
        return {} if reading is None else {reading.document: scans.text(reading)}

    def case_view(case: dict) -> dict:
        """The case as the screens show it, with what each kept reading of a scan holds."""
        brief = {}
        for sha, raw in store.readings(case["id"]).items():
            reading = scans.parse(raw, f"case {case['id']}, a reading")
            low = sum(1 for page in scans.lines(reading).values() for words in page
                      if any(word[6] < scans.LOW and not word[7] for word in words))  # fmt: skip
            brief[sha] = {
                "pages": len(reading.pages),
                "words": sum(len(page.words) for page in reading.pages),
                "corrections": len(reading.corrections),
                "low_lines": low,
                "in_case": any(document["sha256"] == sha for document in case["documents"]),
            }
        return dict(case, readings=brief)

    def reading_view(case_id: str, sha: str) -> dict:
        case = store.load_case(case_id)
        reading = kept_reading(case_id, sha, f"case {case_id}, a reading")
        if reading is None:
            raise NotFound(f"case {case_id} keeps no reading of a file with that hash")
        names = [document["name"] for document in case["documents"] if document["sha256"] == sha]
        return dict(scans.summary(reading), names=names, pictures=store.scan(case_id, sha) is not None)

    def pack_of(case: dict) -> WorkflowPack:
        workflow = case.get("workflow", ITR3_FNO.id)
        if workflow not in PACKS:
            raise CaseFileError(f"case {case['id']}: the workflow {workflow!r} is not one this engine runs")
        return PACKS[workflow]

    def catalogue() -> list[dict]:
        """Every rule version a workflow can apply, once each, in the workflows' order, with the workflows
        that apply it."""
        found: dict[tuple[str, str, str], dict] = {}
        for pack in PACKS.values():
            for info in pack.rule_catalog:
                entry = found.setdefault((info.id, info.version, info.params_sha256), dict(info.to_dict(), workflows=[]))
                entry["workflows"].append(pack.id)
        return list(found.values())

    def firm_of(firm_ref: str) -> str:
        firm = firm_ref.strip()
        if not firm:
            raise HTTPException(422, "a firm reference is needed, such as the one its cases use")
        return firm

    def firm_rules(firm: str) -> dict:
        recorded = store.rule_confirmations(firm)
        listed = catalogue()
        known = {(rule["id"], rule["version"], rule["params_sha256"]) for rule in listed}
        key = lambda item: (item["rule_id"], item["version"], item["params_sha256"])  # noqa: E731
        active = {key(item): item for item in recorded if not item.get("withdrawn_at")}
        return {
            "firm_ref": firm,
            "rules": [dict(rule, confirmation=active.get((rule["id"], rule["version"], rule["params_sha256"])))
                      for rule in listed],
            "confirmations": [dict(item, in_catalogue=key(item) in known) for item in recorded],
        }  # fmt: skip

    def map_kinds() -> dict[str, dict]:
        """Every kind of document a map can read: what a map of it names, and the workflows that read it."""
        found: dict[str, dict] = {}
        for pack in PACKS.values():
            for spec in pack.maps:
                blank = {"kind": spec.kind, "fields": spec.fields, "workflows": [], "spec": spec}
                entry = found.setdefault(spec.kind, blank)
                entry["workflows"].append(pack.id)
        return found

    def checked_map(raw: object, where: str) -> StatementMap:
        """A map as a run reads it: checked by the engine, then by the workflows that read its kind."""
        statement_map = statement_maps.parse(raw, where)
        kinds = map_kinds()
        if statement_map.kind not in kinds:
            raise CaseFileError(f"{where}: no workflow reads a map of kind {statement_map.kind}; kinds: {', '.join(kinds)}")
        refused = kinds[statement_map.kind]["spec"].check(statement_map)
        if refused:
            raise CaseFileError(f"{where}: {refused}")
        return statement_map

    def firm_maps(firm_ref: str) -> tuple[StatementMap, ...]:
        """The firm's maps in use, as its uploads and runs read them."""
        listed = store.active_maps(firm_ref)
        return tuple(statement_maps.parse(item["map"], f"firm {firm_ref}, map {item['id']}") for item in listed)

    def firm_map_list(firm: str) -> dict:
        kinds = [{key: value for key, value in kind.items() if key != "spec"} for kind in map_kinds().values()]
        formats = {  # what a map may declare, as the engine reads it: the screens offer these and nothing else
            "format": statement_maps.FORMAT,
            "dates": list(statement_maps.DATE_FORMATS),
            "numbers": list(statement_maps.NUMBER_STYLES),
            "orders": list(statement_maps.ORDERS),
            "max_preamble": statement_maps.MAX_PREAMBLE,
        }
        listed = {"maps": store.active_maps(firm), "history": store.maps(firm)}
        return {"firm_ref": firm, **listed, "kinds": kinds, "formats": formats}

    def execute(case_id: str) -> dict:
        case = store.load_case(case_id)
        pack = pack_of(case)
        where = f"case {case_id}"
        check_case_refs(case["firm_ref"], case["case_ref"], case["tax_year"], where)
        if not case["documents"]:
            raise CaseFileError(f"{where}: no documents uploaded yet")
        engine_case = CaseInput(
            firm_ref=case["firm_ref"],
            case_ref=case["case_ref"],
            tax_year=case["tax_year"],
            consent=parse_consent(case["consent"], where),
            documents=tuple(document["name"] for document in case["documents"]),
            decisions=parse_decisions(case["decisions"], where),
            references=tuple(sorted((kind, reference["name"]) for kind, reference in case["references"].items())),
            ca_inputs=parse_ca_inputs(case["ca_inputs"], where),
            # The firm's sign-offs as they stand now; one covers a rule only when its version and parameters match
            rule_confirmations=parse_rule_confirmations(store.active_confirmations(case["firm_ref"]), where),
            maps=firm_maps(case["firm_ref"]),  # the run records each one that reads a file
        )
        kept = store.readings(case_id)  # each scan in the case reads through its reading
        readings = tuple(scans.parse(kept[document["sha256"]], f"{where}: the reading of {document['name']}")
                         for document in case["documents"] if document["sha256"] in kept)  # fmt: skip
        engine_case = replace(engine_case, readings=readings)
        folder = store.case_folder(case_id) / "documents"
        result = run(engine_case, pack, Ports(reader=DirectoryReader(folder), clock=SystemClock(), events=EventList()))
        run_id = result.manifest_sha256[:16]
        if not (store.runs / run_id / "service_run.json").is_file():
            checked = write_all(result, engine_case, store.runs / run_id)
            store.save_run(
                run_id,
                {
                    "id": run_id,
                    "case_id": case_id,
                    "origin": case["origin"],
                    "workflow": pack.id,
                    "created_at": _now(),
                    "manifest_sha256": result.manifest_sha256,
                    "engine": ENGINE_VERSION,
                    "formula_check": {"status": checked.status, "checked": checked.checked, "problems": checked.problems},
                },
            )
        if run_id not in case["runs"]:
            case["runs"].append(run_id)
        # Withdrawing a sign-off or a decision can give an earlier run again: that run is the case's latest now
        case["latest_run"] = run_id
        store.save_case(case)
        return summary(run_id)

    def summary(run_id: str) -> dict:
        meta = store.load_run(run_id)
        manifest = store.read_output(run_id, "manifest.json")["manifest"]
        findings = store.read_output(run_id, "findings.json")
        by_code: dict[str, int] = {}
        for finding in findings:
            by_code[finding["code"]] = by_code.get(finding["code"], 0) + 1
        excluded = set_aside_in(findings, manifest["decisions"])
        statement = None
        if manifest["pack"]["id"] == FSI_DIVIDENDS.id:
            counts, figures = dividend_figures(run_id, manifest, findings, excluded)
        elif manifest["pack"]["id"] == FUNDS_LEDGER.id:
            counts, figures, statement = ledger_figures(run_id, manifest, findings)
        elif manifest["pack"]["id"] == LEDGER_BANK.id:
            counts, figures = recon_figures(run_id, manifest, findings)
        elif manifest["pack"]["id"] == SETTLEMENT_BANK.id:
            counts, figures = settlement_figures(run_id, manifest, findings)
        elif manifest["pack"]["id"] == PAYMENT_EXECUTION.id:
            counts, figures = payment_figures(run_id, manifest, findings)
        elif manifest["pack"]["id"] == AIS_TRADES.id:
            counts, figures = ais_figures(run_id, manifest, findings)
        elif manifest["pack"]["id"] == TDS_BANK.id:
            counts, figures = tds_figures(run_id, manifest, findings)
        else:
            counts, figures = trade_figures(run_id, manifest, findings, excluded)
        body = {
            "id": run_id,
            "status": "finished",
            "case_id": meta["case_id"],
            "origin": meta["origin"],
            "workflow": manifest["pack"],
            "created_at": meta["created_at"],
            "engine": meta["engine"],
            "manifest_sha256": meta["manifest_sha256"],
            "counts": counts,
            "exceptions_by_code": by_code,
            "figures": figures,
            "references": manifest.get("references", []),
            "ca_inputs": manifest.get("ca_inputs", {}),
            "formula_check": meta["formula_check"],
            "decisions": manifest["decisions"],
            "rules": manifest["rules"],  # each rule the run applied, and who confirmed it, as the run recorded
            # where each file names its holder and whether they are one person's; None for a run made before
            "holders": manifest.get("holders"),
            "maps": manifest.get("maps", []),  # the firm's maps that read the run's files
        }
        if statement is not None:
            body["statement"] = statement
        if "foreign_tax" in manifest["computed"]:  # the credit for tax withheld abroad, by country
            body["foreign_tax"] = manifest["computed"]["foreign_tax"]
        return body

    def set_aside_in(findings: list[dict], decisions: list[dict]) -> set[str]:
        """The records the run set aside, as the CA's decisions left them (the engine's own rule)."""
        latest = {item["exception_id"]: item["decision"] for item in decisions}
        return {record for finding in findings for record in set_aside(finding["detail"], latest.get(finding["id"]))}

    def trade_figures(run_id: str, manifest: dict, findings: list[dict], excluded: set[str]) -> tuple[dict, list[dict]]:
        pnl = store.read_output(run_id, "pnl.json")
        trades = store.read_output(run_id, "trades.jsonl")
        awaiting = {rule["id"] for rule in pnl["rules"] if not rule.get("ca_confirmed")}
        figures = []
        for field, (label, rule) in FIGURES.items():
            bucket, name = field.split(".")
            figures.append(
                {
                    "id": f"{run_id}~{field}",
                    "field": field,
                    "label": label,
                    "amount": pnl["totals"][bucket][name],
                    "rule": rule,
                    "awaiting_ca_confirmation": rule in awaiting,
                }
            )
        counts = {
            "documents": len(manifest["inputs"]),
            "trades": len(trades),
            "trades_counted": len(trades) - len(excluded),
            "findings": len(findings),
            "open_positions": len(pnl["open_positions"]),
            "sales_without_purchase": len(pnl["unmatched_sales"]),
        }
        return counts, figures

    def dividend_figures(run_id: str, manifest: dict, findings: list[dict], excluded: set[str]) -> tuple[dict, list[dict]]:
        income = store.read_output(run_id, "dividends.json")
        totals = income["totals"]["dividends"]
        awaiting = any(not rule.get("ca_confirmed") for rule in income["rules"])
        figures = [
            {
                "id": f"{run_id}~dividends.gross_inr",
                "field": "dividends.gross_inr",
                "label": "Dividends from abroad, gross (INR)",
                "amount": totals["gross_inr"],
                "rule": "FSI-DIVIDENDS",
                "awaiting_ca_confirmation": awaiting,
            }
        ]
        for country, figures_here in totals["by_country"].items():
            figures.append(
                {
                    "id": f"{run_id}~dividends.country.{country}",
                    "field": f"dividends.country.{country}",
                    "label": f"Dividends from {country}, gross (INR)",
                    "amount": figures_here["gross_inr"],
                    "rule": "FSI-DIVIDENDS",
                    "awaiting_ca_confirmation": awaiting,
                }
            )
        credit = income["totals"].get("foreign_tax")  # runs made before the credit have none
        if credit is not None and credit["dividends"]:
            ftc_awaiting = not next(rule for rule in income["rules"] if rule["id"] == "FTC").get("ca_confirmed")
            for country, here in [*credit["by_country"].items(), (None, credit)]:
                field = "foreign_tax.credit_inr" if country is None else f"foreign_tax.country.{country}"
                figures.append(
                    {
                        "id": f"{run_id}~{field}",
                        "field": field,
                        "label": f"Foreign tax credit{'' if country is None else ', ' + country} (INR)",
                        "amount": here["credit_inr"],  # None while it waits for the CA's inputs
                        "rule": "FTC",
                        "awaiting_ca_confirmation": ftc_awaiting,
                    }
                )
        counts = {
            "documents": len(manifest["inputs"]),
            "reference_files": len(manifest.get("references", [])),
            "dividends": totals["count"],
            "set_aside": len(excluded),
            "findings": len(findings),
            "rates_from_an_earlier_date": totals["rates_from_an_earlier_date"],
        }
        return counts, figures

    def ledger_amounts(totals: dict) -> dict[str, str]:
        """Each ledger figure's amount: a kind's net, withdrawals as money paid out, and the balances."""
        kinds = totals["by_kind"]
        amounts = {field: kinds[field]["net"] for field in kinds}
        amounts["withdrawal"] = str(-Decimal(kinds["withdrawal"]["net"]))
        amounts.update({field: totals[field] for field in ("opening_balance", "closing_balance", "difference")})
        return amounts

    def ledger_figures(run_id: str, manifest: dict, findings: list[dict]) -> tuple[dict, list[dict], dict]:
        stored = store.read_output(run_id, "ledger.json")
        totals = stored["totals"]["ledger"]
        awaiting = any(not rule.get("ca_confirmed") for rule in stored["rules"])
        kinds = totals["by_kind"]
        amounts = ledger_amounts(totals)
        figures = [
            {
                "id": f"{run_id}~ledger.{field}",
                "field": f"ledger.{field}",
                "label": label,
                "amount": amounts[field],
                "entries": kinds[field]["count"] if field in kinds else None,
                "rule": "LEDGER-TOTALS",
                "awaiting_ca_confirmation": awaiting,
            }
            for field, label in LEDGER_FIGURES
        ]
        counts = {
            "documents": len(manifest["inputs"]),
            "entries": totals["entries"],
            "findings": len(findings),
            "balance_breaks": sum(1 for finding in findings if finding["check"]["id"] == "LEDGER-BALANCE"),
            "other": kinds["other"]["count"],
        }
        statement = {key: totals[key] for key in ("currency", "period", "dates", "other_codes")}
        return counts, figures, statement

    def recon_figures(run_id: str, manifest: dict, findings: list[dict]) -> tuple[dict, list[dict]]:
        stored = store.read_output(run_id, "recon.json")
        totals = stored["totals"]["recon"]
        awaiting = any(not rule.get("ca_confirmed") for rule in stored["rules"])
        figures = []

        def figure(field: str, label: str, amount: str, entries: int) -> None:
            figures.append({"id": f"{run_id}~recon.{field}", "field": f"recon.{field}", "label": label, "amount": amount,
                            "entries": entries, "rule": "LEDGER-BANK-TOTALS",
                            "awaiting_ca_confirmation": awaiting})  # fmt: skip

        for kind, side in (("deposit", "deposits"), ("withdrawal", "withdrawals")):
            for key, status, words in RECON_STATUSES:
                figures_here = totals[side] if status is None else totals[side][status]
                field = kind if not key else f"{kind}.{key}"
                figure(field, f"{side.capitalize()} {words}", figures_here["amount"], figures_here["count"])
        for direction, column, words in (("out", "debit", "money out"), ("in", "credit", "money in")):
            lines = [line for line in stored["bank"] if line["status"] == "not matched" and Decimal(line[column]) > 0]
            amount = totals["bank"]["not matched"][f"{column}s"]
            figure(f"bank.{direction}", f"Bank {words} not paired with the ledger", amount, len(lines))
        counts = {
            "documents": len(manifest["inputs"]),
            "ledger_movements": len(stored["ledger"]),
            "bank_lines": len(stored["bank"]),
            "pairings": totals["links"],
            "findings": len(findings),
            "missing": sum(1 for finding in findings if finding["code"] == "E15"),
            "ambiguous": sum(1 for finding in findings if finding["code"] == "E16"),
        }
        return counts, figures

    def source_of(run_id: str, raw_row_id: str) -> dict:
        row = {row["id"]: row for row in store.read_output(run_id, "raw_rows.jsonl")}[raw_row_id]
        names = {document["sha256"]: document["name"] for document in store.read_output(run_id, "documents.json")}
        return {
            "file": names.get(row["source"]["document_sha256"], ""),
            "page": row["source"]["page"],
            "row": row["source"]["row"],
            "cells": row["cells"],
        }

    def dividend_rows(run_id: str, dividend: dict) -> dict:
        """A dividend's record and its row in the statement, and, where the statement lists the tax on a row of its
        own, the row that gave its tax: the one of the same pay date, ISIN and currency."""
        rows = {"record": dividend, "source": source_of(run_id, dividend["raw_row_id"])}
        if dividend.get("tax_raw_row_id"):
            rows["tax_source"] = source_of(run_id, dividend["tax_raw_row_id"])
        return rows

    def trade_evidence(run_id: str, trade_ids: set[str]) -> list[dict]:
        trades = {trade["id"]: trade for trade in store.read_output(run_id, "trades.jsonl")}
        return [
            {"trade": trades[trade_id], "source": source_of(run_id, trades[trade_id]["raw_row_id"])}
            for trade_id in sorted(trade_ids)
        ]

    def dividend_evidence(run_id: str, value_id: str, what: str) -> dict:
        income = store.read_output(run_id, "dividends.json")
        rules = {rule["id"]: rule for rule in income["rules"]}
        awaiting = any(not rule.get("ca_confirmed") for rule in rules.values())
        totals = income["totals"]["dividends"]
        lines = {line["conversion"]: line for line in income["lines"]}
        if what == "dividends.gross_inr" or what.startswith("dividends.country."):
            country = what.removeprefix("dividends.country.") if what != "dividends.gross_inr" else None
            if country is not None and country not in totals["by_country"]:
                raise HTTPException(404, f"no figure {value_id}")
            chosen = [c for c in income["conversions"] if country is None or lines[c["id"]]["country"] == country]
            chosen.sort(key=lambda conversion: (lines[conversion["id"]]["pay_date"], conversion["id"]))
            amount = totals["gross_inr"] if country is None else totals["by_country"][country]["gross_inr"]
            records = {item["id"]: item for item in store.read_output(run_id, "dividends.jsonl")}
            keep = ("pay_date", "payer", "isin", "country", "gross", "tax_withheld")
            return {
                "value": {"id": value_id, "field": what, "label": f"Dividends from {country or 'abroad'}, gross (INR)",
                          "amount": amount},
                "rules": [rules["FSI-DIVIDENDS"], rules["FX-SBI-TT"]],
                "awaiting_ca_confirmation": awaiting,
                "conversions": [
                    dict(conversion, rupees=lines[conversion["id"]]["rupees"],
                         dividend={key: records[lines[conversion["id"]]["dividend"]][key] for key in keep})
                    for conversion in chosen
                ],
                "next": [f"{run_id}~{conversion['id']}" for conversion in chosen],
            }  # fmt: skip
        tax = income.get("foreign_tax", {"lines": [], "conversions": []})
        if what == "foreign_tax.credit_inr" or what.startswith("foreign_tax.country."):
            return credit_evidence(run_id, value_id, what, income, rules)
        found = [c for c in income["conversions"] if c["id"].startswith(what)] if len(what) >= 12 else []
        found_tax = [c for c in tax["conversions"] if c["id"].startswith(what)] if len(what) >= 12 else []
        if len(found) + len(found_tax) != 1:
            raise HTTPException(404, f"no figure or conversion {value_id}")
        rate_names = {item["sha256"]: item["name"] for item in store.read_output(run_id, "references.json")}
        if found_tax:
            return tax_evidence(run_id, value_id, found_tax[0], tax, rules, rate_names)
        conversion = found[0]
        line = lines[conversion["id"]]
        dividend = {item["id"]: item for item in store.read_output(run_id, "dividends.jsonl")}[line["dividend"]]
        rate = conversion["rate"]
        return {
            "value": {"id": value_id, "field": "conversion", "label": f"{dividend['payer']}, {dividend['pay_date']}",
                      "amount": line["rupees"]},
            "rule": rules["FX-SBI-TT"],
            "awaiting_ca_confirmation": not rules["FX-SBI-TT"].get("ca_confirmed"),
            "conversion": conversion,
            "dividend": dividend_rows(run_id, dividend),
            "rate": {"file": rate_names.get(rate["source"]["document_sha256"], ""), "row": rate["source"]["row"],
                     "date": rate["on"], "value": rate["value"]},
        }  # fmt: skip

    def credit_evidence(run_id: str, value_id: str, what: str, income: dict, rules: dict) -> dict:
        """Click 1 on a credit: the country's figures, the CA's inputs it used, and each dividend's tax."""
        credit = income["totals"].get("foreign_tax")
        country = None if what == "foreign_tax.credit_inr" else what.removeprefix("foreign_tax.country.")
        if credit is None or not credit["dividends"] or (country is not None and country not in credit["by_country"]):
            raise HTTPException(404, f"no figure {value_id}")
        here = credit if country is None else credit["by_country"][country]
        wanted = ("indian_tax_rate", f"treaty_rate.{country}")  # what one country's credit can wait for
        conversions = {item["id"]: item for item in income["foreign_tax"]["conversions"]}
        records = {item["id"]: item for item in store.read_output(run_id, "dividends.jsonl")}
        chosen = [line for line in income["foreign_tax"]["lines"] if country is None or line["country"] == country]
        keep = ("pay_date", "payer", "isin", "country", "gross", "tax_withheld")
        names = ("dividends", "income_inr", "foreign_tax_inr", "creditable_inr", "above_treaty_inr", "indian_tax_inr",
                 "credit_inr")  # fmt: skip
        return {
            "value": {"id": value_id, "field": what, "amount": here["credit_inr"],
                      "label": f"Foreign tax credit, {country or 'every country'} (INR)"},
            "rules": [rules["FTC"]],
            "awaiting_ca_confirmation": not rules["FTC"].get("ca_confirmed"),
            "figures": dict({name: here[name] for name in names}, treaty_rate=here.get("treaty_rate")),
            "indian_tax_rate": credit["indian_tax_rate"],
            "waiting_for": [name for name in credit["waiting_for"] if country is None or name in wanted],
            "statement": credit["statement"],
            "lines": [
                dict(line, conversion=conversions[line["conversion"]],
                     dividend={key: records[line["dividend"]][key] for key in keep})
                for line in chosen
            ],
            "next": [f"{run_id}~{line['conversion']}" for line in chosen],
        }  # fmt: skip

    def tax_evidence(run_id: str, value_id: str, conversion: dict, tax: dict, rules: dict, rate_names: dict) -> dict:
        """Click 2 on a dividend's tax: its line in the statement, the SBI rate for its date, and the treaty limit."""
        line = next(item for item in tax["lines"] if item["conversion"] == conversion["id"])
        dividend = {item["id"]: item for item in store.read_output(run_id, "dividends.jsonl")}[line["dividend"]]
        rate = conversion["rate"]
        return {
            "value": {"id": value_id, "field": "tax_conversion", "amount": line["rupees"],
                      "label": f"Tax withheld by {dividend['payer']}, {dividend['pay_date']}"},
            "rule": rules["FTC"],
            "awaiting_ca_confirmation": not rules["FTC"].get("ca_confirmed"),
            "conversion": conversion,
            "dividend": dividend_rows(run_id, dividend),
            "rate": {"file": rate_names.get(rate["source"]["document_sha256"], ""), "row": rate["source"]["row"],
                     "date": rate["on"], "value": rate["value"]},
            "treaty": {key: line[key] for key in ("treaty_rate", "allowed", "creditable", "creditable_rupees")},
        }  # fmt: skip

    def ledger_evidence(run_id: str, value_id: str, what: str) -> dict:
        stored = store.read_output(run_id, "ledger.json")
        rule = next(item for item in stored["rules"] if item["id"] == "LEDGER-TOTALS")
        awaiting = not rule.get("ca_confirmed")
        totals = stored["totals"]["ledger"]
        lines = stored["entries"]  # oldest first, each with the balance its entries give
        records = {item["id"]: item for item in store.read_output(run_id, "ledger_entries.jsonl")}

        def listed(line: dict) -> dict:
            record = records[line["entry"]]
            keep = ("sequence", "traded", "settled", "kind", "code", "entry_type", "reference", "voucher")
            return dict({key: record[key] for key in keep}, id=record["id"], credit=line["credit"], debit=line["debit"],
                        balance=line["balance"], expected_balance=line["expected_balance"],
                        page=record["source"]["page"], line=record["source"]["row"])  # fmt: skip

        if what.startswith("ledger."):
            field = what.removeprefix("ledger.")
            labels = dict(LEDGER_FIGURES)
            if field not in labels:
                raise HTTPException(404, f"no figure {value_id}")
            if field in totals["by_kind"]:
                chosen = [line for line in lines if line["kind"] == field]
            elif field == "opening_balance":
                chosen = lines[:1]
            elif field == "closing_balance":
                chosen = lines[-1:]
            else:  # the difference: the entries whose printed balance the entries do not give
                chosen = [line for line in lines if Decimal(line["balance"]) != Decimal(line["expected_balance"])]
            return {
                "value": {"id": value_id, "field": what, "label": labels[field], "amount": ledger_amounts(totals)[field]},
                "rule": rule,
                "awaiting_ca_confirmation": awaiting,
                "entries": [listed(line) for line in chosen],
                "next": [f"{run_id}~{line['entry']}" for line in chosen],
            }
        found = [line for line in lines if line["entry"].startswith(what)] if len(what) >= 12 else []
        if len(found) != 1:
            raise HTTPException(404, f"no figure or ledger entry {value_id}")
        line = found[0]
        index = lines.index(line)
        record = records[line["entry"]]
        before = totals["opening_balance"] if index == 0 else lines[index - 1]["balance"]
        before_is = "the balance printed after the entry before"
        if index == 0:
            before_is = "the opening balance, which this entry gives"
        return {
            "value": {"id": value_id, "field": "entry", "label": f"Entry {record['sequence']}, {record['traded']}",
                      "amount": line["balance"]},
            "rule": rule,
            "awaiting_ca_confirmation": awaiting,
            "entry": {"record": record, "source": source_of(run_id, record["raw_row_id"])},
            "balance": {
                "before": before,
                "before_is": before_is,
                "credit": line["credit"],
                "debit": line["debit"],
                "expected": line["expected_balance"],
                "printed": line["balance"],
                "difference": str(Decimal(line["balance"]) - Decimal(line["expected_balance"])),
            },
        }  # fmt: skip

    def recon_evidence(run_id: str, value_id: str, what: str) -> dict:
        stored = store.read_output(run_id, "recon.json")
        rule = next(item for item in stored["rules"] if item["id"] == "MATCH-LEDGER-BANK")
        awaiting = any(not item.get("ca_confirmed") for item in stored["rules"])
        records = {item["id"]: item for item in store.read_output(run_id, "statement_lines.jsonl")}

        def ledger_item(entry: dict) -> dict:
            return dict(entry, id=entry["entry"], place=source_of(run_id, records[entry["entry"]]["raw_row_id"]))

        def bank_item(line: dict) -> dict:
            return dict(line, id=line["line"], place=source_of(run_id, records[line["line"]]["raw_row_id"]))

        if what.startswith("recon."):
            figure = next((item for item in recon_figures(run_id, store.read_output(run_id, "manifest.json")["manifest"],
                                                          [])[1] if item["field"] == what), None)  # fmt: skip
            if figure is None:
                raise HTTPException(404, f"no figure {value_id}")
            field = what.removeprefix("recon.")
            if field.startswith("bank."):
                column = "debit" if field == "bank.out" else "credit"
                chosen = [bank_item(line) for line in stored["bank"]
                          if line["status"] == "not matched" and Decimal(line[column]) > 0]  # fmt: skip
            else:
                kind, _, key = field.partition(".")
                status = dict((name, words) for name, words, _ in RECON_STATUSES)[key]
                chosen = [ledger_item(entry) for entry in stored["ledger"]
                          if entry["kind"] == kind and (status is None or entry["status"] == status)]  # fmt: skip
            return {
                "value": {"id": value_id, "field": what, "label": figure["label"], "amount": figure["amount"]},
                "rule": rule,
                "awaiting_ca_confirmation": awaiting,
                "lines": chosen,
                "next": [f"{run_id}~{item['id']}" for item in chosen],
            }
        listed = [("ledger", entry["entry"], entry) for entry in stored["ledger"]]
        listed += [("bank", line["line"], line) for line in stored["bank"]]
        found = [item for item in listed if item[1].startswith(what)] if len(what) >= 12 else []
        if len(found) != 1:
            raise HTTPException(404, f"no figure or statement line {value_id}")
        side, record_id, item = found[0]
        link = next((link for link in stored["links"] if record_id in link["left"] + link["right"]), None)
        ambiguity = next((group for group in stored["ambiguities"] if record_id in group["left"] + group["right"]), None)
        alone = {"left": [record_id] if side == "ledger" else [], "right": [record_id] if side == "bank" else []}
        group = link or ambiguity or alone
        ledger_lines = {entry["entry"]: entry for entry in stored["ledger"]}
        bank_lines = {line["line"]: line for line in stored["bank"]}
        if item["status"] == "missing from the bank":
            said = f"no bank line of the same amount within {stored['totals']['recon']['days']} days (exception E15)"
        elif item["status"] == "ambiguous":
            said = "these lines could pair more than one way, so the engine paired none (exception E16)"
        elif item["status"] == "matched":
            said = f"paired by {rule['id']}: the same amount, {link['kind'].replace('_', ' ')}"
        else:
            said = "no ledger deposit or withdrawal pairs with this bank line"
        label = (f"{item['kind'].capitalize()} of {item['amount']} on {item['traded']}" if side == "ledger"
                 else f"{item['narration']}, {item['posted']}")  # fmt: skip
        moved = item["amount"] if side == "ledger" else (item["credit"] if Decimal(item["credit"]) else item["debit"])
        return {
            "value": {"id": value_id, "field": "line", "label": label, "amount": moved},
            "rule": rule,
            "awaiting_ca_confirmation": awaiting,
            "status": item["status"],
            "said": said,
            "link": link,
            "ledger": sorted((ledger_item(ledger_lines[record]) for record in group["left"] if record in ledger_lines),
                             key=lambda entry: entry["sequence"]),
            "bank": sorted((bank_item(bank_lines[record]) for record in group["right"] if record in bank_lines),
                           key=lambda line: (line["posted"], line["place"]["file"], line["sequence"])),
        }  # fmt: skip

    def settlement_lines(run_id: str) -> list[dict]:
        """The settlement report's lines, as the run stored them, in report order."""
        lines = [item for item in store.read_output(run_id, "statement_lines.jsonl") if "entity_id" in item]
        return sorted(lines, key=lambda line: line["sequence"])

    def line_off(line: dict) -> bool:
        """Whether a line's credit or debit does not follow from its amount, fee and tax (E20)."""
        amount, fee, tax = (Decimal(line[key]["amount"]) for key in ("amount", "fee", "tax"))
        debit, credit = Decimal(line["debit"]["amount"]), Decimal(line["credit"]["amount"])
        takes = line["type"] in ("refund", "chargeback") or (line["type"] == "adjustment" and debit > 0)
        return credit - debit != (-(amount + fee + tax) if takes else amount - fee - tax)

    def flow_lines(lines: list[dict], key: str) -> list[dict]:
        """The lines a figure of how the money flowed is made of."""
        chosen = {
            "payments": lambda line: line["type"] == "payment",
            "fees": lambda line: Decimal(line["fee"]["amount"]) > 0,
            "tax": lambda line: Decimal(line["tax"]["amount"]) > 0,
            "refunds": lambda line: line["type"] == "refund",
            "chargebacks": lambda line: line["type"] == "chargeback",
            "adjustments_in": lambda line: line["type"] == "adjustment" and Decimal(line["debit"]["amount"]) == 0,
            "adjustments_out": lambda line: line["type"] == "adjustment" and Decimal(line["debit"]["amount"]) > 0,
            "difference": line_off,
        }.get(key, lambda line: True)
        return [line for line in lines if chosen(line)]

    def settlement_figures(run_id: str, manifest: dict, findings: list[dict]) -> tuple[dict, list[dict]]:
        stored = store.read_output(run_id, "settlements.json")
        totals = stored["totals"]["settlements"]
        awaiting = any(not rule.get("ca_confirmed") for rule in stored["rules"])
        lines = settlement_lines(run_id)
        figures = []

        def figure(field: str, label: str, amount: str, entries: int) -> None:
            figures.append({"id": f"{run_id}~settlements.{field}", "field": f"settlements.{field}", "label": label,
                            "amount": amount, "entries": entries, "rule": "SETTLEMENT-BANK-TOTALS",
                            "awaiting_ca_confirmation": awaiting})  # fmt: skip

        for key, label in SETTLEMENT_FLOW:
            figure(f"flow.{key}", label, totals["flow"][key], len(flow_lines(lines, key)))
        for key, status, label in SETTLEMENT_STATUSES:
            found = totals["settlements"][status]
            figure(f"settlement.{key}", label, found["net"], found["count"])
        unpaired = [line for line in stored["bank"] if line["status"] == "not matched" and Decimal(line["credit"]) > 0]
        figure("bank.in", "Bank money in not paired with a settlement", totals["bank"]["not matched"]["credits"],
               len(unpaired))  # fmt: skip
        codes = [finding["code"] for finding in findings]
        counts = {
            "documents": len(manifest["inputs"]),
            "report_lines": len(lines),
            "settlements": len(stored["settlements"]),
            "bank_lines": len(stored["bank"]),
            "pairings": totals["links"],
            "findings": len(findings),
            "short": codes.count("E22"),
            "missing": codes.count("E15"),
            "ambiguous": codes.count("E16"),
            "disagree": codes.count("E21"),
            "lines_off": codes.count("E20"),
            "not_settled": totals["not_settled"]["count"],
            "pending": codes.count("E23"),
        }
        return counts, figures

    def settlement_evidence(run_id: str, value_id: str, what: str) -> dict:
        stored = store.read_output(run_id, "settlements.json")
        rule = next(item for item in stored["rules"] if item["id"] == "MATCH-SETTLEMENT-BANK")
        awaiting = any(not item.get("ca_confirmed") for item in stored["rules"])
        days = stored["totals"]["settlements"]["days"]
        lines = settlement_lines(run_id)
        records = {item["id"]: item for item in store.read_output(run_id, "statement_lines.jsonl")}
        settlements = {item["settlement"]: item for item in stored["settlements"]}
        settlement_of = {line_id: item for item in stored["settlements"] for line_id in item["line_ids"]}
        bank_lines = {line["line"]: line for line in stored["bank"]}
        sides = {"left": "Report", "right": "Bank"}

        def line_item(line: dict) -> dict:
            settled = settlement_of.get(line["id"])
            return {"id": line["id"], "sequence": line["sequence"], "status": "settled" if settled else "not settled",
                    "link": settled["link"] if settled else None, "place": source_of(run_id, line["raw_row_id"]),
                    "kind": f"{line['type']} {line['entity_id']}", "traded": line["created_on"],
                    "amount": line["amount"]["amount"]}  # fmt: skip

        def settlement_item(item: dict) -> dict:
            first = records[item["line_ids"][0]]
            return {"id": item["settlement"], "sequence": list(settlements).index(item["settlement"]) + 1,
                    "status": item["status"], "link": item["link"], "place": source_of(run_id, first["raw_row_id"]),
                    "kind": f"Settlement {item['settlement_id']}", "posted": item["settled_on"], "amount": item["net"]}  # fmt: skip

        def bank_item(line: dict) -> dict:
            return dict(line, id=line["line"], place=source_of(run_id, records[line["line"]]["raw_row_id"]))

        if what.startswith("settlements."):
            figure = next((item for item in settlement_figures(run_id, store.read_output(run_id, "manifest.json")["manifest"],
                                                               [])[1] if item["field"] == what), None)  # fmt: skip
            if figure is None:
                raise HTTPException(404, f"no figure {value_id}")
            group, _, key = what.removeprefix("settlements.").partition(".")
            if group == "flow":
                chosen = [line_item(line) for line in flow_lines(lines, key)]
                ids = [settlement_of[item["id"]]["settlement"] if item["id"] in settlement_of else item["id"] for item in chosen]
            elif group == "settlement":
                status = next(status for name, status, _ in SETTLEMENT_STATUSES if name == key)
                chosen = [settlement_item(item) for item in stored["settlements"] if item["status"] == status]
                ids = [item["id"] for item in chosen]
            else:
                chosen = [bank_item(line) for line in stored["bank"]
                          if line["status"] == "not matched" and Decimal(line["credit"]) > 0]  # fmt: skip
                ids = [item["id"] for item in chosen]
            return {
                "value": {"id": value_id, "field": what, "label": figure["label"], "amount": figure["amount"]},
                "rule": rule,
                "awaiting_ca_confirmation": awaiting,
                "lines": chosen,
                "next": [f"{run_id}~{record_id}" for record_id in ids],
            }
        found = [record_id for record_id in [*settlements, *(line["id"] for line in lines), *bank_lines]
                 if record_id.startswith(what)] if len(what) >= 12 else []  # fmt: skip
        if len(found) != 1:
            raise HTTPException(404, f"no figure, settlement or line {value_id}")
        record_id = found[0]
        if record_id in settlement_of:  # a settled line: its settlement
            record_id = settlement_of[record_id]["settlement"]
        link = next((link for link in stored["links"] if record_id in link["left"] + link["right"]), None)
        ambiguity = next((group for group in stored["ambiguities"] if record_id in group["left"] + group["right"]), None)
        if record_id in bank_lines and (link or ambiguity):  # a paired bank line: what it paired with
            record_id = (link or ambiguity)["left"][0]
        if record_id in settlements:
            item = settlements[record_id]
            group = link or ambiguity or {"left": [record_id], "right": []}
            held = [settlements[key] for key in group["left"] if key in settlements]
            report = [line_item(records[line_id]) for settlement in held for line_id in settlement["line_ids"]]
            bank = sorted((bank_item(bank_lines[key]) for key in group["right"] if key in bank_lines),
                          key=lambda line: (line["posted"], line["place"]["file"], line["sequence"]))  # fmt: skip
            difference = Decimal(item["difference"])
            said = {
                "matched": (f"paired by {rule['id']}: the bank line prints the settlement's UTR {item['utr']}"
                            if item["paired_by"] == "UTR"
                            else f"paired by {rule['id']}: the same amount, posted within {days} days"),
                "credited short": f"the bank line prints the settlement's UTR, and the bank paid {abs(difference)} less "
                                  "than the settlement (exception E22)",
                "credited over": f"the bank line prints the settlement's UTR, and the bank paid {abs(difference)} more "
                                 "than the settlement (exception E22)",
                "missing from the bank": f"no bank line prints its UTR, and none of its amount is posted within {days} "
                                         "days (exception E15)",
                "ambiguous": "these lines could pair more than one way, so the engine paired none (exception E16)",
                "lines disagree": "its lines disagree on its UTR or date, so the engine did not match it (exception E21)",
                "nothing to pay": "its lines net to nothing, so there is no bank line to find",
            }[item["status"]]  # fmt: skip
            label, amount, status = f"Settlement {item['settlement_id']}, settled {item['settled_on']}", item["net"], item["status"]
        elif record_id in bank_lines:
            line = bank_lines[record_id]
            report, bank = [], [bank_item(line)]
            said, status = "no settlement pairs with this bank line", line["status"]
            label = f"{line['narration']}, {line['posted']}"
            amount = line["credit"] if Decimal(line["credit"]) else line["debit"]
        else:  # a line not settled yet
            line = records[record_id]
            report, bank = [line_item(line)], []
            said, status = "not settled yet: it comes out of a later settlement", "not settled"
            label, amount = f"{line['type'].capitalize()} {line['entity_id']}, {line['created_on']}", line["amount"]["amount"]
        return {
            "value": {"id": value_id, "field": "line", "label": label, "amount": amount},
            "rule": rule,
            "awaiting_ca_confirmation": awaiting,
            "status": status,
            "said": said,
            "link": link,
            "sides": sides,
            "report": report,
            "bank": bank,
        }

    def payment_chosen(stored: dict, group: str, key: str) -> tuple[list[dict], list[dict]]:
        """The approved payments and the bank's lines a figure is made of, in the order payments.json gives them."""
        payments, lines = stored["payments"], stored["lines"]
        statuses = {"approved": None, "not_paid": "not paid", "not_due": "not due yet", "held": "ambiguous",
                    "paid_again": "paid more than once"}  # fmt: skip
        if group == "flow" and key in statuses:
            return [item for item in payments if statuses[key] is None or item["status"] == statuses[key]], []
        if group == "flow" and key == "differences":
            return [item for item in payments if Decimal(item["difference"]) != 0], []
        if group == "flow":
            chosen = {"not_approved": lambda line: line["status"] == "not approved",
                      "held_lines": lambda line: line["status"] == "ambiguous",
                      "paid": lambda line: line["bank_status"] == "paid"}[key]  # fmt: skip
            return [], [line for line in lines if chosen(line)]
        if group == "payment":
            status = next(status for name, status, _ in PAYMENT_STATUSES if name == key)
            return [item for item in payments if item["status"] == status], []
        return [], [line for line in lines if line["bank_status"] == key]

    def payment_figures(run_id: str, manifest: dict, findings: list[dict]) -> tuple[dict, list[dict]]:
        stored = store.read_output(run_id, "payments.json")
        totals = stored["totals"]["payments"]
        awaiting = any(not rule.get("ca_confirmed") for rule in stored["rules"])
        figures = []

        def figure(group: str, key: str, label: str, amount: str) -> None:
            payments, lines = payment_chosen(stored, group, key)
            figures.append({"id": f"{run_id}~payments.{group}.{key}", "field": f"payments.{group}.{key}", "label": label,
                            "amount": amount, "entries": len(payments) + len(lines), "rule": "PAYMENT-EXECUTION-TOTALS",
                            "awaiting_ca_confirmation": awaiting})  # fmt: skip

        for key, label in PAYMENT_FLOW:
            figure("flow", key, label, totals["flow"][key])
        for key, status, label in PAYMENT_STATUSES:
            figure("payment", key, label, totals["approved"][status]["amount"])
        for key, label in PAYMENT_LINES:
            figure("line", key, label, totals["lines"][key]["amount"])
        codes = [finding["code"] for finding in findings]
        named = (("preparer", "E24"), ("not_approved", "E25"), ("beneficiary", "E26"), ("amount", "E27"), ("twice", "E28"),
                 ("not_paid", "E29"), ("window", "E30"), ("before", "E31"), ("source", "E32"), ("ambiguous", "E16"))  # fmt: skip
        counts = {
            "documents": len(manifest["inputs"]),
            "approved": len(stored["payments"]),
            "bank_lines": len(stored["lines"]),
            "pairings": totals["links"],
            "findings": len(findings),
            "paid_as_approved": totals["approved"]["paid as approved"]["count"],
            "not_due": totals["approved"]["not due yet"]["count"],
            **{name: codes.count(code) for name, code in named},
        }
        return counts, figures

    def payment_evidence(run_id: str, value_id: str, what: str) -> dict:
        stored = store.read_output(run_id, "payments.json")
        rule = next(item for item in stored["rules"] if item["id"] == "MATCH-PAYMENT-EXECUTION")
        awaiting = any(not item.get("ca_confirmed") for item in stored["rules"])
        records = {item["id"]: item for item in store.read_output(run_id, "payment_records.jsonl")}
        payments = {item["payment"]: item for item in stored["payments"]}
        lines = {item["line"]: item for item in stored["lines"]}
        order = {record_id: index for index, record_id in enumerate(payments, start=1)}
        sides = {"left": "Approved", "right": "Bank report"}

        def payment_item(item: dict) -> dict:
            return {"id": item["payment"], "sequence": order[item["payment"]], "status": item["status"],
                    "link": item["link"], "place": source_of(run_id, records[item["payment"]]["raw_row_id"]),
                    "kind": f"{item['payment_id']} to {item['beneficiary']}", "traded": item["approved_on"],
                    "amount": item["amount"]}  # fmt: skip

        def line_item(item: dict) -> dict:
            whom = item["beneficiary"] or "a beneficiary the report does not name"
            reason = f" ({item['reason']})" if item["reason"] else ""
            return {"id": item["line"], "sequence": item["sequence"], "status": item["status"], "link": item["link"],
                    "place": source_of(run_id, records[item["line"]]["raw_row_id"]), "posted": item["executed_on"],
                    "narration": f"{item['bank_status'].capitalize()} to {whom}, account {item['account']}{reason}",
                    "reference": item["bank_reference"], "amount": item["amount"]}  # fmt: skip

        def by_date(items: list[dict]) -> list[dict]:
            return sorted(items, key=lambda line: (line["posted"], line["place"]["file"], line["sequence"]))

        if what.startswith("payments."):
            listed = payment_figures(run_id, store.read_output(run_id, "manifest.json")["manifest"], [])[1]
            figure = next((item for item in listed if item["field"] == what), None)
            if figure is None:
                raise HTTPException(404, f"no figure {value_id}")
            group, _, key = what.removeprefix("payments.").partition(".")
            chosen_payments, chosen_lines = payment_chosen(stored, group, key)
            chosen = [payment_item(item) for item in chosen_payments] + [line_item(line) for line in chosen_lines]
            return {
                "value": {"id": value_id, "field": what, "label": figure["label"], "amount": figure["amount"]},
                "rule": rule,
                "awaiting_ca_confirmation": awaiting,
                "lines": chosen,
                "next": [f"{run_id}~{item['id']}" for item in chosen],
            }
        found = [record_id for record_id in [*payments, *lines] if record_id.startswith(what)] if len(what) >= 12 else []
        if len(found) != 1:
            raise HTTPException(404, f"no figure, approved payment or bank line {value_id}")
        record_id = found[0]
        ambiguity = next((group for group in stored["ambiguities"] if record_id in group["left"] + group["right"]), None)
        if record_id in lines and lines[record_id]["payment"]:  # a line paired with an approved payment: that payment
            record_id = lines[record_id]["payment"]
        elif record_id in lines and ambiguity:  # a line that could pair more than one way: what it could pair with
            record_id = ambiguity["left"][0]
        link = next((link for link in stored["links"] if record_id in link["left"] + link["right"]), None)
        if record_id in payments:
            item = payments[record_id]
            held = item["status"] == "ambiguous" and ambiguity is not None
            approved = [payment_item(payments[key]) for key in (ambiguity["left"] if held else [record_id])]
            bank = by_date([line_item(lines[key]) for key in (ambiguity["right"] if held else item["line_ids"])])
            codes = sorted({finding["code"] for finding in store.read_output(run_id, "findings.json")
                            if record_id in finding["record_ids"]})  # fmt: skip
            by_account = item["paired_by"] == "account and amount"
            said = {
                "paid as approved": (f"paired by {rule['id']}: no payment id the list approved, but the approved account "
                                     "and bank code, exactly the approved amount, on a day its approval covers"
                                     if by_account else f"paired by {rule['id']}: the bank's line gives back its payment "
                                     f"id {item['payment_id']}, and the bank paid it as approved"),
                "paid with differences": "paid, but not as approved: "
                + "; ".join(words for code, words in PAYMENT_DIFFERENCES.items() if code in codes),
                "paid more than once": f"the bank paid it {item['paid_lines']} times for one approval (exception E28)",
                "not paid": "no paid line in the bank's report by the end of its window (exception E29)",
                "not due yet": (f"its window runs to {item['pay_until']}, after the bank's report ends on "
                                f"{stored['totals']['payments']['runs_to']}: not due yet"),
                "ambiguous": "these could pair more than one way by account and amount, so the engine paired none "
                             "(exception E16)",
            }[item["status"]]  # fmt: skip
            if "E24" in codes:
                said += "; it was approved by the person who prepared it (exception E24)"
            label, amount, status = f"Payment {item['payment_id']} to {item['beneficiary']}", item["amount"], item["status"]
            paired_by = item["paired_by"]
        else:  # a line no approved payment pairs with
            line = lines[record_id]
            approved, bank = [], [line_item(line)]
            said = {
                "not approved": ("no approved payment pairs with this line: not by payment id, nor by account and amount "
                                 "on a day an approval covers (exception E25)"),
                "rejected": "the bank rejected it, so no money left; it gives no payment id the approved list has",
                "returned": "the bank returned it, so the money came back; it gives no payment id the approved list has",
            }[line["status"]]  # fmt: skip
            label = f"{line['beneficiary'] or 'A payment'} on {line['executed_on']}"
            amount, status, paired_by = line["amount"], line["status"], ""
        return {
            "value": {"id": value_id, "field": "line", "label": label, "amount": amount},
            "rule": rule,
            "awaiting_ca_confirmation": awaiting,
            "status": status,
            "said": said,
            "link": link,
            "paired_by": paired_by,
            "sides": sides,
            "report": approved,
            "bank": bank,
        }

    def ais_chosen(stored: dict, side: str, status: str | None) -> list[dict]:
        """The AIS's sales or the tradebooks' delivery sales a figure is made of, in the order ais.json gives them."""
        items = stored["ais"] if side == "ais" else stored["delivery_sales"]
        return [item for item in items if status is None or item["status"] == status]

    def ais_figures(run_id: str, manifest: dict, findings: list[dict]) -> tuple[dict, list[dict]]:
        stored = store.read_output(run_id, "ais.json")
        totals = stored["totals"]["ais"]
        awaiting = any(not rule.get("ca_confirmed") for rule in stored["rules"])
        amounts = {
            ("flow", "stated"): totals["ais"]["sales"]["consideration"],
            ("flow", "found"): totals["ais"]["found"]["consideration"],
            ("flow", "not_in_files"): totals["ais"]["not in the files"]["consideration"],
            ("flow", "ambiguous"): totals["ais"]["ambiguous"]["consideration"],
            ("trades", "delivered"): totals["trades"]["delivery_sales"]["value"],
            ("trades", "found"): totals["trades"]["found"]["value"],
            ("trades", "not_in_ais"): totals["trades"]["not in the AIS"]["value"],
            ("found", "difference"): totals["found"]["difference"],
        }
        figures = [
            {"id": f"{run_id}~ais.{group}.{key}", "field": f"ais.{group}.{key}", "label": label,
             "amount": amounts[(group, key)], "entries": len(ais_chosen(stored, side, status)), "rule": "AIS-TRADES-TOTALS",
             "awaiting_ca_confirmation": awaiting}
            for group, key, label, side, status in AIS_FIGURES
        ]  # fmt: skip
        codes = [finding["code"] for finding in findings]
        counts = {
            "documents": len(manifest["inputs"]),
            "ais_sales": len(stored["ais"]),
            "delivery_sales": len(stored["delivery_sales"]),
            "pairings": totals["found"]["pairs"],
            "findings": len(findings),
            "not_in_files": codes.count("E33"),
            "not_in_ais": codes.count("E34"),
            "ambiguous": codes.count("E16"),
            "fund_units": totals["ais"]["fund_units"]["count"],
        }
        return counts, figures

    def ais_evidence(run_id: str, value_id: str, what: str) -> dict:
        stored = store.read_output(run_id, "ais.json")
        rule = next(item for item in stored["rules"] if item["id"] == "MATCH-AIS-TRADES")
        awaiting = any(not item.get("ca_confirmed") for item in stored["rules"])
        records = {item["id"]: item for item in store.read_output(run_id, "sale_records.jsonl")}
        listed = {item["sale"]: item for item in stored["ais"]}
        delivered = {item["id"]: item for item in stored["delivery_sales"]}
        order = {record_id: index for index, record_id in enumerate([*listed, *delivered], start=1)}
        link_of = {record_id: link for link in stored["links"] for record_id in link["left"] + link["right"]}
        sides = {"left": "AIS", "right": "Tradebook"}

        def ais_item(item: dict) -> dict:
            named = f" ({item['security']})" if item["security"] else ""
            return {"id": item["sale"], "sequence": order[item["sale"]], "status": item["status"],
                    "link": link_of.get(item["sale"], {}).get("id"), "place": source_of(run_id, records[item["sale"]]["raw_row_id"]),
                    "kind": f"{item['quantity']} of {item['isin']}{named}", "traded": item["sold_on"],
                    "amount": item["consideration"]}  # fmt: skip

        def sale_item(item: dict) -> dict:
            first = records[item["trades"][0]]
            return {"id": item["id"], "sequence": order[item["id"]], "status": item["status"],
                    "link": link_of.get(item["id"], {}).get("id"), "place": source_of(run_id, first["raw_row_id"]),
                    "kind": f"{item['quantity']} {item['symbol']} delivered out of the account", "traded": item["sold_on"],
                    "amount": item["value"]}  # fmt: skip

        def paisa(value: Decimal) -> Decimal:  # at two places when that loses no digit
            return value.quantize(Decimal("0.01")) if value == value.quantize(Decimal("0.01")) else value

        def trade_item(trade_id: str, status: str) -> dict:
            trade = records[trade_id]
            price = paisa(Decimal(str(trade["price"])))
            value = paisa(Decimal(str(trade["quantity"])) * price)
            return {"id": trade_id, "sequence": order.get(trade_id, 0), "status": status, "link": None,
                    "place": source_of(run_id, trade["raw_row_id"]),
                    "narration": f"Sold {trade['quantity']} {trade['symbol']} at {price}, trade {trade['trade_id']}",
                    "posted": trade["trade_date"], "amount": str(value)}  # fmt: skip

        if what.startswith("ais."):
            figure = next((item for item in ais_figures(run_id, store.read_output(run_id, "manifest.json")["manifest"], [])[1]
                           if item["field"] == what), None)  # fmt: skip
            if figure is None:
                raise HTTPException(404, f"no figure {value_id}")
            group, _, key = what.removeprefix("ais.").partition(".")
            _, _, _, side, status = next(spec for spec in AIS_FIGURES if spec[0] == group and spec[1] == key)
            chosen = [ais_item(item) if side == "ais" else sale_item(item) for item in ais_chosen(stored, side, status)]
            return {
                "value": {"id": value_id, "field": what, "label": figure["label"], "amount": figure["amount"]},
                "rule": rule,
                "awaiting_ca_confirmation": awaiting,
                "lines": chosen,
                "next": [f"{run_id}~{item['id']}" for item in chosen],
            }
        found = [record_id for record_id in [*listed, *delivered] if record_id.startswith(what)] if len(what) >= 12 else []
        if len(found) != 1:
            raise HTTPException(404, f"no figure, AIS sale or delivery sale {value_id}")
        record_id = found[0]
        link = link_of.get(record_id)
        ambiguity = next((group for group in stored["ambiguities"] if record_id in group["left"] + group["right"]), None)
        members = (link["left"] + link["right"]) if link else (ambiguity["left"] + ambiguity["right"]) if ambiguity else [record_id]
        ais_side = [ais_item(listed[key]) for key in members if key in listed]
        trade_side = [trade_item(trade, delivered[key]["status"]) for key in members if key in delivered
                      for trade in delivered[key]["trades"]]  # fmt: skip
        if record_id in listed:
            item = listed[record_id]
            label, amount, status = f"AIS sale of {item['quantity']} of {item['isin']} on {item['sold_on']}", item["consideration"], item["status"]
            partner = delivered.get(item["found_as"] or "")
            said = {
                "found": (f"paired by {rule['id']}: the tradebooks deliver exactly {item['quantity']} of {item['isin']} out "
                          f"of the account on {partner['sold_on'] if partner else ''}, within "
                          f"{stored['totals']['ais']['days']} days of the AIS's date; the AIS's value less the trades' is "
                          f"{item['difference']}, often the AIS's estimate at a day's price"),
                "not in the files": ("no tradebook in the case shows a delivery sale of this ISIN and quantity within "
                                     f"{stored['totals']['ais']['days']} days (exception E33)"),
                "ambiguous": "these could pair more than one way by ISIN and quantity, so the engine paired none (exception E16)",
            }[status]  # fmt: skip
        else:
            item = delivered[record_id]
            label, amount, status = f"{item['quantity']} {item['symbol']} delivered on {item['sold_on']}", item["value"], item["status"]
            said = {
                "found": f"paired by {rule['id']} with the AIS's sale of the same ISIN and quantity",
                "not in the AIS": ("the AIS lists no sale of this ISIN and quantity within "
                                   f"{stored['totals']['ais']['days']} days (exception E34): it may not carry it yet"),
                "ambiguous": "these could pair more than one way by ISIN and quantity, so the engine paired none (exception E16)",
                "no ISIN": "the tradebook gives no ISIN for these trades, so they cannot be compared with the AIS",
            }[status]  # fmt: skip
        return {
            "value": {"id": value_id, "field": "line", "label": label, "amount": amount},
            "rule": rule,
            "awaiting_ca_confirmation": awaiting,
            "status": status,
            "said": said,
            "link": link,
            "paired_by": "ISIN and quantity" if link else "",
            "sides": sides,
            "report": ais_side,
            "bank": trade_side,
        }

    def tds_chosen(stored: dict, field: str | None, value: str | None) -> list[dict]:
        """The lines of tax deducted a figure is made of, in the order tds.json gives them."""
        if field is None:
            return list(stored["lines"])
        if field == "short":
            return [line for line in stored["lines"] if line["tds_deposited"] is not None
                    and Decimal(line["tds_deposited"]) < Decimal(line["tax_deducted"])]  # fmt: skip
        return [line for line in stored["lines"] if line[field] == value]

    def tds_figures(run_id: str, manifest: dict, findings: list[dict]) -> tuple[dict, list[dict]]:
        stored = store.read_output(run_id, "tds.json")
        totals = stored["totals"]["tds"]
        awaiting = any(not rule.get("ca_confirmed") for rule in stored["rules"])
        amounts = {
            ("tax", "deducted"): totals["lines"]["tax_deducted"],
            ("tax", "deposited"): totals["lines"]["tds_deposited"],
            ("tax", "final"): totals["status"]["final"]["tds_deposited"],
            ("tax", "not_final"): totals["status"]["not final"]["tax_deducted"],
            ("tax", "not_deposited"): totals["short"]["difference"],
            ("income", "interest"): totals["kinds"]["interest"]["amount_paid"],
            ("income", "dividend"): totals["kinds"]["dividend"]["amount_paid"],
            ("income", "other"): totals["kinds"]["other"]["amount_paid"],
            ("bank", "found"): totals["bank"]["found"]["net"],
            ("bank", "no_credit"): totals["bank"]["no bank credit"]["net"],
            ("bank", "ambiguous"): totals["bank"]["ambiguous"]["net"],
        }
        figures = [
            {"id": f"{run_id}~tds.{group}.{key}", "field": f"tds.{group}.{key}", "label": label,
             "amount": amounts[(group, key)], "entries": len(tds_chosen(stored, field, value)), "rule": "TDS-BANK-TOTALS",
             "awaiting_ca_confirmation": awaiting}
            for group, key, label, field, value in TDS_FIGURES
        ]  # fmt: skip
        codes = [finding["code"] for finding in findings]
        compared = sum(totals["bank"][state]["count"] for state in ("found", "no bank credit", "ambiguous"))
        counts = {
            "documents": len(manifest["inputs"]),
            "tds_lines": totals["lines"]["count"],
            "deductors": len(totals["deductors"]),
            "compared": compared,
            "pairings": totals["bank"]["found"]["count"],
            "findings": len(findings),
            "not_final": codes.count("E35"),
            "no_bank_credit": codes.count("E36"),
            "ambiguous": codes.count("E16"),
        }
        return counts, figures

    def tds_evidence(run_id: str, value_id: str, what: str) -> dict:
        stored = store.read_output(run_id, "tds.json")
        rule = next(item for item in stored["rules"] if item["id"] == "MATCH-TDS-BANK")
        awaiting = any(not item.get("ca_confirmed") for item in stored["rules"])
        days = stored["totals"]["tds"]["days"]
        records = {item["id"]: item for item in store.read_output(run_id, "statement_lines.jsonl")}
        listed = {item["line"]: item for item in stored["lines"]}
        bank_lines = {item["line"]: item for item in stored["bank"]}
        link_of = {record_id: link for link in stored["links"] for record_id in link["left"] + link["right"]}
        sides = {"left": "Form 26AS", "right": "Bank"}
        statuses = {"U": "unmatched", "P": "provisional", "O": "overbooked"}

        def paid_words(item: dict) -> str:
            what = {"interest": "interest from", "dividend": "dividend from"}.get(item["kind"], "paid by")
            return (f"{item['amount_paid']} {what} {item['deductor']}, less {item['tax_deducted']} tax "
                    f"(section {item['section']})")  # fmt: skip

        def line_item(item: dict) -> dict:
            return {"id": item["line"], "sequence": item["sequence"], "status": item["bank"],
                    "link": link_of.get(item["line"], {}).get("id"), "place": source_of(run_id, records[item["line"]]["raw_row_id"]),
                    "kind": paid_words(item), "traded": item["paid_on"], "amount": item["net"]}  # fmt: skip

        def bank_item(line: dict) -> dict:
            return dict(line, id=line["line"], link=link_of.get(line["line"], {}).get("id"),
                        place=source_of(run_id, records[line["line"]]["raw_row_id"]))  # fmt: skip

        if what.startswith("tds."):
            figure = next((item for item in tds_figures(run_id, store.read_output(run_id, "manifest.json")["manifest"], [])[1]
                           if item["field"] == what), None)  # fmt: skip
            if figure is None:
                raise HTTPException(404, f"no figure {value_id}")
            group, _, key = what.removeprefix("tds.").partition(".")
            _, _, _, field, value = next(spec for spec in TDS_FIGURES if spec[0] == group and spec[1] == key)
            chosen = [line_item(item) for item in tds_chosen(stored, field, value)]
            return {
                "value": {"id": value_id, "field": what, "label": figure["label"], "amount": figure["amount"]},
                "rule": rule,
                "awaiting_ca_confirmation": awaiting,
                "lines": chosen,
                "next": [f"{run_id}~{item['id']}" for item in chosen],
            }
        found = [record_id for record_id in [*listed, *bank_lines] if record_id.startswith(what)] if len(what) >= 12 else []
        if len(found) != 1:
            raise HTTPException(404, f"no figure, line of tax deducted or bank line {value_id}")
        record_id = found[0]
        link = link_of.get(record_id)
        ambiguity = next((group for group in stored["ambiguities"] if record_id in group["left"] + group["right"]), None)
        if record_id in bank_lines and (link or ambiguity):  # a paired bank credit: the line it paired with
            record_id = (link or ambiguity)["left"][0]
        if record_id in bank_lines:
            line = bank_lines[record_id]
            return {
                "value": {"id": value_id, "field": "line", "label": f"{line['narration']}, {line['posted']}",
                          "amount": line["credit"] if Decimal(line["credit"]) else line["debit"]},
                "rule": rule,
                "awaiting_ca_confirmation": awaiting,
                "status": line["status"],
                "said": "no line of Form 26AS pairs with this bank line",
                "link": None,
                "paired_by": "",
                "sides": sides,
                "report": [],
                "bank": [bank_item(line)],
            }  # fmt: skip
        item = listed[record_id]
        group = link or ambiguity or {"left": [record_id], "right": []}
        report = sorted((line_item(listed[key]) for key in group["left"] if key in listed),
                        key=lambda line: (line["traded"], line["place"]["file"], line["sequence"]))  # fmt: skip
        bank = sorted((bank_item(bank_lines[key]) for key in group["right"] if key in bank_lines),
                      key=lambda line: (line["posted"], line["place"]["file"], line["sequence"]))  # fmt: skip
        partner = bank_lines.get(item["found_as"] or "")
        said = {
            "found": (f"paired by {rule['id']}: the bank credited its net, {item['net']}, on "
                      f"{partner['posted'] if partner else ''}, within {days} days of its date of payment or credit"),
            "no bank credit": f"the bank statement has no credit of its net, {item['net']}, within {days} days (exception E36)",
            "ambiguous": "these could pair more than one way by net and date, so the engine paired none (exception E16)",
            "not compared": (f"section {item['section']} is not interest or a dividend, so its payment reaches the bank net "
                             "of other deductions too: it is listed, not compared"),
        }[item["bank"]]  # fmt: skip
        if item["status"] in statuses:
            said += f"; Form 26AS marks its tax {statuses[item['status']]} ({item['status']}), exception E35"
        what_was = {"interest": "Interest from", "dividend": "Dividend from"}.get(item["kind"], "Paid by")
        return {
            "value": {"id": value_id, "field": "line", "label": f"{what_was} {item['deductor']} on {item['paid_on']}",
                      "amount": item["amount_paid"]},
            "rule": rule,
            "awaiting_ca_confirmation": awaiting,
            "status": item["bank"],
            "said": said,
            "link": link,
            "paired_by": "net amount and date" if link else "",
            "sides": sides,
            "report": report,
            "bank": bank,
        }

    @app.get("/")
    def index() -> dict:
        return {"service": "ArthTrace", "engine": ENGINE_VERSION, "see": "/docs"}

    @app.get("/workflows")
    def workflows() -> list[dict]:
        return [
            {
                "id": pack.id,
                "version": pack.version,
                "title": pack.title,
                "purpose": pack.purpose,  # the purpose the client's consent must cover
                "reads": pack.reads,
                "inputs": list(pack.inputs),
                "references": [reader.kind for reader in pack.references],
                "maps": [spec.kind for spec in pack.maps],  # the kinds of file a CA can map for this workflow
                "ca_inputs": [
                    {"name": spec.name, "pattern": spec.pattern, "label": spec.label, "help": spec.help, "unit": spec.unit}
                    for spec in pack.ca_inputs
                ],
            }
            for pack in PACKS.values()
        ]

    def settings_view() -> dict:
        return {"firm_ref": store.settings().get("firm_ref"), "data_dir": str(store.root.resolve())}

    @app.get("/settings")
    def get_settings() -> dict:
        return settings_view()

    @app.put("/settings")
    def put_settings(body: NewSettings) -> dict:
        firm_ref = body.firm_ref.strip()
        problem = firm_ref_problem(firm_ref)
        if problem:
            raise HTTPException(422, problem)
        store.save_settings({**store.settings(), "firm_ref": firm_ref})
        return settings_view()

    def ocr_view() -> dict:
        return dict(scans.ocr_status(), installer=scans.WINDOWS_INSTALLER if os.name == "nt" else None)

    @app.get("/ocr")
    def ocr() -> dict:
        """Whether a scan uploaded here can be read, asked of Tesseract each time, so an install shows at once."""
        return ocr_view()

    def about_view() -> dict:
        line = this_copy.build_line()
        version, commit = this_copy.parsed(line)
        return {
            "arthtrace": version,
            "commit": commit,
            "build": line,
            "engine": ENGINE_VERSION,
            "python": platform.python_version(),
            **this_copy.system(),
            "data_dir": str(store.root.resolve()),
            "counts": this_copy.counts(store.root),
            "firm_ref_saved": bool(store.settings().get("firm_ref")),
            "workflows": list(PACKS),
            "tools": {"ocr": ocr_view(), "formula_check": formula_check.status()},  # asked each time, as /ocr is
        }

    @app.get("/about")
    def about() -> dict:
        """This copy: its version, the computer's system, what the data folder holds, the tools found, and the
        support report made from them, so a page shows the report it copies with one request."""
        view = about_view()
        return dict(view, report=this_copy.report(view, _now()))

    @app.get("/about/report", response_class=PlainTextResponse)
    def support_report() -> str:
        """The support report a firm sends when something goes wrong: no client's name, reference or file."""
        return this_copy.report(about_view(), _now())

    @app.post("/samples/{workflow}")
    def make_sample(workflow: str) -> dict:
        """The workflow's sample case under the firm reference SAMPLE: made, given its made-up files and run
        the first time; after that, the case as it stands, with the decisions or sign-offs tried on it."""
        sample = samples.SAMPLES.get(workflow)
        if sample is None:
            raise HTTPException(404, f"there is no sample case for {workflow!r}; there is one for "
                                     f"{', '.join(samples.SAMPLES)}")  # fmt: skip
        try:
            case = store.create_case(samples.FIRM, sample.case_ref, sample.tax_year, "synthetic", sample.workflow)
            made = not case["latest_run"]
            if made:  # each step once, so a sample left half made by a stopped program is finished here
                if case["consent"] is None:
                    case["consent"] = samples.consent(sample, PACKS[sample.workflow].purpose, _now())
                    store.save_case(case)
                kept = {document["name"] for document in case["documents"]}
                missing = [(name, blob) for name, blob in sample.files() if name not in kept]
                if missing:
                    store.add_documents(case["id"], missing)
                execute(case["id"])
            case = store.load_case(case["id"])
            return {"case": case_view(case), "run_id": case["latest_run"], "made": made}
        except (ArthError, NotFound, Conflict) as exc:
            raise fail(exc) from exc

    def case_brief(case: dict) -> dict:
        """A case as a list shows it: its references, what it holds, and its latest run's exceptions, of which
        those with no decision in that run are open, as the run's own exception list says."""
        latest, exceptions, still_open = case["latest_run"], None, None
        if latest:
            try:
                manifest = store.read_output(latest, "manifest.json")["manifest"]
                decided = {item["exception_id"] for item in manifest["decisions"]}
                findings = store.read_output(latest, "findings.json")
                exceptions, still_open = len(findings), sum(1 for finding in findings if finding["id"] not in decided)
            except (NotFound, OSError, KeyError, ValueError):  # a run folder that is missing or unreadable
                latest = None
        consent = case["consent"]
        return {
            "id": case["id"],
            "firm_ref": case["firm_ref"],
            "case_ref": case["case_ref"],
            "tax_year": case["tax_year"],
            "workflow": case["workflow"],
            "origin": case["origin"],
            "created_at": case["created_at"],
            "updated_at": case["updated_at"],
            "consent": bool(consent) and not consent.get("withdrawn_at"),
            "documents": len(case["documents"]),
            "runs": len(case["runs"]),
            "latest_run": latest,
            "exceptions": exceptions,
            "open_exceptions": still_open,
        }

    @app.get("/cases")
    def list_cases(firm: str | None = None) -> dict:
        """Every case in the data folder, the one changed last first, or only the cases of one firm."""
        kept = [case_brief(case) for case in store.all_cases() if firm is None or case["firm_ref"] == firm.strip()]
        kept.sort(key=lambda brief: (brief["updated_at"], brief["id"]), reverse=True)
        return {"cases": kept}

    @app.post("/cases")
    def create_case(body: NewCase) -> dict:
        try:
            check_case_refs(body.firm_ref, body.case_ref, body.tax_year, "new case")
            if body.workflow not in PACKS:
                raise HTTPException(422, f"there is no {body.workflow!r} workflow; GET /workflows lists them")
            return store.create_case(body.firm_ref.strip(), body.case_ref.strip(), body.tax_year, body.origin, body.workflow)
        except (ArthError, NotFound, Conflict) as exc:
            raise fail(exc) from exc

    @app.get("/cases/{case_id}")
    def get_case(case_id: str) -> dict:
        try:
            return case_view(store.load_case(case_id))
        except NotFound as exc:
            raise fail(exc) from exc

    @app.post("/cases/{case_id}/consent")
    def record_consent(case_id: str, body: NewConsent) -> dict:
        try:
            case = store.load_case(case_id)
            consent = body.model_dump()
            parse_consent(consent, f"case {case_id}")
            case["consent"] = consent
            store.save_case(case)
            return {"case_id": case_id, "consent": consent}
        except (ArthError, NotFound) as exc:
            raise fail(exc) from exc

    @app.post("/cases/{case_id}/documents")
    async def upload(case_id: str, files: list[UploadFile] = File(...), password: str | None = Form(None)) -> dict:
        try:
            case = store.load_case(case_id)
            pack = pack_of(case)
            adapters = pack.adapters + mapped_adapters(firm_maps(case["firm_ref"]), pack)  # as a run reads them
        except (ArthError, NotFound) as exc:
            raise fail(exc) from exc
        items: list[tuple[str, bytes]] = []
        unlocked: dict[str, dict] = {}
        for upload in files:
            name, blob = upload.filename or "", await upload.read()
            if pdf.is_locked(blob):  # unlocked here, once: the password is never written anywhere
                if not password:
                    raise HTTPException(
                        422, f"{name} is password-protected: upload it again with its password; nothing was added"
                    )
                try:
                    copy = pdf.unlock(blob, password)
                except pdf.PdfRefused as exc:
                    raise HTTPException(422, f"{name}: {exc}; nothing was added") from exc
                unlocked[Path(name).name] = {"sha256": document_id(blob), "size": len(blob)}
                blob = copy
            items.append((name, blob))
        texts: dict[str, pdf.PdfText] = {}
        scanned: set[str] = set()
        for name, blob in items:  # a scan is read once by OCR, and the case keeps the reading
            if is_scan(blob):
                sha, text = scan_text(case_id, name, blob)
                texts[sha] = text
                scanned.add(name)
        with pdf.scans(texts):
            for name, blob in items:  # the same detection the run uses, so a bad file never enters the case
                try:
                    adapter, _ = registry.detect(blob, name, adapters)
                except UnknownLayout as exc:  # each reader's reason, such as a password on a PDF
                    why = "; ".join(exc.reasons)
                    scan = (" It is a scan, read by OCR: check its reading against the scan and correct what it "
                            "misread, then upload it again." if name in scanned else "")  # fmt: skip
                    raise HTTPException(
                        422,
                        f"{name} is not a file ArthTrace reads for this case yet ({pack.reads}), so nothing was added."
                        f"{scan} What each reader found: {why}",
                    ) from exc
                except AmbiguousLayout as exc:
                    raise HTTPException(422, str(exc)) from exc
                if adapter.kind not in pack.inputs:
                    raise HTTPException(422, f"{name} is a {adapter.kind} file, which this workflow does not read")
        try:
            return {"case_id": case_id, "added": store.add_documents(case_id, items, unlocked)}
        except (NotFound, Conflict) as exc:
            raise fail(exc) from exc

    @app.delete("/cases/{case_id}")
    def delete_case(case_id: str, confirm: str = "") -> dict:
        """Deletes the case from the data folder, with its files and readings and every run made of it, once
        confirm names its client reference. A backup made before keeps its copy."""
        try:
            case = store.load_case(case_id)
            if confirm.strip() != case["case_ref"]:
                raise HTTPException(422, f"to delete case {case['case_ref']}, confirm it with its client reference")
            return store.delete_case(case_id)
        except NotFound as exc:
            raise fail(exc) from exc
        except Busy as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.delete("/cases/{case_id}/documents/{name}")
    def remove_document(case_id: str, name: str) -> dict:
        try:
            store.remove_document(case_id, name)
            return case_view(store.load_case(case_id))
        except NotFound as exc:
            raise fail(exc) from exc

    @app.get("/cases/{case_id}/readings/{sha}")
    def get_reading(case_id: str, sha: str) -> dict:
        """A scan's reading as a CA checks it against the scan: each page's lines of words, with each word's box,
        how sure OCR was of it and, where a CA corrected it, what OCR read; and every correction."""
        try:
            return reading_view(case_id, sha)
        except NotFound as exc:
            raise fail(exc) from exc

    @app.put("/cases/{case_id}/readings/{sha}/corrections")
    def put_corrections(case_id: str, sha: str, body: NewCorrections) -> dict:
        """The CA's corrections to a reading, all of them: each names the page, the words in a row by their places
        (from 0), what they say ("" drops them) and the CA's reference. The words as read stay in the reading,
        and the case's next run reads the corrected words, as a new run."""
        try:
            raw = store.reading(case_id, sha)
            if raw is None:
                raise NotFound(f"case {case_id} keeps no reading of a file with that hash")
            changed = dict(raw, corrections=body.corrections)
            scans.parse(changed, "the corrections")
            store.save_reading(case_id, sha, scans.dumps(changed))
            return reading_view(case_id, sha)
        except (ArthError, NotFound) as exc:
            raise fail(exc) from exc

    @app.get("/cases/{case_id}/readings/{sha}/pages/{page}")
    def reading_page(case_id: str, sha: str, page: int, dpi: int = Query(100, ge=50, le=200)) -> Response:
        """A page of the scan as a grey picture drawn at dpi dots per inch, to check its reading against. The
        reading's word boxes are in pixels at the reading's dots per inch; the picture's size says how to scale them."""
        try:
            blob = store.scan(case_id, sha)
        except NotFound as exc:
            raise fail(exc) from exc
        if blob is None:
            raise HTTPException(404, "the case keeps this reading without its scan: upload the scan to see its pages")
        try:
            picture = scans.picture(blob, page, dpi)
        except scans.ScanRefused as exc:
            raise HTTPException(422, str(exc)) from exc
        return Response(picture, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})

    @app.put("/cases/{case_id}/readings")
    async def put_reading(case_id: str, file: UploadFile = File(...)) -> dict:
        """A scan's reading made with arth ocr on another computer, for a scan this one cannot read: kept as
        given, and the scan reads through it when it is uploaded."""
        name, blob = file.filename or "the reading", await file.read()
        try:
            store.load_case(case_id)
            raw = json.loads(blob.decode("utf-8"))
            reading = scans.parse(raw, name)
            store.save_reading(case_id, reading.document, scans.dumps(raw))
            return reading_view(case_id, reading.document)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HTTPException(422, f"{name} is not a reading: not JSON text ({exc})") from exc
        except (ArthError, NotFound) as exc:
            raise fail(exc) from exc

    @app.delete("/cases/{case_id}/readings/{sha}")
    def remove_reading(case_id: str, sha: str) -> dict:
        """Forgets a reading, and the scan kept with it, of a file that is not one of the case's files: a file in
        the case keeps its reading until the file is removed."""
        try:
            case = store.load_case(case_id)
            if any(document["sha256"] == sha for document in case["documents"]):
                raise Conflict("the scan is one of the case's files: remove the file, and its reading goes with it")
            if store.reading(case_id, sha) is None:
                raise NotFound(f"case {case_id} keeps no reading of a file with that hash")
            store.remove_reading(case_id, sha)
            return case_view(store.load_case(case_id))
        except (NotFound, Conflict) as exc:
            raise fail(exc) from exc

    @app.put("/cases/{case_id}/references/{kind}")
    async def put_reference(case_id: str, kind: str, file: UploadFile = File(...)) -> dict:
        try:
            pack = pack_of(store.load_case(case_id))
        except (ArthError, NotFound) as exc:
            raise fail(exc) from exc
        readers = {reader.kind: reader for reader in pack.references}
        if kind not in readers:
            uses = f"; it uses {', '.join(sorted(readers))}" if readers else "; it uses none"
            raise HTTPException(422, f"the {pack.id} workflow does not use {kind} reference data{uses}")
        name, blob = file.filename or "", await file.read()
        try:
            readers[kind].read(blob, name)  # the same reading the run does, so a bad file never enters the case
        except ArthError as exc:
            said = str(exc) if str(exc).startswith(name) else f"{name}: {exc}"
            raise HTTPException(422, f"{said}; nothing was added") from exc
        try:
            return {"case_id": case_id, "kind": kind, "reference": store.set_reference(case_id, kind, name, blob)}
        except (NotFound, Conflict) as exc:
            raise fail(exc) from exc

    @app.delete("/cases/{case_id}/references/{kind}")
    def remove_reference(case_id: str, kind: str) -> dict:
        try:
            store.remove_reference(case_id, kind)
            return case_view(store.load_case(case_id))
        except NotFound as exc:
            raise fail(exc) from exc

    @app.put("/cases/{case_id}/ca_inputs")
    def put_ca_inputs(case_id: str, body: NewCaInputs) -> dict:
        """Replaces the case's CA inputs: the same check a run makes, so a bad value never enters the case.
        A run records them in its manifest, so new inputs make a new run."""
        try:
            case = store.load_case(case_id)
            where = f"case {case_id}"
            case["ca_inputs"] = dict(check_ca_inputs(pack_of(case), parse_ca_inputs(body.ca_inputs, where), where))
            store.save_case(case)
            return case_view(case)
        except (ArthError, NotFound) as exc:
            raise fail(exc) from exc

    @app.post("/cases/{case_id}/runs")
    def start_run(case_id: str) -> dict:
        try:
            return execute(case_id)
        except (ArthError, NotFound, Conflict) as exc:
            raise fail(exc) from exc

    @app.get("/runs/{run_id}")
    def get_run(run_id: str) -> dict:
        try:
            return summary(run_id)
        except NotFound as exc:
            raise fail(exc) from exc

    @app.get("/runs/{run_id}/exceptions")
    def exceptions(run_id: str) -> dict:
        try:
            decided = {item["exception_id"]: item for item in summary(run_id)["decisions"]}
            items = []
            for finding in store.read_output(run_id, "findings.json"):
                decision = decided.get(finding["id"])
                status = decision["decision"] if decision else "open"
                aside = list(set_aside(finding["detail"], decision["decision"] if decision else None))
                items.append(dict(finding, status=status, decision=decision, set_aside=aside))
            return {"run_id": run_id, "exceptions": items}
        except NotFound as exc:
            raise fail(exc) from exc

    @app.get("/values/{value_id}/evidence")
    def evidence(value_id: str) -> dict:
        run_id, _, what = value_id.partition("~")
        try:
            workflow = store.read_output(run_id, "manifest.json")["manifest"]["pack"]["id"]
            if workflow == FSI_DIVIDENDS.id:
                return dividend_evidence(run_id, value_id, what)
            if workflow == FUNDS_LEDGER.id:
                return ledger_evidence(run_id, value_id, what)
            if workflow == LEDGER_BANK.id:
                return recon_evidence(run_id, value_id, what)
            if workflow == SETTLEMENT_BANK.id:
                return settlement_evidence(run_id, value_id, what)
            if workflow == PAYMENT_EXECUTION.id:
                return payment_evidence(run_id, value_id, what)
            if workflow == AIS_TRADES.id:
                return ais_evidence(run_id, value_id, what)
            if workflow == TDS_BANK.id:
                return tds_evidence(run_id, value_id, what)
            pnl = store.read_output(run_id, "pnl.json")
        except NotFound as exc:
            raise fail(exc) from exc
        rules = {rule["id"]: rule for rule in pnl["rules"]}
        if what in FIGURES:
            bucket, name = what.split(".")
            label, rule_id = FIGURES[what]
            chosen = [match for match in pnl["matches"] if match["bucket"] == bucket]
            if name in ("short_term_gain", "long_term_gain"):
                chosen = [match for match in chosen if match["term"] == name.split("_")[0]]
            # Oldest closing first: the order a CA reads a year in.
            chosen.sort(key=lambda m: (max(m["buy"]["date"], m["sell"]["date"]), m["instrument_key"], m["id"]))
            return {
                "value": {"id": value_id, "field": what, "label": label, "amount": pnl["totals"][bucket][name]},
                "rule": rules[rule_id],
                "awaiting_ca_confirmation": not rules[rule_id].get("ca_confirmed"),
                "matches": chosen,
                "next": [f"{run_id}~{match['id']}" for match in chosen],
            }
        found = [match for match in pnl["matches"] if match["id"].startswith(what)] if len(what) >= 12 else []
        if len(found) != 1:
            raise HTTPException(404, f"no figure or closed quantity {value_id}")
        match = found[0]
        return {
            "value": {"id": value_id, "field": "match", "label": f"{match['instrument_key']}, {match['quantity']} closed",
                      "amount": match["pnl"]},
            "rule": rules["PNL-FIFO"],
            "awaiting_ca_confirmation": not rules["PNL-FIFO"].get("ca_confirmed"),
            "match": match,
            "trades": trade_evidence(run_id, {match["buy"]["trade"], match["sell"]["trade"]}),
        }

    def record_decision(case_id: str, exception_id: str, body: NewDecision) -> dict:
        """The decision goes into the case, replacing any earlier one on the same exception; it is an input,
        so the case runs again and the new run records it. Earlier runs never change."""
        case = store.load_case(case_id)
        decision = {"exception_id": exception_id, **body.model_dump(), "at": _now()}
        case["decisions"] = [item for item in case["decisions"] if item["exception_id"] != exception_id] + [decision]
        store.save_case(case)
        return {"decision": decision, "run": execute(case_id)}

    @app.post("/runs/{run_id}/exceptions/{exception_id}/decisions")
    def decide_on_run(run_id: str, exception_id: str, body: NewDecision) -> dict:
        """The CA's decision on an exception as one run shows it. An exception's id comes from the records it
        is about, so two cases holding the same files share ids; the run says which case the decision is for."""
        try:
            case_id = store.load_run(run_id)["case_id"]
            if not any(finding["id"] == exception_id for finding in store.read_output(run_id, "findings.json")):
                raise HTTPException(404, f"run {run_id} has no exception {exception_id}")
            return record_decision(case_id, exception_id, body)
        except (ArthError, NotFound, Conflict) as exc:
            raise fail(exc) from exc

    @app.post("/exceptions/{exception_id}/decisions")
    def decide(exception_id: str, body: NewDecision) -> dict:
        """The same, found by the exception id alone. When runs of more than one case hold that id, the
        decision cannot know its case, so it is refused and nothing is recorded."""
        cases = sorted(
            {
                store.load_run(run_id)["case_id"]
                for run_id in store.all_runs()
                if any(finding["id"] == exception_id for finding in store.read_output(run_id, "findings.json"))
            }
        )
        if not cases:
            raise HTTPException(404, f"no exception {exception_id}")
        if len(cases) > 1:
            raise HTTPException(
                409,
                f"exception {exception_id} is in runs of {len(cases)} cases that hold the same files, so the case is not "
                f"known; nothing was recorded. Record it on the run it is for: POST /runs/{{run_id}}/exceptions/"
                f"{exception_id}/decisions",
            )
        try:
            return record_decision(cases[0], exception_id, body)
        except (ArthError, NotFound, Conflict) as exc:
            raise fail(exc) from exc

    @app.post("/runs/{run_id}/export")
    def export(run_id: str) -> FileResponse:
        try:
            folder = store.run_folder(run_id)
        except NotFound as exc:
            raise fail(exc) from exc
        pack = folder / "evidence_pack.zip"
        if not pack.is_file():
            stored = store.read_output(run_id, "manifest.json")
            sha = stored["manifest_sha256"]
            names = ("working_paper.xlsx", "manifest.json", "findings.json", "documents.json")
            names += PACK_FILES.get(stored["manifest"]["pack"]["id"], ())
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
                for name in names:
                    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                    info.compress_type = zipfile.ZIP_DEFLATED
                    archive.writestr(info, (folder / name).read_bytes())
                info = zipfile.ZipInfo("manifest.sha256", date_time=(1980, 1, 1, 0, 0, 0))
                archive.writestr(info, f"{sha}  manifest.json\n")
            pack.write_bytes(buffer.getvalue())
        return FileResponse(pack, media_type="application/zip", filename=f"arthtrace-evidence-{run_id}.zip")

    @app.get("/backup")
    def download_backup() -> FileResponse:
        """A backup of the whole data folder, made now, as one zip; the copy made for the download is then removed."""
        handle, name = tempfile.mkstemp(prefix="arthtrace-backup-", suffix=".zip")
        os.close(handle)
        made = Path(name)
        try:
            backups.write_backup(store.root, made, _now(), ENGINE_VERSION)
        except Exception:
            made.unlink(missing_ok=True)
            raise
        when = datetime.now().strftime("%Y-%m-%d-%H%M")  # this computer's own time, as its files show it
        return FileResponse(made, media_type="application/zip", filename=f"arthtrace-backup-{when}.zip",
                            background=BackgroundTask(made.unlink, missing_ok=True))  # fmt: skip

    async def received(upload: UploadFile) -> Path:
        """An uploaded backup in a file of its own, read once: it is checked, then removed."""
        handle, name = tempfile.mkstemp(prefix="arthtrace-restore-", suffix=".zip")
        with os.fdopen(handle, "wb") as sink:
            while chunk := await upload.read(1 << 20):
                sink.write(chunk)
        return Path(name)

    def clash_words(clashes: list[dict]) -> str:
        named = []
        for clash in clashes:
            if clash["kind"] == "case":
                refs = f"{clash.get('case_ref')} of {clash.get('firm_ref')}, {clash.get('tax_year')}"
                named.append(f"case {refs} ({clash['id']})")
            else:
                named.append(f"the sign-offs or maps of {clash.get('firm_ref') or 'a firm'}")
        return (f"nothing was restored: {len(clashes)} {'thing is' if len(clashes) == 1 else 'things are'} here and in "
                f"the backup with other contents: {'; '.join(named)}. Restore into a data folder that does not hold "
                "them, such as a new one")  # fmt: skip

    @app.post("/restore/check")
    async def check_restore(file: UploadFile = File(...)) -> dict:
        path = await received(file)
        try:
            return (await run_in_threadpool(backups.check, store.root, path)).view()
        except backups.BadBackup as exc:
            raise HTTPException(422, f"{file.filename or 'that file'} cannot be restored: {exc}") from exc
        finally:
            path.unlink(missing_ok=True)

    @app.post("/restore")
    async def restore_backup(file: UploadFile = File(...)) -> dict:
        path = await received(file)
        try:
            plan = await run_in_threadpool(backups.restore, store.root, path)
        except backups.BadBackup as exc:
            raise HTTPException(422, f"{file.filename or 'that file'} cannot be restored: {exc}") from exc
        finally:
            path.unlink(missing_ok=True)
        if plan.clashes:
            raise HTTPException(409, clash_words(plan.clashes))
        return dict(plan.view(), restored=True)

    @app.get("/rules")
    def rules() -> list[dict]:
        return catalogue()

    @app.get("/firms/{firm_ref}/rules")
    def get_firm_rules(firm_ref: str) -> dict:
        return firm_rules(firm_of(firm_ref))

    @app.post("/firms/{firm_ref}/rule_confirmations")
    def confirm_rule(firm_ref: str, body: NewRuleConfirmation) -> dict:
        """A CA of the firm signs off one rule version. The day is the service's, never the caller's, and
        the sign-off names the parameter hash the CA reviewed, so it never covers parameters that change."""
        firm = firm_of(firm_ref)
        if not body.reviewed:
            raise HTTPException(
                422, "a CA signs off a rule after reading its basis and parameters: send reviewed true; nothing was recorded"
            )
        entry = {
            "rule_id": body.rule_id.strip(),
            "version": body.version.strip(),
            "params_sha256": body.params_sha256.strip(),
            "confirmed_by": body.confirmed_by.strip(),
            "confirmed_on": date.today().isoformat(),
            "note": body.note.strip(),
        }
        try:
            parse_rule_confirmations([entry], f"firm {firm}")  # the check a run makes
            known = {(rule["id"], rule["version"], rule["params_sha256"]) for rule in catalogue()}
            if (entry["rule_id"], entry["version"], entry["params_sha256"]) not in known:
                raise HTTPException(
                    422,
                    f"{entry['rule_id']} {entry['version']} with that parameter hash is not a rule version this engine "
                    "applies; GET /rules lists them; nothing was recorded",
                )
            stored = store.add_rule_confirmation(firm, dict(entry, recorded_at=_now(), withdrawn_at=None))
            return {"firm_ref": firm, "confirmation": stored}
        except (ArthError, Conflict) as exc:
            raise fail(exc) from exc

    @app.delete("/firms/{firm_ref}/rule_confirmations/{rule_id}/{version}/{params_sha256}")
    def withdraw_rule(firm_ref: str, rule_id: str, version: str, params_sha256: str) -> dict:
        """Withdraws the firm's sign-off on that rule version. The next run of each case is a new one without
        it; runs made before keep it, as they were."""
        firm = firm_of(firm_ref)
        try:
            store.withdraw_rule_confirmation(firm, (rule_id, version, params_sha256), _now())
            return firm_rules(firm)
        except NotFound as exc:
            raise fail(exc) from exc

    @app.get("/firms/{firm_ref}/maps")
    def get_firm_maps(firm_ref: str) -> dict:
        return firm_map_list(firm_of(firm_ref))

    @app.post("/firms/{firm_ref}/maps")
    def record_map(firm_ref: str, body: NewMap) -> dict:
        """A CA of the firm records a map of a statement layout, or its next version. The day is the service's,
        the map is checked as a run reads it, and no version is ever replaced."""
        firm = firm_of(firm_ref)
        confirmed = {"confirmed_by": body.confirmed_by.strip(), "confirmed_on": date.today().isoformat()}
        raw = dict(body.map, **confirmed, note=body.note.strip())
        try:
            recorded = checked_map(raw, f"firm {firm}")
            entry = {
                "id": recorded.id,
                "version": recorded.version,
                "kind": recorded.kind,
                "title": recorded.definition["title"],
                "sha256": recorded.sha256,
                "map": raw,
                "recorded_at": _now(),
                "withdrawn_at": None,
            }
            return {"firm_ref": firm, "map": store.add_map(firm, entry)}
        except (ArthError, Conflict) as exc:
            raise fail(exc) from exc

    @app.delete("/firms/{firm_ref}/maps/{map_id}")
    def withdraw_map(firm_ref: str, map_id: str) -> dict:
        """Withdraws the map's newest version: from then on the firm's uploads and runs do not read its layout.
        Runs made before keep it, as they were."""
        firm = firm_of(firm_ref)
        try:
            store.withdraw_map(firm, map_id, _now())
            return firm_map_list(firm)
        except NotFound as exc:
            raise fail(exc) from exc

    @app.post("/firms/{firm_ref}/maps/check")
    async def check_map(
        firm_ref: str,
        file: UploadFile = File(...),
        definition: str = Form(..., alias="map"),
        password: str | None = Form(None),
        case_id: str | None = Form(None),
    ) -> dict:
        """Tries a map on a file as a run reads it, before anyone confirms it: each record it reads and what
        its kind says of them all (a bank statement's opening and closing balances and whether every balance
        follows, a dividend list's totals by currency); or why the map does not fit, or the first row it
        refuses. A password-protected PDF comes with its password, used here in memory. Nothing is kept: not
        the file, not the map, not the password."""
        firm_of(firm_ref)
        try:
            raw = json.loads(definition)
        except json.JSONDecodeError as exc:
            raise HTTPException(422, f"the map is not valid JSON ({exc})") from exc
        if isinstance(raw, dict):  # a map being written is tried before a CA confirms it
            raw = {"confirmed_by": "draft", "confirmed_on": date.today().isoformat(), **raw}
        try:
            tried = checked_map(raw, "the map")
        except ArthError as exc:
            raise fail(exc) from exc
        spec = map_kinds()[tried.kind]["spec"]
        adapter = spec.adapter(tried)
        name, blob = file.filename or "file", await file.read()
        blob = opened(name, blob, password)
        with pdf.scans(scan_texts(case_id, blob)):  # a scan reads through its case's reading
            return tried_map(tried, spec, adapter, name, blob)

    def tried_map(tried: StatementMap, spec, adapter, name: str, blob: bytes) -> dict:
        if adapter.detect(blob) is None:
            return {"kind": tried.kind, "fits": False, "said": adapter.explain(blob)}
        table = statement_maps.locate(blob, tried)
        found = {
            "kind": tried.kind,
            "fits": True,
            "form": table.form,
            "header_row": table.header_row,
            "header_page": table.header_page,  # a PDF's; None for a CSV file or a workbook
            "end_row": table.end_row,
            "end_page": table.end_page,
            "skipped": [{"page": page, "row": row, "text": text} for page, row, text in table.skipped[:50]],
        }
        try:
            records = adapter.map(adapter.parse(blob, tried.layout, document_id(blob), name), tried.layout, name)
        except ArthError as exc:
            return dict(found, refused=str(exc))
        summary = spec.summary(records)  # as arth map check says it, such as a statement's balances
        (first_page, first, _), (last_page, last, _) = table.rows[0], table.rows[-1]
        checked = dict(
            found, count=len(records), rows=[first, last], pages=[first_page, last_page], lines=list(summary.lines[:50])
        )
        return dict(checked, **summary.facts, summary=summary.said)

    @app.post("/firms/{firm_ref}/maps/preview")
    async def preview_map(
        firm_ref: str,
        file: UploadFile = File(...),
        password: str | None = Form(None),
        header_page: int | None = Form(None),
        header_line: int | None = Form(None),
        header_below: bool = Form(False),
        case_id: str | None = Form(None),
    ) -> dict:
        """A file's rows as a map reads them, to write a map from: the rows a header may be in and the first
        lines under it, then the last rows, where a statement's summary usually starts. A row with no text is
        not listed, and every row keeps its number. A PDF's lines come by page and line, each split where its
        columns are; given the header's page and line (and whether it takes the line below too), the lines
        under it come split into its columns, as a run reads them. A password-protected PDF comes with its
        password, used here in memory. Nothing is kept: not the file, not the password."""
        firm_of(firm_ref)
        name, blob = file.filename or "the file", await file.read()
        if pdf.is_pdf(blob):
            blob = opened(name, blob, password)
            with pdf.scans(scan_texts(case_id, blob)):  # a scan reads through its case's reading
                return pdf_preview(name, blob, header_page, header_line, header_below)
        try:
            found = templates.grid(blob)
        except templates.Unreadable as exc:
            raise HTTPException(422, f"{name}: {exc}") from exc
        rows = found.rows
        shown = rows if len(rows) <= PREVIEW_HEAD + PREVIEW_TAIL else rows[:PREVIEW_HEAD] + rows[-PREVIEW_TAIL:]
        return {
            "form": found.form,
            "sheet": found.sheet,
            "total_rows": len(rows),
            "omitted": len(rows) - len(shown),  # the rows between the first and the last ones shown
            "gap_after": shown[PREVIEW_HEAD - 1][0] if len(shown) < len(rows) else None,  # the row before them
            "max_preamble": statement_maps.MAX_PREAMBLE,
            "rows": [_preview_row(number, cells) for number, cells in shown],
        }

    def opened(name: str, blob: bytes, password: str | None) -> bytes:
        """A PDF for the map screens to read: a password-protected one is unlocked here, in memory, and the
        password is kept nowhere. Any other file comes back as it is."""
        if not pdf.is_pdf(blob) or not pdf.is_locked(blob):
            return blob
        if not password:
            said = "give its password to read it here; it is kept nowhere"
            raise HTTPException(422, f"{name} is password-protected: {said}")
        try:
            return pdf.unlock(blob, password)
        except pdf.PdfRefused as exc:
            raise HTTPException(422, f"{name}: {exc}") from exc

    def pdf_preview(name: str, blob: bytes, page_number: int | None, line_number: int | None, below_too: bool) -> dict:
        try:
            text = pdf.read(blob)
        except pdf.PdfRefused as exc:
            raise HTTPException(422, f"{name}: {exc}") from exc
        every = [(page, line) for page in text.pages for line in page.lines]

        def shown(page: int, line: pdf.Line) -> dict:
            return dict(_preview_row(line.number, tuple(segment.text for segment in line.segments())), page=page)

        titles: tuple[str, ...] = ()
        if page_number is None or line_number is None:  # the lines as printed, to choose the header from
            head = PDF_PREVIEW_HEAD
            rows = []
            for index, (page, line) in enumerate(every):
                row = shown(page.number, line)
                after = every[index + 1] if index + 1 < len(every) else None
                if index < head and after is not None and after[0] is page:
                    joined = list(pdf.header_titles(line, after[1]))
                    if joined != row["cells"]:
                        row["below"] = joined  # the titles if the header takes this line and the one below
                rows.append(row)
        else:
            head = PREVIEW_HEAD
            found = next(
                ((page, index) for page in text.pages if page.number == page_number
                 for index, line in enumerate(page.lines) if line.number == line_number),
                None,
            )  # fmt: skip
            if found is None:
                raise HTTPException(422, f"{name} has no line {line_number} on page {page_number}")
            page, index = found
            below = page.lines[index + 1] if below_too and index + 1 < len(page.lines) else None
            if below_too and below is None:
                said = "no line below joins the header"
                raise HTTPException(422, f"line {line_number} is the last of page {page_number}: {said}")
            titles = pdf.header_titles(page.lines[index], below)
            table = pdf.table(text, titles, carry=True)  # every line under the header, split as a run splits it
            at = (page_number, line_number)
            before = [shown(p.number, line) for p, line in every if (p.number, line.number) < at]
            header = dict(_preview_row(line_number, titles), page=page_number, header=True)
            rows = [*before[-PDF_BEFORE_HEADER:], header]
            rows += [
                dict(_preview_row(row.line, tuple(value for _, value in row.cells)), page=row.page)
                for row in table.rows
            ]
        kept = rows if len(rows) <= head + PREVIEW_TAIL else rows[:head] + rows[-PREVIEW_TAIL:]
        gap = kept[head - 1] if len(kept) < len(rows) else None
        return {
            "form": statement_maps.PDF,
            "sheet": "",
            "pages": len(text.pages),
            "titles": list(titles),  # the chosen header's, once given
            "total_rows": len(rows),
            "omitted": len(rows) - len(kept),
            "gap_after": gap["row"] if gap else None,
            "gap_after_page": gap["page"] if gap else None,
            "max_preamble": statement_maps.MAX_PREAMBLE,
            "rows": kept,
        }

    return app


def serve() -> None:
    import uvicorn

    uvicorn.run(create_app(), host="127.0.0.1", port=8000)
