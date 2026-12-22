"use client";

import { CheckCircle2, FileSpreadsheet, Loader2, Trash2, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { api, problemText, type CaseRecord, type Workflow } from "@/lib/api";
import { fileSize } from "@/lib/format";
import { REFERENCES, referenceTitle } from "@/lib/workflow";
import { Badge, Notice } from "../common/ui";

// Reference files a workflow reads beside the client's statements, such as SBI's rates. One file per
// kind: a new one replaces the old, and the case shows only what the service has stored.
export default function ReferencesStep({
  kase,
  workflow,
  onChange,
}: {
  kase: CaseRecord;
  workflow: Workflow;
  onChange: (kase: CaseRecord) => void;
}) {
  return (
    <div className="stack">
      <p className="muted">
        This workflow also reads {workflow.references.length === 1 ? "a reference file" : "reference files"}. They are checked as a run
        checks them, and the run records each one&apos;s SHA-256 in its manifest.
      </p>
      {workflow.references.map((kind) => (
        <ReferenceSlot key={kind} kase={kase} kind={kind} onChange={onChange} />
      ))}
    </div>
  );
}

function ReferenceSlot({ kase, kind, onChange }: { kase: CaseRecord; kind: string; onChange: (kase: CaseRecord) => void }) {
  const stored = kase.references?.[kind];
  const about = REFERENCES[kind];
  const picker = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState<"upload" | "remove" | null>(null);
  const [error, setError] = useState("");

  async function upload(file: File) {
    setBusy("upload");
    setError("");
    try {
      await api.putReference(kase.id, kind, file);
      onChange(await api.getCase(kase.id));
    } catch (problem) {
      setError(`${file.name} was refused: ${problemText(problem, "the file was not stored.")}`);
    } finally {
      setBusy(null);
    }
  }

  async function remove() {
    setBusy("remove");
    setError("");
    try {
      onChange(await api.removeReference(kase.id, kind));
    } catch (problem) {
      setError(problemText(problem, "The reference file was not removed."));
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="section" aria-labelledby={`reference-${kind}`}>
      <div className="section-head">
        <div className="row">
          <FileSpreadsheet size={16} aria-hidden="true" className="faint" />
          <h3 id={`reference-${kind}`} style={{ fontSize: 14 }}>
            {referenceTitle(kind)}
          </h3>
          <code className="tiny faint">{kind}</code>
        </div>
        {stored ? <Badge tone="good">Stored</Badge> : <Badge tone="warn">Needed for a run</Badge>}
      </div>
      <div className="section-body stack">
        {about && (
          <p className="small muted">
            {about.use} Expected: {about.file}.
          </p>
        )}
        {stored && (
          <div className="row small">
            <CheckCircle2 size={16} aria-hidden="true" style={{ color: "var(--good)" }} />
            <span className="mono">{stored.name}</span>
            <span className="faint">
              {fileSize(stored.size)} · SHA-256 <span className="mono">{stored.sha256.slice(0, 12)}…</span>
            </span>
          </div>
        )}
        {error && <Notice tone="bad">{error}</Notice>}
        <div className="row">
          <button type="button" className="btn" onClick={() => picker.current?.click()} disabled={busy !== null}>
            {busy === "upload" ? <Loader2 size={14} className="spin" aria-hidden="true" /> : <Upload size={14} aria-hidden="true" />}
            {busy === "upload" ? "Checking the file…" : stored ? "Replace file" : "Choose file"}
          </button>
          {stored && (
            <button type="button" className="btn ghost danger" onClick={remove} disabled={busy !== null}>
              {busy === "remove" ? <Loader2 size={14} className="spin" aria-hidden="true" /> : <Trash2 size={14} aria-hidden="true" />}
              Remove
            </button>
          )}
          <input
            ref={picker}
            type="file"
            className="sr-only"
            aria-label={`Choose the ${referenceTitle(kind)} file`}
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = "";
              if (file) void upload(file);
            }}
          />
        </div>
      </div>
    </section>
  );
}
