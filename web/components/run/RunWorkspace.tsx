"use client";

import { ArrowRight, History } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { api, ApiError, DIVIDENDS, problemText, type CaseRecord, type DecisionRecord, type Exception, type Figure, type Run, type Workflow } from "@/lib/api";
import { plural } from "@/lib/format";
import { afterChange, afterDecision, bannerText, casePath, readRunBanner, runPath, type RunChange } from "@/lib/navigation";
import { rememberCase } from "@/lib/storage";
import { groupFigures, latestRun } from "@/lib/workflow";
import { usePageContext, useShell } from "../shell/AppShell";
import { EmptyState, ErrorState, Loading, Notice } from "../common/ui";
import EvidenceDrawer from "../evidence/EvidenceDrawer";
import ExceptionDrawer from "../exceptions/ExceptionDrawer";
import ExceptionTable from "../exceptions/ExceptionTable";
import CreditPanel from "./CreditPanel";
import ExportPanel from "./ExportPanel";
import FiguresTable from "./FiguresTable";
import RunHeader from "./RunHeader";
import RulesNotice from "./RulesNotice";
import HolderPanel from "./HolderPanel";
import WorkflowPanel from "./WorkflowPanel";

type Load<T> = { state: "loading" } | { state: "ok"; value: T } | { state: "failed"; status: number; message: string };

function typing(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName);
}

// Enter belongs to whatever has focus when that is a control or a row of its own.
function interactive(target: EventTarget | null): boolean {
  return target instanceof HTMLElement && Boolean(target.closest("a, button, input, select, textarea, summary, [role=button], [role=radio], tr.pick"));
}

export default function RunWorkspace({ runId }: { runId: string }) {
  const router = useRouter();
  const params = useSearchParams();
  const { toast } = useShell();
  const [run, setRun] = useState<Load<Run>>({ state: "loading" });
  const [exceptions, setExceptions] = useState<Load<Exception[]>>({ state: "loading" });
  const [kase, setKase] = useState<CaseRecord | null>(null);
  const [workflow, setWorkflow] = useState<Workflow | undefined>(undefined);
  const [trace, setTrace] = useState<{ id: string; label: string } | null>(null);
  const [selected, setSelected] = useState(0);
  const [openException, setOpenException] = useState<number | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [misfiled, setMisfiled] = useState<{ caseId: string; runId: string } | null>(null);

  const banner = readRunBanner(runId, params);
  usePageContext(`Run ${runId}`, kase?.firm_ref ?? null);

  const loadExceptions = useCallback(() => {
    setExceptions({ state: "loading" });
    api.exceptions(runId).then(
      (answer) => setExceptions({ state: "ok", value: answer.exceptions }),
      (problem) => setExceptions({ state: "failed", status: problem instanceof ApiError ? problem.status : 0, message: problemText(problem) }),
    );
  }, [runId]);

  useEffect(() => {
    const controller = new AbortController();
    setRun({ state: "loading" });
    api.getRun(runId, controller.signal).then(
      (loaded) => {
        setRun({ state: "ok", value: loaded });
        api.getCase(loaded.case_id, controller.signal).then(
          (record) => {
            setKase(record);
            rememberCase({
              case_id: record.id,
              firm_ref: record.firm_ref,
              case_ref: record.case_ref,
              tax_year: record.tax_year,
              workflow: record.workflow,
              last_run_id: latestRun(record) ?? loaded.id,
            });
          },
          () => setKase(null), // the run stands on its own; the case only adds its references
        );
        api.workflows().then(
          (listed) => setWorkflow(listed.find((item) => item.id === loaded.workflow.id)),
          () => setWorkflow(undefined),
        );
      },
      (problem) => {
        if (controller.signal.aborted) return;
        setRun({ state: "failed", status: problem instanceof ApiError ? problem.status : 0, message: problemText(problem, "The run could not be loaded.") });
      },
    );
    loadExceptions();
    return () => controller.abort();
  }, [runId, attempt, loadExceptions]);

  const list = exceptions.state === "ok" ? exceptions.value : [];
  const openCount = list.filter((item) => item.status === "open").length;

  // J and K move through the exceptions, Enter opens one, Escape closes a panel. Never while typing.
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey || typing(event.target)) return;
      if (trace || !list.length) return;
      const key = event.key.toLowerCase();
      if (key === "j" || key === "k") {
        event.preventDefault();
        const next = Math.min(list.length - 1, Math.max(0, (openException ?? selected) + (key === "j" ? 1 : -1)));
        setSelected(next);
        if (openException !== null) setOpenException(next);
        else document.getElementById(`exception-${next}`)?.focus();
      } else if (key === "enter" && openException === null && !interactive(event.target)) {
        event.preventDefault();
        setOpenException(selected);
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [list.length, selected, openException, trace]);

  const groups = useMemo(() => (run.state === "ok" ? groupFigures(run.value.workflow.id, run.value.figures) : []), [run]);
  const fileNames = useMemo(() => Object.fromEntries((kase?.documents ?? []).map((document) => [document.sha256, document.name])), [kase]);

  const onTrace = useCallback((figure: Figure) => setTrace({ id: figure.id, label: figure.label }), []);
  const closeTrace = useCallback(() => setTrace(null), []);
  const closeException = useCallback(() => setOpenException(null), []);

  function moveTo(next: Run, why: RunChange) {
    if (!kase || run.state !== "ok") return;
    rememberCase({ case_id: kase.id, firm_ref: kase.firm_ref, case_ref: kase.case_ref, tax_year: kase.tax_year, workflow: kase.workflow, last_run_id: next.id });
    const href = afterChange(run.value.id, next.id, why);
    if (!href) {
      const same = { decision: "the same decision", inputs: "the same inputs", rules: "the same sign-offs" }[why];
      toast("info", `Nothing changed: ${same} give${why === "decision" ? "s" : ""} the same run.`);
      loadExceptions();
      return;
    }
    router.push(href);
  }

  function decided(result: { decision: DecisionRecord; run: Run }) {
    setOpenException(null);
    if (run.state !== "ok") return;
    const outcome = afterDecision(run.value, result.run);
    if (outcome.kind === "elsewhere") {
      setMisfiled({ caseId: outcome.caseId, runId: outcome.runId });
      toast("bad", "The service recorded this decision in another case that holds the same files. Nothing changed in this case.");
      return;
    }
    moveTo(result.run, "decision");
  }

  // The firm's sign-offs changed since this run: the case's next run records them.
  async function runForRules() {
    if (!kase) return;
    try {
      moveTo(await api.startRun(kase.id), "rules");
    } catch (problem) {
      toast("bad", `The run did not start: ${problemText(problem)}`);
    }
  }

  async function runAgain(record: CaseRecord) {
    setKase(record);
    try {
      moveTo(await api.startRun(record.id), "inputs");
    } catch (problem) {
      toast("bad", `The inputs were saved, but the run did not start: ${problemText(problem)}`);
    }
  }

  if (run.state === "loading") return <Loading text={`Loading run ${runId}…`} />;
  if (run.state === "failed") {
    return run.status === 404 ? (
      <EmptyState
        title="No such run"
        action={
          <Link href="/cases" className="btn">
            Recent cases
          </Link>
        }
      >
        The service has no run {runId}. Runs are kept by the service on this computer; it may have been started with another data folder.
      </EmptyState>
    ) : (
      <ErrorState title="The run could not be loaded" message={run.message} onRetry={() => setAttempt((count) => count + 1)} />
    );
  }

  const current = run.value;
  const newest = kase ? latestRun(kase) : null;
  const stale = Boolean(newest && newest !== current.id && !banner);

  return (
    <div className="stack" style={{ gap: 16 }}>
      <RunHeader run={current} kase={kase} workflow={workflow} />

      {misfiled && (
        <Notice tone="bad">
          <strong>Your decision was recorded in another case.</strong> The service found this exception in case{" "}
          <Link href={casePath(misfiled.caseId)} className="mono">
            {misfiled.caseId}
          </Link>
          , which holds the same files, and made its run{" "}
          <Link href={runPath(misfiled.runId)} className="mono">
            {misfiled.runId}
          </Link>{" "}
          there. This case and this run are unchanged.
        </Notice>
      )}
      {banner && (
        <Notice tone="good">
          <strong>{bannerText(banner)}.</strong> This is the new run, <span className="mono">{current.id}</span>. The run before it,{" "}
          <Link href={runPath(banner.previous)} className="mono">
            {banner.previous}
          </Link>
          , stays exactly as it was.
        </Notice>
      )}
      {stale && newest && (
        <Notice tone="warn">
          This is an earlier run of the case. A newer one exists:{" "}
          <Link href={runPath(newest)} className="mono">
            {newest}
          </Link>
          . This run stays as it was, for the record.
        </Notice>
      )}
      <RulesNotice run={current} kase={kase} newest={!stale && (!newest || newest === current.id)} onRunAgain={runForRules} />

      <nav className="row small" aria-label="On this page">
        <a href="#figures">Figures</a>
        <span className="faint">·</span>
        {current.workflow.id === DIVIDENDS && (
          <>
            <a href="#credit">Foreign tax credit</a>
            <span className="faint">·</span>
          </>
        )}
        <a href="#exceptions">Exceptions{exceptions.state === "ok" ? ` (${list.length})` : ""}</a>
        <span className="faint">·</span>
        <a href="#export">Evidence pack</a>
        {kase && (kase.runs?.length ?? 0) > 1 && (
          <>
            <span className="faint">·</span>
            <Link href={casePath(kase.id)} className="row" style={{ gap: 4 }}>
              <History size={14} aria-hidden="true" /> {plural(kase.runs?.length ?? 0, "run")} of this case
            </Link>
          </>
        )}
      </nav>

      <section className="section" id="figures" aria-labelledby="figures-title">
        <div className="section-head">
          <div>
            <h2 id="figures-title" style={{ fontSize: 16 }}>
              Figures
            </h2>
            <p>Every figure opens its evidence: the records behind it, and the line in the file each came from.</p>
          </div>
        </div>
        <div className="section-body flush">
          {groups.length ? <FiguresTable groups={groups} onTrace={onTrace} /> : <EmptyState title="No figures">This run reported no figures.</EmptyState>}
        </div>
        <div className="section-body stack" style={{ borderTop: "1px solid var(--border)", gap: 14 }}>
          <WorkflowPanel run={current} />
          <HolderPanel check={current.holders} fileNames={fileNames} />
        </div>
      </section>

      {current.workflow.id === DIVIDENDS && (
        <section className="section" id="credit" aria-labelledby="credit-title">
          <div className="section-head">
            <div>
              <h2 id="credit-title" style={{ fontSize: 16 }}>
                Foreign tax credit{current.foreign_tax ? `: ${current.foreign_tax.statement.form}` : ""}
              </h2>
              <p>For tax withheld abroad on these dividends.</p>
            </div>
          </div>
          <div className="section-body">
            <CreditPanel run={current} kase={kase} specs={workflow?.ca_inputs ?? []} onTrace={onTrace} onRunAgain={runAgain} />
          </div>
        </section>
      )}

      <section className="section" id="exceptions" aria-labelledby="exceptions-title">
        <div className="section-head">
          <div>
            <h2 id="exceptions-title" style={{ fontSize: 16 }}>
              Exceptions
            </h2>
            <p>What the engine could not settle on its own. Your decision makes a new run; this one stays as it is.</p>
          </div>
          {list.length > 0 && (
            <span className="tiny faint hide-narrow">
              <kbd>J</kbd> <kbd>K</kbd> move · <kbd>Enter</kbd> opens · <kbd>Esc</kbd> closes
            </span>
          )}
        </div>
        <div className="section-body flush">
          {exceptions.state === "loading" ? (
            <div className="section-body">
              <Loading text="Loading the exceptions…" />
            </div>
          ) : exceptions.state === "failed" ? (
            <ErrorState title="The exceptions could not be loaded" message={exceptions.message} onRetry={loadExceptions} />
          ) : list.length === 0 ? (
            <EmptyState title="No exceptions">The engine settled every line of this run on its own.</EmptyState>
          ) : (
            <ExceptionTable exceptions={list} selected={selected} onSelect={setSelected} onOpen={(index) => setOpenException(index)} />
          )}
        </div>
      </section>

      <section className="section" id="export" aria-labelledby="export-title">
        <div className="section-head">
          <div>
            <h2 id="export-title" style={{ fontSize: 16 }}>
              Evidence pack
            </h2>
            <p>Everything a reviewer needs to check this run without ArthTrace.</p>
          </div>
        </div>
        <div className="section-body">
          <ExportPanel run={current} open={openCount} />
        </div>
      </section>

      {kase && (
        <p className="small faint row">
          <Link href={casePath(kase.id)} className="row" style={{ gap: 4 }}>
            Case {kase.case_ref} <ArrowRight size={14} aria-hidden="true" />
          </Link>
        </p>
      )}

      <EvidenceDrawer start={trace} onClose={closeTrace} />
      {openException !== null && list[openException] && (
        <ExceptionDrawer
          runId={current.id}
          exception={list[openException]}
          position={openException}
          total={list.length}
          fileNames={fileNames}
          onClose={closeException}
          onDecided={decided}
        />
      )}
    </div>
  );
}
