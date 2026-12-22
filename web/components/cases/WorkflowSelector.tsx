"use client";

import { FNO, type Workflow } from "@/lib/api";
import { referenceTitle } from "@/lib/workflow";
import { Badge } from "../common/ui";

// The workflows the service runs, as GET /workflows lists them: nothing here is hard-coded.
export default function WorkflowSelector({
  workflows,
  value,
  onChange,
  locked,
}: {
  workflows: Workflow[];
  value: string;
  onChange: (id: string) => void;
  locked: boolean;
}) {
  function onKey(event: React.KeyboardEvent, index: number) {
    if (locked) return;
    const step = event.key === "ArrowRight" || event.key === "ArrowDown" ? 1 : event.key === "ArrowLeft" || event.key === "ArrowUp" ? -1 : 0;
    if (!step) return;
    event.preventDefault();
    const next = workflows[(index + step + workflows.length) % workflows.length];
    onChange(next.id);
    document.getElementById(`workflow-${next.id}`)?.focus();
  }

  return (
    <div className="choices" role="radiogroup" aria-label="Workflow">
      {workflows.map((workflow, index) => {
        const chosen = workflow.id === value;
        return (
          <button
            key={workflow.id}
            id={`workflow-${workflow.id}`}
            type="button"
            role="radio"
            aria-checked={chosen}
            tabIndex={chosen || (!value && index === 0) ? 0 : -1}
            className="choice"
            disabled={locked && !chosen}
            onClick={() => !locked && onChange(workflow.id)}
            onKeyDown={(event) => onKey(event, index)}
          >
            <span className="spread">
              <code className="tiny faint">{workflow.id}</code>
              {workflow.id === FNO && <Badge tone="accent">Main workflow</Badge>}
            </span>
            <h3>{workflow.title}</h3>
            <dl>
              <dt>Reads</dt>
              <dd>{workflow.reads}</dd>
              <dt>Reference files</dt>
              <dd>{workflow.references.length ? workflow.references.map(referenceTitle).join(", ") : "None"}</dd>
              <dt>CA inputs</dt>
              <dd>{workflow.ca_inputs?.length ? workflow.ca_inputs.map((spec) => spec.label).join("; ") : "None"}</dd>
            </dl>
          </button>
        );
      })}
    </div>
  );
}
