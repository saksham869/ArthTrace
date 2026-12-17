"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ApiError, API, DIVIDENDS, FNO, LEDGER, RECON, type CaseRecord, type Run, type Workflow, call, post } from "@/lib/api";

// What a workflow's consent covers, in the client's words, and the data category the service records.
const CONSENT: Record<string, { words: string; category: string }> = {
  [FNO]: { words: "broker statements", category: "broker_statements" },
  [DIVIDENDS]: { words: "statements of dividends from abroad", category: "foreign_income_statements" },
  [LEDGER]: { words: "funds ledger (their broker's record of their money)", category: "broker_statements" },
  [RECON]: { words: "funds ledger and bank statement", category: "broker_and_bank_statements" },
};
const REFERENCE_NAMES: Record<string, string> = { "sbi.tt_buying_rates": "SBI TT buying rates (CSV)" };

// Upload: one case and its workflow, consent first, then the files, any reference data, and a run.
export default function NewCase() {
  const router = useRouter();
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [workflow, setWorkflow] = useState(FNO);
  const [firmRef, setFirmRef] = useState("FIRM-DEMO");
  const [caseRef, setCaseRef] = useState("");
  const [taxYear, setTaxYear] = useState("2025-26");
  const [origin, setOrigin] = useState<"real" | "synthetic">("synthetic");
  const [noticeVersion, setNoticeVersion] = useState("v1");
  const [channel, setChannel] = useState("signed form");
  const [consented, setConsented] = useState(false);
  const [files, setFiles] = useState<FileList | null>(null);
  const [references, setReferences] = useState<Record<string, File | null>>({});
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState("");
  const [error, setError] = useState("");
  const [kase, setKase] = useState<CaseRecord | null>(null);

  useEffect(() => {
    call<Workflow[]>("/workflows")
      .then(setWorkflows)
      .catch(() => setError(`Could not reach the service at ${API}. Is it running?`));
  }, []);

  const chosen = workflows.find((item) => item.id === workflow);
  const needs = chosen?.references ?? [];
  const consent = CONSENT[workflow] ?? { words: "statements", category: "client_statements" };
  const newCase = { firm_ref: firmRef, case_ref: caseRef, tax_year: taxYear, origin, workflow };

  function pickWorkflow(id: string) {
    setWorkflow(id);
    setReferences({});
    setKase(null);
    setError("");
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    if (!files || files.length === 0) return setError("Choose the files first.");
    if (!consented) return setError("A run needs the client's consent. Tick the consent box once it is recorded.");
    setBusy(true);
    try {
      setStep("Creating the case");
      const created = await post<CaseRecord>("/cases", newCase);
      setKase(created);
      for (const kind of needs) {
        if (!references[kind] && !created.references?.[kind]) throw new Error(`Choose the ${REFERENCE_NAMES[kind] ?? kind} file.`);
      }
      setStep("Recording consent");
      await post(`/cases/${created.id}/consent`, {
        notice_version: noticeVersion,
        purposes: ["tax_working_paper"],
        data_categories: [consent.category],
        given_at: new Date().toISOString(),
        channel,
      });
      setStep("Uploading files");
      // A file already in the case is not sent again; a locked PDF is known by the file it was unlocked from.
      const known = new Set(created.documents.flatMap((item) => [item.sha256, item.unlocked_from?.sha256 ?? ""]));
      const form = new FormData();
      let fresh = 0;
      for (const file of Array.from(files)) {
        if (!known.has(await sha256(file))) {
          form.append("files", file, file.name);
          fresh += 1;
        }
      }
      if (fresh > 0) {
        if (password) form.append("password", password); // used once by the service to unlock a copy, never stored
        await call(`/cases/${created.id}/documents`, { method: "POST", body: form });
      }
      setPassword("");
      for (const kind of needs) {
        const file = references[kind];
        if (file && created.references?.[kind]?.sha256 !== (await sha256(file))) {
          setStep("Uploading the rate file");
          const body = new FormData();
          body.append("file", file, file.name);
          await call(`/cases/${created.id}/references/${encodeURIComponent(kind)}`, { method: "PUT", body });
        }
      }
      setStep("Running the engine");
      const run = await post<Run>(`/cases/${created.id}/runs`);
      router.push(`/runs/${run.id}`);
    } catch (problem) {
      const reachable = problem instanceof ApiError || !(problem instanceof TypeError);
      setError(reachable ? (problem as Error).message : `Could not reach the service at ${API}. Is it running?`);
      setBusy(false);
      setStep("");
      if (problem instanceof ApiError && caseRef) {
        // Show what the case already holds, so a wrong file can be taken out.
        try {
          setKase(await post<CaseRecord>("/cases", newCase));
        } catch {
          // the service is not answering; the error above says so
        }
      }
    }
  }

  async function remove(name: string) {
    if (!kase) return;
    try {
      setKase(await call<CaseRecord>(`/cases/${kase.id}/documents/${encodeURIComponent(name)}`, { method: "DELETE" }));
      setError("");
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : "The file was not removed.");
    }
  }

  return (
    <>
      <h1>New case</h1>
      <p className="note">Files go to the local service only. Use a client reference, never a name or PAN.</p>
      <form className="grid" onSubmit={submit}>
        <label htmlFor="workflow">Workflow</label>
        <select id="workflow" value={workflow} onChange={(e) => pickWorkflow(e.target.value)}>
          {(workflows.length ? workflows : [{ id: FNO, title: "ITR-3 for a trader with equity and F&O activity" }]).map((item) => (
            <option key={item.id} value={item.id}>
              {item.title}
            </option>
          ))}
        </select>
        <label htmlFor="firm">Firm</label>
        <input id="firm" type="text" value={firmRef} onChange={(e) => setFirmRef(e.target.value)} required />
        <label htmlFor="case">Client reference</label>
        <input id="case" type="text" value={caseRef} onChange={(e) => setCaseRef(e.target.value)} placeholder="SYN-001" required />
        <label htmlFor="year">Tax year</label>
        <input id="year" type="text" value={taxYear} onChange={(e) => setTaxYear(e.target.value)} required />
        <label htmlFor="origin">Data</label>
        <select id="origin" value={origin} onChange={(e) => setOrigin(e.target.value as "real" | "synthetic")}>
          <option value="synthetic">Synthetic test data</option>
          <option value="real">Real client files</option>
        </select>
        <label htmlFor="notice">Consent notice version</label>
        <input id="notice" type="text" value={noticeVersion} onChange={(e) => setNoticeVersion(e.target.value)} required />
        <label htmlFor="channel">Consent given by</label>
        <input id="channel" type="text" value={channel} onChange={(e) => setChannel(e.target.value)} required />
        <label htmlFor="consented">Consent</label>
        <span className="check">
          <input id="consented" type="checkbox" checked={consented} onChange={(e) => setConsented(e.target.checked)} />
          <span>The client consented to this use of their {consent.words} (purpose: tax working paper).</span>
        </span>
        <label htmlFor="files">Files</label>
        <span style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <input id="files" type="file" multiple onChange={(e) => setFiles(e.target.files)} />
          <span className="meta">Today this workflow reads {chosen?.reads ?? "a Zerodha tradebook CSV"}.</span>
        </span>
        {needs.map((kind) => (
          <span key={kind} style={{ display: "contents" }}>
            <label htmlFor={`reference-${kind}`}>{REFERENCE_NAMES[kind] ?? kind}</label>
            <span style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              <input
                id={`reference-${kind}`}
                type="file"
                onChange={(e) => setReferences({ ...references, [kind]: e.target.files?.[0] ?? null })}
              />
              <span className="meta">Reference data, not client data: its hash enters every run, so a changed rate gives a new run.</span>
            </span>
          </span>
        ))}
        <label htmlFor="password">PDF password</label>
        <span style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <input
            id="password"
            type="password"
            autoComplete="off"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Only for a password-protected PDF"
          />
          <span className="meta">Used once to keep an unlocked copy. The password is never stored.</span>
        </span>
        <span />
        <span className="row">
          <button type="submit" disabled={busy}>
            {busy ? `${step}…` : "Run"}
          </button>
        </span>
      </form>
      {error && <div className="error">{error}</div>}
      {error && kase && kase.documents.length > 0 && (
        <div className="panel">
          <h3>Files already in this case</h3>
          <table>
            <tbody>
              {kase.documents.map((document) => (
                <tr key={document.sha256}>
                  <td>
                    <code>{document.name}</code>
                    {document.unlocked_from && <span className="meta"> (unlocked copy)</span>}
                  </td>
                  <td className="num">{document.size.toLocaleString("en-IN")} bytes</td>
                  <td className="num">
                    <button className="quiet" type="button" onClick={() => remove(document.name)}>
                      Remove
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="note">Remove any file this workflow does not read, then click Run again.</p>
        </div>
      )}
      <p className="note" style={{ marginTop: 24 }}>
        {workflow === DIVIDENDS ? (
          <>
            For the demo: run <code>python3 testpack/fsi_samples.py</code> and <code>python3 testpack/pdf_samples.py</code>, then
            choose <code>testpack/out/pdf/statement.pdf</code> (or <code>statement-locked.pdf</code> with the password 1234) and
            the rate file <code>testpack/out/fsi/sbi-tt-rates.csv</code>. Mark the data as synthetic.
          </>
        ) : workflow === RECON ? (
          <>
            For the demo: run <code>python3 testpack/bank_samples.py</code>, then choose <code>testpack/out/bank/ledger.pdf</code>{" "}
            and <code>bank.csv</code>, or <code>bank-problems.csv</code> in a second case to see a payout missing from the bank and
            a deposit that could pair two ways. Mark the data as synthetic.
          </>
        ) : workflow === LEDGER ? (
          <>
            For the demo: run <code>python3 testpack/ledger_samples.py</code>, then choose{" "}
            <code>testpack/out/ledger/ledger.pdf</code>, or <code>ledger-broken.pdf</code> in a second case to see a balance
            that breaks. Mark the data as synthetic. One statement per case.
          </>
        ) : (
          <>
            For the demo: choose the two tradebooks in <code>testpack/out/seeded</code> and mark the data as synthetic.
          </>
        )}
      </p>
    </>
  );
}

async function sha256(file: File): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("");
}
