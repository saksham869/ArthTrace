"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { ApiError, API, type CaseRecord, type Run, call, post } from "@/lib/api";

// Upload: one case, consent first, then the broker files, then a run.
export default function NewCase() {
  const router = useRouter();
  const [firmRef, setFirmRef] = useState("FIRM-DEMO");
  const [caseRef, setCaseRef] = useState("");
  const [taxYear, setTaxYear] = useState("2025-26");
  const [origin, setOrigin] = useState<"real" | "synthetic">("synthetic");
  const [noticeVersion, setNoticeVersion] = useState("v1");
  const [channel, setChannel] = useState("signed form");
  const [consented, setConsented] = useState(false);
  const [files, setFiles] = useState<FileList | null>(null);
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState("");
  const [error, setError] = useState("");
  const [kase, setKase] = useState<CaseRecord | null>(null);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    if (!files || files.length === 0) return setError("Choose the broker files first.");
    if (!consented) return setError("A run needs the client's consent. Tick the consent box once it is recorded.");
    setBusy(true);
    try {
      setStep("Creating the case");
      const created = await post<CaseRecord>("/cases", { firm_ref: firmRef, case_ref: caseRef, tax_year: taxYear, origin });
      setKase(created);
      setStep("Recording consent");
      await post(`/cases/${created.id}/consent`, {
        notice_version: noticeVersion,
        purposes: ["tax_working_paper"],
        data_categories: ["broker_statements"],
        given_at: new Date().toISOString(),
        channel,
      });
      setStep("Uploading files");
      const known = new Set(created.documents.map((document) => document.sha256));
      const form = new FormData();
      let fresh = 0;
      for (const file of Array.from(files)) {
        const digest = await sha256(file);
        if (!known.has(digest)) {
          form.append("files", file, file.name);
          fresh += 1;
        }
      }
      if (fresh > 0) await call(`/cases/${created.id}/documents`, { method: "POST", body: form });
      setStep("Running the engine");
      const run = await post<Run>(`/cases/${created.id}/runs`);
      router.push(`/runs/${run.id}`);
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : `Could not reach the service at ${API}. Is it running?`);
      setBusy(false);
      setStep("");
      if (problem instanceof ApiError && caseRef) {
        // Show what the case already holds, so a wrong file can be taken out.
        try {
          const created = await post<CaseRecord>("/cases", { firm_ref: firmRef, case_ref: caseRef, tax_year: taxYear, origin });
          setKase(created);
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
      <p className="note">
        Files go to the local service only. Use a client reference, never a name or PAN.
      </p>
      <form className="grid" onSubmit={submit}>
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
          <span>The client consented to this use of their broker statements (purpose: tax working paper).</span>
        </span>
        <label htmlFor="files">Broker files</label>
        <span style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <input id="files" type="file" multiple onChange={(e) => setFiles(e.target.files)} />
          <span className="meta">Only the broker&apos;s files: today, Zerodha tradebook CSVs.</span>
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
          <p className="note">Remove any file that is not a broker file, then click Run again.</p>
        </div>
      )}
      <p className="note" style={{ marginTop: 24 }}>
        For the demo: choose the two tradebooks in <code>testpack/out/seeded</code> and mark the data as synthetic.
      </p>
    </>
  );
}

async function sha256(file: File): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("");
}
