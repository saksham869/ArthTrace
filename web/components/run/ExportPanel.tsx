"use client";

import { CheckCircle2, Download, FileArchive, Loader2 } from "lucide-react";
import { useState } from "react";
import { api, problemText, type Run } from "@/lib/api";
import { downloadBlob } from "@/lib/download";
import { fileSize, plural } from "@/lib/format";
import { packFiles } from "@/lib/workflow";
import { Notice } from "../common/ui";

const ABOUT: Record<string, string> = {
  "working_paper.xlsx": "the working paper, with its formulas",
  "manifest.json": "every input, rule, decision and figure",
  "manifest.sha256": "the manifest's hash, to check it later",
  "findings.json": "the exceptions, with their status",
  "documents.json": "each source file's name, size and SHA-256",
  "pnl.json": "the F&O and equity figures and their matches",
  "dividends.json": "the dividends, conversions and the credit",
  "references.json": "the reference files and their hashes",
  "ledger.json": "the ledger's entries and balances",
  "recon.json": "the ledger and bank lines and their pairings",
  "settlements.json": "the settlements, the bank lines and their pairings",
  "payments.json": "the approved payments, the bank's lines and their pairings",
  "ais.json": "the AIS's sales, the tradebooks' delivery sales and their pairings",
  "tds.json": "Form 26AS's lines of tax deducted, by status and deductor, and the bank credits they were found as",
};

// The evidence pack as the service builds it: the same run always gives the same zip.
export default function ExportPanel({ run, open }: { run: Run; open: number }) {
  const [state, setState] = useState<{ kind: "idle" } | { kind: "busy" } | { kind: "done"; filename: string; size: number } | { kind: "failed"; message: string }>({
    kind: "idle",
  });

  async function exportPack() {
    if (state.kind === "busy") return;
    setState({ kind: "busy" });
    try {
      const { blob, filename } = await api.exportPack(run.id);
      downloadBlob(blob, filename);
      setState({ kind: "done", filename, size: blob.size });
    } catch (problem) {
      setState({ kind: "failed", message: problemText(problem, "The evidence pack could not be built.") });
    }
  }

  return (
    <div className="stack">
      <ul className="pack-files" aria-label="Files in the pack">
        {packFiles(run.workflow.id).map((name) => (
          <li key={name}>
            <FileArchive size={14} aria-hidden="true" className="faint" />
            <code>{name}</code>
            <span className="small faint">{ABOUT[name] ?? ""}</span>
          </li>
        ))}
      </ul>
      {open > 0 && <Notice tone="warn">Open exceptions are included as open. {plural(open, "exception")} in this run {open === 1 ? "has" : "have"} no decision yet.</Notice>}
      <p className="small faint">
        A zip file, not encrypted. It holds the working paper and the run&apos;s records; the source files themselves are not in it.
      </p>
      {state.kind === "failed" && <Notice tone="bad">{state.message}</Notice>}
      {state.kind === "done" && (
        <Notice tone="good">
          Downloaded <span className="mono">{state.filename}</span> ({fileSize(state.size)}).
        </Notice>
      )}
      <div className="row">
        <button type="button" className="btn primary" onClick={exportPack} disabled={state.kind === "busy"}>
          {state.kind === "busy" ? <Loader2 size={14} className="spin" aria-hidden="true" /> : state.kind === "done" ? <CheckCircle2 size={14} aria-hidden="true" /> : <Download size={14} aria-hidden="true" />}
          {state.kind === "busy" ? "Building the pack…" : state.kind === "done" ? "Download again" : "Download evidence pack"}
        </button>
        <span className="small faint mono">arthtrace-evidence-{run.id}.zip</span>
      </div>
    </div>
  );
}
