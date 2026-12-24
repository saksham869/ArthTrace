"use client";

import { ArrowLeft, ArrowRight, Check } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { runPath } from "@/lib/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { api, FNO, problemText, type CaseRecord, type Workflow } from "@/lib/api";
import { rememberCase } from "@/lib/storage";
import { latestRun, orderWorkflows, readiness, workflowShort } from "@/lib/workflow";
import { usePageContext, useShell } from "../shell/AppShell";
import { ErrorState, Loading, Notice, PageHeader } from "../common/ui";
import CaInputsForm from "./CaInputsForm";
import CaseDetailsForm from "./CaseDetailsForm";
import ConsentStep from "./ConsentStep";
import DocumentUploader from "./DocumentUploader";
import ReferencesStep from "./ReferencesStep";
import ReviewStep from "./ReviewStep";
import WorkflowSelector from "./WorkflowSelector";

type StepId = "workflow" | "case" | "consent" | "documents" | "references" | "inputs" | "review";

const TITLES: Record<StepId, { title: string; lead: string }> = {
  workflow: { title: "Workflow", lead: "What the engine will reconcile. Each workflow reads its own statements and applies its own rules." },
  case: { title: "Case details", lead: "References only: the firm, the client's reference and the tax year. Never a client's name or PAN." },
  consent: { title: "Consent", lead: "Recorded before any file is uploaded. A run is refused without it." },
  documents: { title: "Source documents", lead: "The client's statements, as their broker or bank issued them." },
  references: { title: "Reference files", lead: "Files the rules need beside the statements." },
  inputs: { title: "CA inputs", lead: "Figures only you can give. You can also give them after the first run." },
  review: { title: "Review and run", lead: "Check what the run will read, then run it." },
};

export default function CaseFlow() {
  const router = useRouter();
  const params = useSearchParams();
  const { toast } = useShell();
  const [workflows, setWorkflows] = useState<Workflow[] | null>(null);
  const [loadError, setLoadError] = useState("");
  const [workflowId, setWorkflowId] = useState("");
  const [kase, setKase] = useState<CaseRecord | null>(null);
  const [step, setStep] = useState<StepId>("workflow");
  const [running, setRunning] = useState(false);
  const [runError, setRunError] = useState("");
  const [resumeError, setResumeError] = useState("");
  const resume = params.get("case");
  const wanted = params.get("workflow");

  usePageContext(kase ? `New case · ${kase.case_ref}` : "New case", kase?.firm_ref ?? null);

  const load = useCallback(() => {
    setLoadError("");
    api.workflows().then(
      (listed) => {
        const ordered = orderWorkflows(listed);
        setWorkflows(ordered);
        // ?workflow=<id> from the Workflows page picks one; otherwise F&O, the main workflow.
        const asked = ordered.find((item) => item.id === wanted);
        setWorkflowId((current) => current || (asked ?? ordered.find((item) => item.id === FNO) ?? ordered[0])?.id || "");
      },
      (problem) => setLoadError(problemText(problem, "The workflows could not be loaded.")),
    );
  }, [wanted]);

  useEffect(load, [load]);

  const workflow = workflows?.find((item) => item.id === workflowId);

  const steps = useMemo<StepId[]>(() => {
    const list: StepId[] = ["workflow", "case", "consent", "documents"];
    if (workflow?.references.length) list.push("references");
    if (workflow?.ca_inputs?.length) list.push("inputs");
    list.push("review");
    return list;
  }, [workflow]);

  const ready = readiness(kase, workflow);
  const referencesDone = Object.values(ready.references).every(Boolean);

  // How far the case lets you go: each step opens once the one before it is complete.
  const reachable = useCallback(
    (id: StepId): boolean => {
      switch (id) {
        case "workflow":
        case "case":
          return Boolean(workflow);
        case "consent":
          return Boolean(kase);
        case "documents":
          return Boolean(kase && ready.consent);
        case "references":
        case "inputs":
          return Boolean(kase && ready.consent && ready.documents);
        case "review":
          return Boolean(kase && ready.consent && ready.documents && referencesDone);
      }
    },
    [workflow, kase, ready.consent, ready.documents, referencesDone],
  );

  const firstOpen = useCallback(
    (record: CaseRecord, flow: Workflow): StepId => {
      const state = readiness(record, flow);
      if (!state.consent) return "consent";
      if (!state.documents) return "documents";
      if (Object.values(state.references).some((given) => !given)) return "references";
      return "review";
    },
    [],
  );

  // Continuing a case from the Cases page or its case page: ?case=<id>, an id and nothing else.
  useEffect(() => {
    if (!resume || !workflows || kase) return;
    if (!/^[0-9a-f]{16}$/.test(resume)) {
      setResumeError("That link does not name a case.");
      return;
    }
    api.getCase(resume).then(
      (record) => {
        const flow = workflows.find((item) => item.id === record.workflow);
        if (!flow) {
          setResumeError(`This case uses the workflow ${record.workflow}, which this service does not run.`);
          return;
        }
        setWorkflowId(flow.id);
        setKase(record);
        setStep(firstOpen(record, flow));
        rememberCase({ case_id: record.id, firm_ref: record.firm_ref, case_ref: record.case_ref, tax_year: record.tax_year, workflow: record.workflow, last_run_id: latestRun(record) });
      },
      (problem) => setResumeError(problemText(problem, "The case could not be loaded.")),
    );
  }, [resume, workflows, kase, firstOpen]);

  function update(record: CaseRecord) {
    setKase(record);
  }

  function created(record: CaseRecord, existing: boolean) {
    setKase(record);
    rememberCase({ case_id: record.id, firm_ref: record.firm_ref, case_ref: record.case_ref, tax_year: record.tax_year, workflow: record.workflow, last_run_id: latestRun(record) });
    if (existing) {
      const kind = record.origin === "real" ? "real client files" : "synthetic test data";
      toast("info", `This case already existed, marked as ${kind}: continuing it with what it already holds.`);
    }
    const flow = workflows?.find((item) => item.id === record.workflow);
    setStep(flow ? firstOpen(record, flow) : "consent");
  }

  async function run() {
    if (!kase || running) return;
    setRunning(true);
    setRunError("");
    try {
      const result = await api.startRun(kase.id);
      const known = (kase.runs ?? []).includes(result.id);
      rememberCase({ case_id: kase.id, firm_ref: kase.firm_ref, case_ref: kase.case_ref, tax_year: kase.tax_year, workflow: kase.workflow, last_run_id: result.id });
      if (known) toast("info", "Nothing has changed since this run: the same files and inputs give the same run.");
      router.push(runPath(result.id));
    } catch (problem) {
      setRunError(problemText(problem, "The run did not start."));
      setRunning(false);
    }
  }

  if (loadError) return <ErrorState title="The service did not answer" message={loadError} onRetry={load} />;
  if (!workflows || !workflow) return <Loading text="Loading the workflows this service runs…" />;

  const index = steps.indexOf(step);
  const next = steps[index + 1];
  const back = steps[index - 1];
  const canContinue =
    step === "workflow" ? Boolean(workflow) : step === "case" ? Boolean(kase) : step === "consent" ? ready.consent : step === "documents" ? ready.documents : step === "references" ? referencesDone : true;

  return (
    <>
      <PageHeader
        title={kase ? `Case ${kase.case_ref}` : "New case"}
        description={kase ? `${workflowShort(kase.workflow)} · ${kase.firm_ref}` : "Set up a case, add its source files and run the engine. Every figure it gives links back to a line in a file."}
      />
      {resumeError && (
        <div style={{ marginBottom: 16 }}>
          <Notice tone="bad">{resumeError}</Notice>
        </div>
      )}
      <ol className="stepper" aria-label="Steps">
        {steps.map((id, at) => {
          const state = id === step ? "current" : at < index || (reachable(id) && done(id)) ? "done" : "todo";
          const open = reachable(id);
          return (
            <li key={id} data-state={state}>
              <button type="button" onClick={() => open && setStep(id)} disabled={!open} aria-current={id === step ? "step" : undefined}>
                <span className="num-dot">{state === "done" ? <Check size={12} aria-hidden="true" /> : at + 1}</span>
                {TITLES[id].title}
              </button>
            </li>
          );
        })}
      </ol>

      <section className="section step-panel" aria-labelledby="step-title">
        <div className="section-head">
          <div>
            <h2 id="step-title" style={{ fontSize: 16 }}>
              {index + 1}. {TITLES[step].title}
            </h2>
            <p>{TITLES[step].lead}</p>
          </div>
        </div>
        <div className="section-body">
          {step === "workflow" && <WorkflowSelector workflows={workflows} value={workflowId} onChange={setWorkflowId} locked={Boolean(kase)} />}
          {step === "workflow" && kase && (
            <p className="small faint" style={{ marginTop: 12 }}>
              A case belongs to one workflow. To use another, start a new case.
            </p>
          )}
          {step === "case" && <CaseDetailsForm workflow={workflow} kase={kase} onCreated={created} />}
          {step === "consent" && kase && <ConsentStep kase={kase} onRecorded={update} />}
          {step === "documents" && kase && <DocumentUploader kase={kase} workflow={workflow} onChange={update} />}
          {step === "references" && kase && <ReferencesStep kase={kase} workflow={workflow} onChange={update} />}
          {step === "inputs" && kase && (
            <CaInputsForm
              kase={kase}
              specs={workflow.ca_inputs ?? []}
              onSaved={(record) => {
                update(record);
                toast("good", "CA inputs saved to the case. The next run records them.");
              }}
            />
          )}
          {step === "review" && kase && <ReviewStep kase={kase} workflow={workflow} running={running} error={runError} onRun={run} />}

          <div className="step-actions">
            {back ? (
              <button type="button" className="btn ghost" onClick={() => setStep(back)}>
                <ArrowLeft size={14} aria-hidden="true" /> Back
              </button>
            ) : (
              <span />
            )}
            {next && (
              <button type="button" className="btn" onClick={() => setStep(next)} disabled={!canContinue || !reachable(next)}>
                Continue <ArrowRight size={14} aria-hidden="true" />
              </button>
            )}
          </div>
        </div>
      </section>
    </>
  );

  function done(id: StepId): boolean {
    switch (id) {
      case "workflow":
        return Boolean(kase);
      case "case":
        return Boolean(kase);
      case "consent":
        return ready.consent;
      case "documents":
        return ready.documents;
      case "references":
        return referencesDone;
      case "inputs":
        return Object.keys(kase?.ca_inputs ?? {}).length > 0;
      case "review":
        return false;
    }
  }
}
