"use client";

import type { CaseRecord, Run, Workflow } from "@/lib/api";
import { formatDateTime, taxYearLabel } from "@/lib/format";
import { formulaCheckText, workflowShort } from "@/lib/workflow";
import { AwaitingBadge, Badge, CopyButton, OriginBadge } from "../common/ui";

// Who and what the run is, and the hash that identifies it: the same files, rules, inputs and decisions
// always give the same manifest, so the same hash.
export default function RunHeader({ run, kase, workflow }: { run: Run; kase: CaseRecord | null; workflow: Workflow | undefined }) {
  const check = formulaCheckText(run.formula_check);
  const awaiting = run.figures.some((figure) => figure.awaiting_ca_confirmation);
  return (
    <section className="section" aria-label="Run">
      <div className="section-body stack">
        <div className="spread" style={{ alignItems: "flex-start" }}>
          <div className="stack" style={{ gap: 4 }}>
            <span className="small faint">{workflow?.title ?? workflowShort(run.workflow.id)}</span>
            <h1>
              {kase ? `${kase.case_ref} · ${taxYearLabel(kase.tax_year)}` : `Run ${run.id}`}
            </h1>
          </div>
          <div className="row">
            <OriginBadge origin={run.origin} />
            {awaiting && <AwaitingBadge />}
          </div>
        </div>
        <dl className="meta-grid">
          <div>
            <dt>Run</dt>
            <dd className="row" style={{ gap: 6 }}>
              <span className="mono">{run.id}</span>
              <CopyButton text={run.id} label="Copy" />
            </dd>
          </div>
          <div>
            <dt>Made</dt>
            <dd>{formatDateTime(run.created_at)}</dd>
          </div>
          <div>
            <dt>Engine</dt>
            <dd className="mono">{run.engine}</dd>
          </div>
          <div>
            <dt>Workflow</dt>
            <dd className="mono">
              {run.workflow.id} {run.workflow.version}
            </dd>
          </div>
          {kase && (
            <div>
              <dt>Firm</dt>
              <dd>{kase.firm_ref}</dd>
            </div>
          )}
          <div>
            <dt>Case</dt>
            <dd className="mono">{run.case_id}</dd>
          </div>
        </dl>
        <div className="stack" style={{ gap: 6 }}>
          <span className="tiny faint">Manifest SHA-256: the run&apos;s identity</span>
          <div className="row" style={{ flexWrap: "nowrap", alignItems: "flex-start" }}>
            <code className="hash grow">{run.manifest_sha256}</code>
            <CopyButton text={run.manifest_sha256} label="Copy hash" />
          </div>
        </div>
        <div className="row">
          <Badge tone={check.tone}>{check.text}</Badge>
          {run.formula_check?.problems?.length > 0 && (
            <span className="small" style={{ color: "var(--bad)" }}>
              {run.formula_check.problems.join("; ")}
            </span>
          )}
        </div>
      </div>
    </section>
  );
}
