"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, FNO, problemText, type RuleVersion, type Workflow } from "@/lib/api";
import { ruleDates, rulesHref } from "@/lib/rules";
import { orderWorkflows, REFERENCES, referenceTitle } from "@/lib/workflow";
import { usePageContext } from "../shell/AppShell";
import { Badge, ErrorState, Loading, PageHeader } from "../common/ui";

// The workflows this service runs, as GET /workflows lists them.
export default function WorkflowList() {
  const [workflows, setWorkflows] = useState<Workflow[] | null>(null);
  const [rules, setRules] = useState<RuleVersion[]>([]);
  const [error, setError] = useState("");
  usePageContext("Workflows");

  const load = useCallback(() => {
    setError("");
    api.workflows().then(
      (listed) => setWorkflows(orderWorkflows(listed)),
      (problem) => setError(problemText(problem, "The workflows could not be loaded.")),
    );
    api.rules().then(setRules, () => setRules([])); // the rules add to the list; the list stands without them
  }, []);
  useEffect(load, [load]);

  if (error) return <ErrorState title="The service did not answer" message={error} onRetry={load} />;
  if (!workflows) return <Loading text="Loading the workflows…" />;

  return (
    <>
      <PageHeader
        title="Workflows"
        description="What this service can reconcile. Each workflow is a pack of readers, checks and rules on the same engine: the same evidence chain, manifest and evidence pack."
      />
      <div className="stack" style={{ gap: 16 }}>
        {workflows.map((workflow) => (
          <section key={workflow.id} id={workflow.id} className="section" aria-labelledby={`title-${workflow.id}`} style={{ scrollMarginTop: 64 }}>
            <div className="section-head">
              <div className="stack" style={{ gap: 2 }}>
                <span className="row">
                  <h2 id={`title-${workflow.id}`} style={{ fontSize: 16 }}>
                    {workflow.title}
                  </h2>
                  {workflow.id === FNO && <Badge tone="accent">Main workflow</Badge>}
                </span>
                <span className="mono tiny faint">
                  {workflow.id} {workflow.version}
                </span>
              </div>
              <Link href={`/?workflow=${workflow.id}`} className="btn">
                Start a case <ArrowRight size={14} aria-hidden="true" />
              </Link>
            </div>
            <div className="section-body">
              <dl className="review">
                <div className="review-item">
                  <dt>Reads</dt>
                  <dd>{workflow.reads}</dd>
                </div>
                <div className="review-item">
                  <dt>Inputs</dt>
                  <dd className="mono small">{workflow.inputs.join(", ")}</dd>
                </div>
                <div className="review-item">
                  <dt>Reference files</dt>
                  <dd>
                    {workflow.references.length
                      ? workflow.references.map((kind) => (
                          <span key={kind}>
                            {referenceTitle(kind)} <span className="mono tiny faint">{kind}</span>
                            {REFERENCES[kind] && <span className="small muted"> · {REFERENCES[kind].use}</span>}
                          </span>
                        ))
                      : "None"}
                  </dd>
                </div>
                <div className="review-item">
                  <dt>CA inputs</dt>
                  <dd>
                    {workflow.ca_inputs?.length
                      ? workflow.ca_inputs.map((spec) => (
                          <span key={spec.name}>
                            <strong style={{ fontWeight: 500 }}>{spec.label}</strong> <span className="mono tiny faint">{spec.name}</span>
                            <span className="small muted"> · {spec.help}</span>
                          </span>
                        ))
                      : "None"}
                  </dd>
                </div>
                {rules.some((rule) => rule.workflows.includes(workflow.id)) && (
                  <div className="review-item">
                    <dt>Rules</dt>
                    <dd>
                      {rules
                        .filter((rule) => rule.workflows.includes(workflow.id))
                        .map((rule) => (
                          <span key={`${rule.id}-${rule.version}-${rule.params_sha256}`}>
                            <Link href={rulesHref(null, rule)} className="mono small">
                              {rule.id} {rule.version}
                            </Link>
                            <span className="small muted">
                              {" "}
                              · {rule.basis}
                              {ruleDates(rule) ? ` · ${ruleDates(rule)}` : ""}
                            </span>
                          </span>
                        ))}
                    </dd>
                  </div>
                )}
              </dl>
            </div>
          </section>
        ))}
      </div>
    </>
  );
}
