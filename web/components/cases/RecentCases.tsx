"use client";

import { FolderOpen, Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { casePath, runPath } from "@/lib/navigation";
import { useEffect, useState } from "react";
import { taxYearLabel } from "@/lib/format";
import { forgetCase, readRecent, type RecentCase } from "@/lib/storage";
import { workflowShort } from "@/lib/workflow";
import { usePageContext } from "../shell/AppShell";
import { Badge, EmptyState, Loading, PageHeader } from "../common/ui";

// Cases opened on this computer. The service has no endpoint that lists cases, so this list lives in this
// browser: references and ids only, never documents, figures or names (API_GAPS.md).
export default function RecentCases() {
  const [items, setItems] = useState<RecentCase[] | null>(null);
  usePageContext("Recent cases");

  useEffect(() => setItems(readRecent()), []);

  return (
    <>
      <PageHeader
        title="Recent cases"
        description="Cases opened in this browser, newest first. The list is kept on this computer only: references and ids, never files or figures."
        actions={
          <Link href="/" className="btn primary">
            <Plus size={14} aria-hidden="true" /> New case
          </Link>
        }
      />
      <section className="section" aria-label="Recent cases">
        <div className="section-head">
          <div className="row">
            <h2 style={{ fontSize: 16 }}>On this computer</h2>
            {items && <Badge>{items.length}</Badge>}
          </div>
          <p>Removing a case here only removes it from this list. The service keeps the case and its runs.</p>
        </div>
        <div className="section-body flush">
          {items === null ? (
            <div className="section-body">
              <Loading text="Reading the list…" />
            </div>
          ) : items.length === 0 ? (
            <EmptyState
              title="No cases on this computer yet"
              action={
                <Link href="/" className="btn">
                  <Plus size={14} aria-hidden="true" /> Start a case
                </Link>
              }
            >
              A case appears here once you create or open it in this browser.
            </EmptyState>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Client reference</th>
                    <th>Firm</th>
                    <th>Tax year</th>
                    <th>Workflow</th>
                    <th>Last run</th>
                    <th>
                      <span className="sr-only">Actions</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((item) => (
                    <tr key={item.case_id}>
                      <td>
                        <Link href={casePath(item.case_id)}>{item.case_ref}</Link>
                        <div className="tiny faint mono">{item.case_id}</div>
                      </td>
                      <td>{item.firm_ref}</td>
                      <td>{taxYearLabel(item.tax_year)}</td>
                      <td className="small">{workflowShort(item.workflow)}</td>
                      <td>{item.last_run_id ? <Link href={runPath(item.last_run_id)} className="mono small">{item.last_run_id}</Link> : <span className="faint small">No run yet</span>}</td>
                      <td className="actions">
                        <span className="row" style={{ justifyContent: "flex-end", flexWrap: "nowrap" }}>
                          <Link href={casePath(item.case_id)} className="btn sm">
                            <FolderOpen size={14} aria-hidden="true" /> Open case
                          </Link>
                          {item.last_run_id && (
                            <Link href={runPath(item.last_run_id)} className="btn sm">
                              Open last run
                            </Link>
                          )}
                          <button type="button" className="btn ghost sm" onClick={() => setItems(forgetCase(item.case_id))} aria-label={`Remove ${item.case_ref} from this list`}>
                            <Trash2 size={14} aria-hidden="true" /> Remove
                          </button>
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>
    </>
  );
}
