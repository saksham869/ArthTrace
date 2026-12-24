"use client";

import { ArrowRight, FileText, Play } from "lucide-react";
import Link from "next/link";
import { runPath } from "@/lib/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, ApiError, problemText, type CaseRecord, type ConsentRecord, type Workflow } from "@/lib/api";
import { fileSize, formatDateTime, plural, taxYearLabel } from "@/lib/format";
import { rememberCase } from "@/lib/storage";
import { latestRun, readiness, referenceTitle, workflowShort } from "@/lib/workflow";
import { usePageContext } from "../shell/AppShell";
import { Badge, EmptyState, ErrorState, Loading, Notice, OriginBadge, PageHeader } from "../common/ui";
import DeleteCase from "./DeleteCase";

// One case as the service holds it: what it has, what it still needs, and every run it has had.
export default function CaseView({ caseId }: { caseId: string }) {
  const [kase, setKase] = useState<CaseRecord | null>(null);
  const [workflow, setWorkflow] = useState<Workflow | undefined>(undefined);
  const [failure, setFailure] = useState<{ status: number; message: string } | null>(null);
  usePageContext(kase ? `Case ${kase.case_ref}` : "Case", kase?.firm_ref ?? null);

  const load = useCallback(() => {
    setFailure(null);
    if (!/^[0-9a-f]{16}$/.test(caseId)) {
      setFailure({ status: 404, message: "That address does not name a case." });
      return;
    }
    api.getCase(caseId).then(
      (record) => {
        setKase(record);
        rememberCase({ case_id: record.id, firm_ref: record.firm_ref, case_ref: record.case_ref, tax_year: record.tax_year, workflow: record.workflow, last_run_id: latestRun(record) });
        api.workflows().then((listed) => setWorkflow(listed.find((item) => item.id === record.workflow)), () => undefined);
      },
      (problem) => setFailure({ status: problem instanceof ApiError ? problem.status : 0, message: problemText(problem, "The case could not be loaded.") }),
    );
  }, [caseId]);

  useEffect(load, [load]);

  if (failure) {
    return failure.status === 404 ? (
      <EmptyState title="No such case" action={<Link href="/cases" className="btn">Cases</Link>}>
        {failure.message}
      </EmptyState>
    ) : (
      <ErrorState title="The case could not be loaded" message={failure.message} onRetry={load} />
    );
  }
  if (!kase) return <Loading text="Loading the case…" />;

  const ready = readiness(kase, workflow);
  const consent = kase.consent as ConsentRecord | null | undefined;
  const runs = [...(kase.runs ?? [])].reverse();
  const latest = latestRun(kase);

  return (
    <>
      <PageHeader
        title={`Case ${kase.case_ref}`}
        description={`${workflowShort(kase.workflow)} · ${kase.firm_ref} · ${taxYearLabel(kase.tax_year)}`}
        actions={
          <>
            <Link href={`/?case=${kase.id}`} className="btn">
              {ready.ready ? "Review and run" : "Continue setting up"} <ArrowRight size={14} aria-hidden="true" />
            </Link>
            {latest && (
              <Link href={runPath(latest)} className="btn primary">
                <Play size={14} aria-hidden="true" /> Open latest run
              </Link>
            )}
          </>
        }
      />
      <div className="grid-2">
        <section className="section" aria-labelledby="case-holds">
          <div className="section-head">
            <h2 id="case-holds" style={{ fontSize: 16 }}>
              What the case holds
            </h2>
            <OriginBadge origin={kase.origin} />
          </div>
          <div className="section-body stack">
            <dl className="meta-grid">
              <div>
                <dt>Case id</dt>
                <dd className="mono">{kase.id}</dd>
              </div>
              <div>
                <dt>Workflow</dt>
                <dd className="mono">{kase.workflow}</dd>
              </div>
              <div>
                <dt>Consent</dt>
                <dd>{consent ? `Recorded ${formatDateTime(consent.given_at)}` : <span className="waiting">Not recorded</span>}</dd>
              </div>
              <div>
                <dt>CA inputs</dt>
                <dd className="small">
                  {Object.entries(kase.ca_inputs ?? {}).length ? (
                    <span className="mono">{Object.entries(kase.ca_inputs ?? {}).map(([name, value]) => `${name} = ${value}`).join(", ")}</span>
                  ) : (
                    <span className="faint">None given</span>
                  )}
                </dd>
              </div>
            </dl>
            <div>
              <h3 style={{ fontSize: 14, marginBottom: 8 }}>Source documents ({kase.documents.length})</h3>
              {kase.documents.length ? (
                <ul className="files" style={{ marginTop: 0 }}>
                  {kase.documents.map((document) => (
                    <li key={document.sha256}>
                      <FileText size={16} aria-hidden="true" className="faint" />
                      <div className="stack" style={{ gap: 2 }}>
                        <span className="name">{document.name}</span>
                        <span className="tiny faint">
                          {fileSize(document.size)} · SHA-256 <span className="mono">{document.sha256.slice(0, 12)}…</span>
                        </span>
                      </div>
                      <span />
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="small faint">None yet.</p>
              )}
            </div>
            {(workflow?.references ?? Object.keys(kase.references ?? {})).map((kind) => (
              <div key={kind} className="row small">
                <span>{referenceTitle(kind)}:</span>
                {kase.references?.[kind] ? <span className="mono">{kase.references[kind].name}</span> : <Badge tone="warn">Needed</Badge>}
              </div>
            ))}
            {!ready.ready && <Notice tone="warn">Before it can run, the case needs {ready.missing.join(", ")}.</Notice>}
          </div>
        </section>

        <section className="section" aria-labelledby="case-runs">
          <div className="section-head">
            <h2 id="case-runs" style={{ fontSize: 16 }}>
              Runs
            </h2>
            <span className="small faint">{plural(runs.length, "run")}, last made first</span>
          </div>
          <div className="section-body flush">
            {runs.length === 0 ? (
              <EmptyState title="No runs yet">A run reads the case&apos;s files and gives every figure with its evidence.</EmptyState>
            ) : (
              <ul className="files" style={{ margin: 0, border: 0 }}>
                {runs.map((id) => (
                  <li key={id} style={{ gridTemplateColumns: "minmax(0, 1fr) auto" }}>
                    <span className="row">
                      <Link href={runPath(id)} className="mono">
                        {id}
                      </Link>
                      {id === latest && <Badge tone="accent" title="The run the case's inputs give now">Latest</Badge>}
                    </span>
                    <Link href={runPath(id)} className="btn sm">
                      Open
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div className="section-body" style={{ borderTop: "1px solid var(--border)" }}>
            <p className="small faint">
              Every run stays as it was made. A decision, a new input or a change in the firm&apos;s rule sign-offs makes a new run beside it; going back to
              earlier inputs gives the earlier run again, which is then the latest.
            </p>
          </div>
        </section>
      </div>
      <DeleteCase kase={kase} />
    </>
  );
}
