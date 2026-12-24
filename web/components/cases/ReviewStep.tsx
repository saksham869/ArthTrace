"use client";

import { CheckCircle2, CircleDashed, Loader2, Play } from "lucide-react";
import Link from "next/link";
import { runPath } from "@/lib/navigation";
import { type CaseRecord, type ConsentRecord, type Workflow } from "@/lib/api";
import { formatDateTime, plural, taxYearLabel } from "@/lib/format";
import { isFamily, latestRun, readiness, referenceTitle } from "@/lib/workflow";
import { Badge, Notice, OriginBadge } from "../common/ui";

// Everything the run will read, in one place, before it starts. The button is the only way to start it.
export default function ReviewStep({
  kase,
  workflow,
  running,
  error,
  onRun,
}: {
  kase: CaseRecord;
  workflow: Workflow;
  running: boolean;
  error: string;
  onRun: () => void;
}) {
  const ready = readiness(kase, workflow);
  const consent = kase.consent as ConsentRecord | null | undefined;
  const inputs = Object.entries(kase.ca_inputs ?? {});
  const specs = workflow.ca_inputs ?? [];
  const missingInputs = specs.filter((spec) => !isFamily(spec) && !(kase.ca_inputs ?? {})[spec.name]);
  const runs = kase.runs ?? [];
  const latest = latestRun(kase);

  return (
    <div className="stack">
      <dl className="review">
        <Item done label="Workflow">
          {workflow.title} <span className="faint mono tiny">{workflow.id} {workflow.version}</span>
        </Item>
        <Item done label="Case">
          <span className="row">
            {kase.firm_ref} · {kase.case_ref} · {taxYearLabel(kase.tax_year)} <OriginBadge origin={kase.origin} />
          </span>
          <span className="faint mono tiny">case {kase.id}</span>
        </Item>
        <Item done={ready.consent} label="Consent">
          {consent ? (
            <>
              Recorded {formatDateTime(consent.given_at)} · notice <span className="mono">{consent.notice_version}</span>
            </>
          ) : (
            "Not recorded: a run is refused without it."
          )}
        </Item>
        <Item done={ready.documents} label="Source documents">
          {kase.documents.length ? (
            <>
              {plural(kase.documents.length, "document")}:{" "}
              <span className="mono small">{kase.documents.map((document) => document.name).join(", ")}</span>
            </>
          ) : (
            "None yet: a run needs at least one."
          )}
        </Item>
        {workflow.references.map((kind) => (
          <Item key={kind} done={ready.references[kind]} label={referenceTitle(kind)}>
            {kase.references?.[kind] ? <span className="mono small">{kase.references[kind].name}</span> : "Not stored yet: this workflow needs it."}
          </Item>
        ))}
        {specs.length > 0 && (
          <Item done label="CA inputs" optional>
            {inputs.length ? (
              <span className="mono small">{inputs.map(([name, value]) => `${name} = ${value}`).join(" · ")}</span>
            ) : (
              "None given."
            )}
            {missingInputs.length > 0 && (
              <span className="small faint">
                Not given: {missingInputs.map((spec) => spec.label.toLowerCase()).join(", ")}. The figures that need {missingInputs.length === 1 ? "it" : "them"}{" "}
                will show &quot;Waiting for CA input&quot; until you give {missingInputs.length === 1 ? "it" : "them"}.
              </span>
            )}
          </Item>
        )}
      </dl>

      {runs.length > 0 && latest && (
        <Notice tone="info">
          This case has {plural(runs.length, "run")} already. The latest is{" "}
          <Link href={runPath(latest)} className="mono">
            {latest}
          </Link>
          . A run with the same files, inputs and decisions is the same run; anything new makes a new one, and earlier runs stay as they were.
        </Notice>
      )}
      {!ready.ready && <Notice tone="warn">Before it can run, the case needs {ready.missing.join(", ")}.</Notice>}
      {error && <Notice tone="bad">{error}</Notice>}
      <div className="row">
        <button type="button" className="btn primary" onClick={onRun} disabled={!ready.ready || running}>
          {running ? <Loader2 size={14} className="spin" aria-hidden="true" /> : <Play size={14} aria-hidden="true" />}
          {running ? "Running the engine…" : "Run reconciliation"}
        </button>
        {running && <span className="small faint">Reading, checking and computing every figure from the source files.</span>}
      </div>
    </div>
  );
}

function Item({ done, label, optional = false, children }: { done: boolean; label: string; optional?: boolean; children: React.ReactNode }) {
  return (
    <div className="review-item">
      <dt>
        {done ? (
          <CheckCircle2 size={16} aria-hidden="true" style={{ color: "var(--good)" }} />
        ) : (
          <CircleDashed size={16} aria-hidden="true" style={{ color: "var(--warn)" }} />
        )}
        <span>{label}</span>
        {optional && <Badge>Optional</Badge>}
        <span className="sr-only">{done ? "ready" : "missing"}</span>
      </dt>
      <dd>{children}</dd>
    </div>
  );
}
