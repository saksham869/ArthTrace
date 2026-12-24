"use client";

import { FilePlus2, FolderOpen, PanelLeftClose, PanelLeftOpen, Settings as SettingsIcon, ShieldCheck, TableProperties, Workflow as WorkflowIcon } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { api, type Workflow } from "@/lib/api";
import { orderWorkflows, workflowShort } from "@/lib/workflow";

export default function Sidebar({ collapsed, onToggle }: { collapsed: boolean; onToggle: () => void }) {
  const pathname = usePathname();
  const [workflows, setWorkflows] = useState<Workflow[]>([]);

  useEffect(() => {
    api.workflows().then((list) => setWorkflows(orderWorkflows(list)), () => setWorkflows([]));
  }, []);

  const current = (href: string) => (href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`));

  return (
    <aside className="sidebar" aria-label="ArthTrace">
      <Link className="brand" href="/" aria-label="ArthTrace, financial evidence infrastructure, new case">
        <span className="brand-mark" aria-hidden="true">
          {/* the logo's mark, from public/brand: a plain file, as the screens are built as plain files */}
          <img src="/brand/arthtrace-mark.png" width={194} height={128} alt="" />
        </span>
        <span className="brand-text">
          <span className="brand-name">ArthTrace</span>{" "}
          <span className="brand-sub">Financial evidence infrastructure</span>
        </span>
      </Link>
      <nav className="nav" aria-label="Main">
        <Link href="/" aria-current={current("/") ? "page" : undefined} title="New case">
          <FilePlus2 size={16} aria-hidden="true" />
          <span className="nav-text">New case</span>
        </Link>
        <Link href="/cases" aria-current={current("/cases") ? "page" : undefined} title="Cases">
          <FolderOpen size={16} aria-hidden="true" />
          <span className="nav-text">Cases</span>
        </Link>
        <Link href="/workflows" aria-current={current("/workflows") ? "page" : undefined} title="Workflows">
          <WorkflowIcon size={16} aria-hidden="true" />
          <span className="nav-text">Workflows</span>
        </Link>
        {workflows.length > 0 && (
          <div className="sub">
            {workflows.map((workflow) => (
              <Link key={workflow.id} href={`/workflows#${workflow.id}`} title={workflow.title}>
                <span className="nav-text">{workflowShort(workflow.id)}</span>
              </Link>
            ))}
          </div>
        )}
        <Link href="/rules" aria-current={current("/rules") ? "page" : undefined} title="Rules and sign-offs">
          <ShieldCheck size={16} aria-hidden="true" />
          <span className="nav-text">Rules</span>
        </Link>
        <Link href="/maps" aria-current={current("/maps") ? "page" : undefined} title="Maps of bank layouts">
          <TableProperties size={16} aria-hidden="true" />
          <span className="nav-text">Maps</span>
        </Link>
      </nav>
      <div className="sidebar-foot nav">
        <Link href="/settings" aria-current={current("/settings") ? "page" : undefined} title="Settings">
          <SettingsIcon size={16} aria-hidden="true" />
          <span className="nav-text">Settings</span>
        </Link>
        <button type="button" className="collapse-button" onClick={onToggle} aria-label={collapsed ? "Expand the sidebar" : "Collapse the sidebar"}>
          {collapsed ? <PanelLeftOpen size={16} aria-hidden="true" /> : <PanelLeftClose size={16} aria-hidden="true" />}
          <span className="nav-text">Collapse</span>
        </button>
      </div>
    </aside>
  );
}
