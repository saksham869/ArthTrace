"use client";

import { Loader2, Plus } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useDeferredValue, useEffect, useMemo, useState } from "react";
import { AIS, api, PAYMENTS, problemText, SETTLEMENTS, TDS, type CaseBrief } from "@/lib/api";
import { caseStatus, choices, filtering, filterQuery, matches, NO_FILTERS, readFilters, STATUS_CHOICES, type CaseFilters } from "@/lib/cases";
import { formatDateTime, taxYearLabel } from "@/lib/format";
import { casePath, runPath } from "@/lib/navigation";
import { workflowShort } from "@/lib/workflow";
import { usePageContext } from "../shell/AppShell";
import { Badge, EmptyState, ErrorState, Loading, Notice, PageHeader } from "../common/ui";
import { useSampleCase } from "../settings/useSampleCase";

type Load = { state: "loading" } | { state: "ok"; value: CaseBrief[] } | { state: "failed"; message: string };

const ORIGIN_WORDS: Record<string, string> = { real: "Real client files", synthetic: "Synthetic test data" };

// Every case in this computer's data folder (GET /cases), the one changed last first, with what each needs next.
// The filters live in the address, so Back from a case returns to the same list.
export default function CaseList() {
  const params = useSearchParams();
  const [load, setLoad] = useState<Load>({ state: "loading" });
  const [filters, setFilters] = useState<CaseFilters>(() => readFilters(new URLSearchParams(params.toString())));
  const q = useDeferredValue(filters.q); // typing stays quick on a long list
  usePageContext("Cases");

  const read = useCallback(() => {
    setLoad({ state: "loading" });
    api.listCases().then(
      (value) => setLoad({ state: "ok", value }),
      (problem) => setLoad({ state: "failed", message: problemText(problem, "The cases could not be read.") }),
    );
  }, []);

  useEffect(() => {
    read();
  }, [read]);

  function change(next: Partial<CaseFilters>) {
    const merged = { ...filters, ...next };
    setFilters(merged);
    window.history.replaceState(null, "", `${window.location.pathname}${filterQuery(merged)}`);
  }

  const cases = load.state === "ok" ? load.value : null;
  const options = useMemo(() => choices(cases ?? []), [cases]);
  const shown = useMemo(() => (cases ?? []).filter((brief) => matches(brief, { ...filters, q })), [cases, filters, q]);
  const toDecide = useMemo(() => (cases ?? []).filter((brief) => caseStatus(brief).step === "decide").length, [cases]);

  const header = (
    <PageHeader
      title="Cases"
      description="Every case in this computer's data folder, the one changed last first."
      actions={
        <Link href="/" className="btn primary">
          <Plus size={14} aria-hidden="true" /> New case
        </Link>
      }
    />
  );

  if (load.state === "loading") return (
    <>
      {header}
      <Loading text="Reading the cases…" />
    </>
  );
  if (load.state === "failed") return (
    <>
      {header}
      <ErrorState title="The service did not answer" message={load.message} onRetry={read} />
    </>
  );
  if (load.value.length === 0) return (
    <>
      {header}
      <NoCases />
    </>
  );

  return (
    <>
      {header}
      <section className="section">
        <div className="case-filters" role="search" aria-label="Filter the cases">
          <div className="field case-search">
            <label htmlFor="case-search">Search</label>
            <input id="case-search" type="search" value={filters.q} onChange={(event) => change({ q: event.target.value })} placeholder="Client reference or case id" autoComplete="off" spellCheck={false} />
          </div>
          {options.firms.length > 1 ? (
            <Choice id="case-firm" label="Firm" value={filters.firm} all="All firms" onChange={(firm) => change({ firm })} options={options.firms.map((firm) => [firm, firm])} />
          ) : null}
          {options.workflows.length > 1 ? (
            <Choice id="case-workflow" label="Workflow" value={filters.workflow} all="All workflows" onChange={(workflow) => change({ workflow })} options={options.workflows.map((id) => [id, workflowShort(id)])} />
          ) : null}
          {options.years.length > 1 ? (
            <Choice id="case-year" label="Tax year" value={filters.year} all="All years" onChange={(year) => change({ year })} options={options.years.map((year) => [year, taxYearLabel(year)])} />
          ) : null}
          <Choice id="case-status" label="Next step" value={filters.status} all="Any" onChange={(status) => change({ status })} options={STATUS_CHOICES.map((choice) => [choice.value, choice.label])} />
          {options.origins.length > 1 ? (
            <Choice id="case-origin" label="Files" value={filters.origin} all="Real and synthetic" onChange={(origin) => change({ origin })} options={options.origins.map((origin) => [origin, ORIGIN_WORDS[origin] ?? origin])} />
          ) : null}
          {filtering(filters) ? (
            <button type="button" className="btn ghost sm case-clear" onClick={() => change(NO_FILTERS)}>
              Clear filters
            </button>
          ) : null}
        </div>
        <div className="case-count">
          <span role="status">{countWords(shown.length, cases?.length ?? 0)}</span>
          {toDecide > 0 && filters.status !== "decide" ? (
            <button type="button" className="link-button" onClick={() => change({ ...NO_FILTERS, status: "decide" })}>
              {toDecide === 1 ? "Show the case with exceptions to decide" : `Show the ${toDecide} cases with exceptions to decide`}
            </button>
          ) : null}
        </div>
        {shown.length === 0 ? (
          <EmptyState
            title="No case matches"
            action={
              <button type="button" className="btn" onClick={() => change(NO_FILTERS)}>
                Clear filters
              </button>
            }
          >
            Try fewer filters, or search for part of the client reference.
          </EmptyState>
        ) : (
          <div className="table-wrap">
            <table className="table case-table">
              <caption className="sr-only">Cases, the one changed last first</caption>
              <thead>
                <tr>
                  <th scope="col">Client reference</th>
                  <th scope="col">Workflow</th>
                  <th scope="col">Tax year</th>
                  <th scope="col">Firm</th>
                  <th scope="col">Next step</th>
                  <th scope="col">Last changed</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((brief) => (
                  <CaseRow key={brief.id} brief={brief} />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}

// "12 of 40 cases shown.": what the filters keep.
function countWords(shown: number, total: number): string {
  return shown === total ? `${total} ${total === 1 ? "case" : "cases"}.` : `${shown} of ${total} cases shown.`;
}

function Choice({
  id,
  label,
  value,
  all,
  options,
  onChange,
}: {
  id: string;
  label: string;
  value: string;
  all: string;
  options: [string, string][];
  onChange: (value: string) => void;
}) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <select id={id} value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">{all}</option>
        {options.map(([option, words]) => (
          <option key={option} value={option}>
            {words}
          </option>
        ))}
      </select>
    </div>
  );
}

function CaseRow({ brief }: { brief: CaseBrief }) {
  const status = caseStatus(brief);
  const badge = <Badge tone={status.tone}>{status.label}</Badge>;
  return (
    <tr>
      <td>
        <span className="case-name">
          <Link href={casePath(brief.id)}>{brief.case_ref}</Link>
          {brief.origin === "synthetic" ? (
            <Badge tone="info" title="Made-up test files">
              Synthetic
            </Badge>
          ) : null}
        </span>
        <span className="tiny faint mono case-id">{brief.id}</span>
      </td>
      <td className="small">{workflowShort(brief.workflow)}</td>
      <td className="small nowrap">{taxYearLabel(brief.tax_year)}</td>
      <td className="small nowrap">{brief.firm_ref}</td>
      <td>
        {brief.latest_run ? (
          <Link href={runPath(brief.latest_run)} className="case-step" aria-label={`${status.label}: open the latest run of ${brief.case_ref}`}>
            {badge}
          </Link>
        ) : (
          badge
        )}
      </td>
      <td className="small muted nowrap">{formatDateTime(brief.updated_at)}</td>
    </tr>
  );
}

function NoCases() {
  const sample = useSampleCase();
  const settlements = useSampleCase(SETTLEMENTS);
  const payments = useSampleCase(PAYMENTS);
  const ais = useSampleCase(AIS);
  const tds = useSampleCase(TDS);
  const failed = sample.error || settlements.error || payments.error || ais.error || tds.error;
  return (
    <section className="section">
      <EmptyState
        level={2}
        title="No cases yet"
        action={
          <span className="row" style={{ justifyContent: "center" }}>
            <Link href="/" className="btn">
              <Plus size={14} aria-hidden="true" /> Start a case
            </Link>
            <button type="button" className="btn" onClick={sample.open} disabled={sample.opening}>
              {sample.opening ? <Loader2 size={14} className="spin" aria-hidden="true" /> : null}
              {sample.opening ? "Opening the sample case…" : "Open the sample case"}
            </button>
            <button type="button" className="btn" onClick={settlements.open} disabled={settlements.opening}>
              {settlements.opening ? <Loader2 size={14} className="spin" aria-hidden="true" /> : null}
              {settlements.opening ? "Opening the settlements sample…" : "Open the settlements sample"}
            </button>
            <button type="button" className="btn" onClick={payments.open} disabled={payments.opening}>
              {payments.opening ? <Loader2 size={14} className="spin" aria-hidden="true" /> : null}
              {payments.opening ? "Opening the payments sample…" : "Open the payments sample"}
            </button>
            <button type="button" className="btn" onClick={ais.open} disabled={ais.opening}>
              {ais.opening ? <Loader2 size={14} className="spin" aria-hidden="true" /> : null}
              {ais.opening ? "Opening the AIS sample…" : "Open the AIS sample"}
            </button>
            <button type="button" className="btn" onClick={tds.open} disabled={tds.opening}>
              {tds.opening ? <Loader2 size={14} className="spin" aria-hidden="true" /> : null}
              {tds.opening ? "Opening the tax deducted sample…" : "Open the tax deducted sample"}
            </button>
          </span>
        }
      >
        Each case you start is kept in this computer&apos;s data folder and listed here. The sample case shows a finished run on made-up F&amp;O
        tradebooks; the settlements sample, a made-up payment gateway&apos;s settlements against the bank; the payments sample, a made-up
        company&apos;s approved payments against its bank&apos;s payment report; the AIS sample, a made-up client&apos;s AIS sales against the
        same F&amp;O sample&apos;s tradebooks; the tax deducted sample, a made-up client&apos;s Form 26AS against their bank statement.
      </EmptyState>
      {failed ? (
        <div className="section-body">
          <Notice tone="bad">The sample case did not open. {failed}</Notice>
        </div>
      ) : null}
    </section>
  );
}
