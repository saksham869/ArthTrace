"""The service: the engine's internal API (Engine Spec), for the demo screens.

    POST /cases                      create a case for a client reference and year
    POST /cases/{id}/consent         record consent; runs are refused without it
    POST /cases/{id}/documents       upload files; a file the engine cannot read is refused here
    DELETE /cases/{id}/documents/{n} take a file out of the case
    POST /cases/{id}/runs            run the engine; returns the run
    GET  /runs/{id}                  status, counts, figures and the formula check
    GET  /runs/{id}/exceptions       the exception list, with the CA's decisions
    GET  /values/{id}/evidence       the trail behind one figure or one closed quantity
    POST /exceptions/{id}/decisions  record the CA's decision; a decision starts a new run
    POST /runs/{id}/export           the evidence pack: working paper, manifest and records

A run's ID is the first 16 characters of its manifest hash, so the same inputs give the same run.
Runs never change once written. Every response says whether the case holds real or synthetic data,
and which figures come from rules no CA has confirmed yet.

    uv run arth-service              serves on http://127.0.0.1:8000
"""
from __future__ import annotations

import io
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from arth_engine import registry
from arth_engine.errors import AmbiguousLayout, ArthError, CaseFileError, ConsentMissing, DuplicateDocument, UnknownLayout
from arth_engine.local import DirectoryReader, EventList, SystemClock, check_case_refs, parse_consent, parse_decisions
from arth_engine.model import CaseInput
from arth_engine.outputs import write_all
from arth_engine.packs import ITR3_FNO
from arth_engine.ports import Ports
from arth_engine.runner import run
from arth_engine.version import ENGINE_VERSION

from .store import Conflict, NotFound, Store, data_dir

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


class NewCase(BaseModel):
    firm_ref: str
    case_ref: str
    tax_year: str
    origin: Literal["real", "synthetic"] = "real"


class NewConsent(BaseModel):
    notice_version: str
    purposes: list[str]
    data_categories: list[str]
    given_at: str
    channel: str
    withdrawn_at: str | None = None


class NewDecision(BaseModel):
    decision: Literal["accepted", "rejected", "noted"]
    note: str = ""
    reviewer_ref: str = Field("", description="a reference for the reviewer, never a name")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def create_app(root: Path | None = None) -> FastAPI:
    store = Store(root or data_dir())
    app = FastAPI(title="ArthTrace service", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def fail(exc: Exception) -> HTTPException:
        if isinstance(exc, NotFound):
            return HTTPException(404, str(exc))
        if isinstance(exc, (Conflict, ConsentMissing, DuplicateDocument)):
            return HTTPException(409, str(exc))
        return HTTPException(422, str(exc))

    def execute(case_id: str) -> dict:
        case = store.load_case(case_id)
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
        )
        folder = store.case_folder(case_id) / "documents"
        result = run(engine_case, ITR3_FNO, Ports(reader=DirectoryReader(folder), clock=SystemClock(), events=EventList()))
        run_id = result.manifest_sha256[:16]
        if not (store.runs / run_id / "service_run.json").is_file():
            checked = write_all(result, engine_case, store.runs / run_id)
            store.save_run(
                run_id,
                {
                    "id": run_id,
                    "case_id": case_id,
                    "origin": case["origin"],
                    "created_at": _now(),
                    "manifest_sha256": result.manifest_sha256,
                    "engine": ENGINE_VERSION,
                    "formula_check": {"status": checked.status, "checked": checked.checked, "problems": checked.problems},
                },
            )
        if run_id not in case["runs"]:
            case["runs"].append(run_id)
            store.save_case(case)
        return summary(run_id)

    def summary(run_id: str) -> dict:
        meta = store.load_run(run_id)
        manifest = store.read_output(run_id, "manifest.json")["manifest"]
        findings = store.read_output(run_id, "findings.json")
        pnl = store.read_output(run_id, "pnl.json")
        trades = store.read_output(run_id, "trades.jsonl")
        excluded = {trade for finding in findings for trade in finding["detail"].get("excluded", [])}
        awaiting = {rule["id"] for rule in pnl["rules"] if not rule.get("ca_confirmed")}
        by_code: dict[str, int] = {}
        for finding in findings:
            by_code[finding["code"]] = by_code.get(finding["code"], 0) + 1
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
        return {
            "id": run_id,
            "status": "finished",
            "case_id": meta["case_id"],
            "origin": meta["origin"],
            "created_at": meta["created_at"],
            "engine": meta["engine"],
            "manifest_sha256": meta["manifest_sha256"],
            "counts": {
                "documents": len(manifest["inputs"]),
                "trades": len(trades),
                "trades_counted": len(trades) - len(excluded),
                "findings": len(findings),
                "open_positions": len(pnl["open_positions"]),
                "sales_without_purchase": len(pnl["unmatched_sales"]),
            },
            "exceptions_by_code": by_code,
            "figures": figures,
            "formula_check": meta["formula_check"],
            "decisions": manifest["decisions"],
        }

    def trade_evidence(run_id: str, trade_ids: set[str]) -> list[dict]:
        trades = {trade["id"]: trade for trade in store.read_output(run_id, "trades.jsonl")}
        raw = {row["id"]: row for row in store.read_output(run_id, "raw_rows.jsonl")}
        names = {document["sha256"]: document["name"] for document in store.read_output(run_id, "documents.json")}
        out = []
        for trade_id in sorted(trade_ids):
            trade = trades[trade_id]
            row = raw[trade["raw_row_id"]]
            out.append(
                {
                    "trade": trade,
                    "source": {
                        "file": names.get(row["source"]["document_sha256"], ""),
                        "page": row["source"]["page"],
                        "row": row["source"]["row"],
                        "cells": row["cells"],
                    },
                }
            )
        return out

    @app.get("/")
    def index() -> dict:
        return {"service": "ArthTrace", "engine": ENGINE_VERSION, "see": "/docs"}

    @app.post("/cases")
    def create_case(body: NewCase) -> dict:
        try:
            check_case_refs(body.firm_ref, body.case_ref, body.tax_year, "new case")
            return store.create_case(body.firm_ref.strip(), body.case_ref.strip(), body.tax_year, body.origin)
        except (ArthError, NotFound, Conflict) as exc:
            raise fail(exc) from exc

    @app.get("/cases/{case_id}")
    def get_case(case_id: str) -> dict:
        try:
            return store.load_case(case_id)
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
    async def upload(case_id: str, files: list[UploadFile] = File(...)) -> dict:
        items = [(upload.filename or "", await upload.read()) for upload in files]
        for name, blob in items:  # the same detection the run uses, so a bad file never enters the case
            try:
                adapter, _ = registry.detect(blob, name, ITR3_FNO.adapters)
            except UnknownLayout as exc:
                raise HTTPException(
                    422, f"{name} is not a broker file ArthTrace reads yet (a Zerodha tradebook CSV), so nothing was added"
                ) from exc
            except AmbiguousLayout as exc:
                raise HTTPException(422, str(exc)) from exc
            if adapter.kind not in ITR3_FNO.inputs:
                raise HTTPException(422, f"{name} is a {adapter.kind} file, which this workflow does not read")
        try:
            return {"case_id": case_id, "added": store.add_documents(case_id, items)}
        except (NotFound, Conflict) as exc:
            raise fail(exc) from exc

    @app.delete("/cases/{case_id}/documents/{name}")
    def remove_document(case_id: str, name: str) -> dict:
        try:
            store.remove_document(case_id, name)
            return store.load_case(case_id)
        except NotFound as exc:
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
                items.append(dict(finding, status=decision["decision"] if decision else "open", decision=decision))
            return {"run_id": run_id, "exceptions": items}
        except NotFound as exc:
            raise fail(exc) from exc

    @app.get("/values/{value_id}/evidence")
    def evidence(value_id: str) -> dict:
        run_id, _, what = value_id.partition("~")
        try:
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

    @app.post("/exceptions/{exception_id}/decisions")
    def decide(exception_id: str, body: NewDecision) -> dict:
        for run_id in store.all_runs():
            if any(finding["id"] == exception_id for finding in store.read_output(run_id, "findings.json")):
                case_id = store.load_run(run_id)["case_id"]
                break
        else:
            raise HTTPException(404, f"no exception {exception_id}")
        try:
            case = store.load_case(case_id)
            decision = {"exception_id": exception_id, **body.model_dump(), "at": _now()}
            case["decisions"] = [item for item in case["decisions"] if item["exception_id"] != exception_id] + [decision]
            store.save_case(case)
            return {"decision": decision, "run": execute(case_id)}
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
            sha = store.read_output(run_id, "manifest.json")["manifest_sha256"]
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
                for name in ("working_paper.xlsx", "manifest.json", "pnl.json", "findings.json", "documents.json"):
                    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                    info.compress_type = zipfile.ZIP_DEFLATED
                    archive.writestr(info, (folder / name).read_bytes())
                info = zipfile.ZipInfo("manifest.sha256", date_time=(1980, 1, 1, 0, 0, 0))
                archive.writestr(info, f"{sha}  manifest.json\n")
            pack.write_bytes(buffer.getvalue())
        return FileResponse(pack, media_type="application/zip", filename=f"arthtrace-evidence-{run_id}.zip")

    return app


def serve() -> None:
    import uvicorn

    uvicorn.run(create_app(), host="127.0.0.1", port=8000)
