"use client";

import { Loader2 } from "lucide-react";
import { useEffect, useState } from "react";
import { api, problemText, type CaseRecord, type Workflow } from "@/lib/api";
import { taxYearLabel } from "@/lib/format";
import { FIRM_EXAMPLE } from "@/lib/settings";
import { Notice } from "../common/ui";

const YEARS = ["2025-26", "2026-27"];

// Creates the case through the service. The same firm, client reference and year (and workflow) give the
// same case id, so an existing case is continued, never duplicated.
export default function CaseDetailsForm({
  workflow,
  kase,
  onCreated,
}: {
  workflow: Workflow;
  kase: CaseRecord | null;
  onCreated: (kase: CaseRecord, existing: boolean) => void;
}) {
  const [firmRef, setFirmRef] = useState(kase?.firm_ref ?? "");
  const [caseRef, setCaseRef] = useState(kase?.case_ref ?? "");
  const [taxYear, setTaxYear] = useState(kase?.tax_year ?? "2025-26");
  const [origin, setOrigin] = useState<"real" | "synthetic">(kase?.origin ?? "synthetic");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [touched, setTouched] = useState(false);

  // A new case starts with the firm's own reference, saved at first start; the CA can type another one.
  const fresh = !kase;
  useEffect(() => {
    if (!fresh) return;
    let live = true;
    api.settings().then(
      ({ firm_ref }) => {
        if (live && firm_ref) setFirmRef((typed) => typed || firm_ref);
      },
      () => undefined, // without it, the CA types the firm's reference
    );
    return () => {
      live = false;
    };
  }, [fresh]);

  // The service checks the rest (a client reference that looks like a PAN is refused there, with its reason).
  const refProblem = (value: string, what: string) => (!value.trim() ? `Give a ${what}.` : "");
  const firmProblem = refProblem(firmRef, "firm reference");
  const caseProblem = refProblem(caseRef, "client reference");

  if (kase) {
    return (
      <div className="stack">
        <Notice tone="good">
          Case <code>{kase.id}</code> is open: {kase.firm_ref} · {kase.case_ref} · {taxYearLabel(kase.tax_year)} ·{" "}
          {kase.origin === "real" ? "real client files" : "synthetic test data"}.
        </Notice>
        <p className="small muted">A case keeps its references; to work on another client or year, start a new case from the sidebar.</p>
      </div>
    );
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setTouched(true);
    if (firmProblem || caseProblem || busy) return;
    setBusy(true);
    setError("");
    try {
      const created = await api.createCase({ firm_ref: firmRef.trim(), case_ref: caseRef.trim(), tax_year: taxYear, origin, workflow: workflow.id });
      // The service returns a case that already exists as it is, with its own origin.
      const existing = Boolean(created.consent || created.documents.length || (created.runs?.length ?? 0) || created.origin !== origin);
      onCreated(created, existing);
    } catch (problem) {
      setError(problemText(problem, "The case was not created."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="stack" onSubmit={submit} noValidate>
      <div className="fields">
        <div className="field">
          <label htmlFor="firm-ref">Firm reference</label>
          <input id="firm-ref" type="text" value={firmRef} onChange={(e) => setFirmRef(e.target.value)} placeholder={FIRM_EXAMPLE} aria-invalid={touched && Boolean(firmProblem)} autoComplete="off" />
          {touched && firmProblem && <span className="field-error">{firmProblem}</span>}
        </div>
        <div className="field">
          <label htmlFor="case-ref">Client reference</label>
          <input
            id="case-ref"
            type="text"
            value={caseRef}
            onChange={(e) => setCaseRef(e.target.value)}
            placeholder="SYN-001"
            aria-invalid={touched && Boolean(caseProblem)}
            aria-describedby="case-ref-hint"
            autoComplete="off"
          />
          <span id="case-ref-hint" className="hint">
            A reference for this case, not the client&apos;s name.
          </span>
          {touched && caseProblem && <span className="field-error">{caseProblem}</span>}
        </div>
        <div className="field">
          <label htmlFor="tax-year">Tax year</label>
          <select id="tax-year" value={taxYear} onChange={(e) => setTaxYear(e.target.value)}>
            {YEARS.map((year) => (
              <option key={year} value={year}>
                {taxYearLabel(year)}
              </option>
            ))}
          </select>
          <span className="hint">The rules ArthTrace applies have been checked from FY 2025-26.</span>
        </div>
      </div>
      <fieldset className="field" style={{ border: 0, padding: 0, margin: 0 }}>
        <legend className="label" style={{ fontSize: 13, fontWeight: 500, marginBottom: 6 }}>
          Source files
        </legend>
        <div className="segmented" role="group" aria-label="Source files">
          <button type="button" aria-pressed={origin === "synthetic"} onClick={() => setOrigin("synthetic")}>
            Synthetic test data
          </button>
          <button type="button" aria-pressed={origin === "real"} onClick={() => setOrigin("real")}>
            Real client files
          </button>
        </div>
        <span className="hint">
          {origin === "real"
            ? "Real files are confidential: they stay on this computer's service, and the run is marked real everywhere."
            : "Made-up files, such as those in testpack/out. The run is marked synthetic everywhere."}
        </span>
      </fieldset>
      {error && <Notice tone="bad">{error}</Notice>}
      <div className="row">
        <button type="submit" className="btn primary" disabled={busy}>
          {busy && <Loader2 size={14} className="spin" aria-hidden="true" />}
          {busy ? "Creating the case…" : "Create case"}
        </button>
      </div>
    </form>
  );
}
