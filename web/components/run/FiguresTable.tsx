"use client";

import { Search } from "lucide-react";
import type { Figure } from "@/lib/api";
import { plural } from "@/lib/format";
import type { FigureGroup } from "@/lib/workflow";
import { Amount, AwaitingBadge, Badge } from "../common/ui";

// The run's figures under their schedule headings. Each one opens its evidence, down to a line in a file.
export default function FiguresTable({ groups, onTrace }: { groups: FigureGroup[]; onTrace: (figure: Figure) => void }) {
  return (
    <div className="table-wrap">
      <table className="table" aria-label="Figures">
        <thead>
          <tr>
            <th>Figure</th>
            <th className="num">Amount</th>
            <th className="hide-small">Rule</th>
            <th className="hide-small">Status</th>
            <th className="hide-small">
              <span className="sr-only">Evidence</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {groups.map((group) => (
            <FigureRows key={group.title} group={group} onTrace={onTrace} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

function FigureRows({ group, onTrace }: { group: FigureGroup; onTrace: (figure: Figure) => void }) {
  return (
    <>
      <tr className="group">
        <td colSpan={5}>{group.title}</td>
      </tr>
      {group.figures.map((figure) => (
        <tr
          key={figure.id}
          className="pick"
          tabIndex={0}
          onClick={() => onTrace(figure)}
          onKeyDown={(event) => {
            if (event.key === "Enter" || event.key === " ") {
              event.preventDefault();
              onTrace(figure);
            }
          }}
          aria-label={`${figure.label}: open its evidence`}
        >
          <td className="label">
            <div>{figure.label}</div>
            <div className="tiny faint mono">
              {figure.field}
              {typeof figure.entries === "number" && <span style={{ fontFamily: "var(--font)" }}> · {plural(figure.entries, "entry", "entries")}</span>}
            </div>
            <div className="show-small" style={{ marginTop: 4 }}>
              {figure.awaiting_ca_confirmation ? <AwaitingBadge /> : <Badge tone="good">CA confirmed</Badge>}
            </div>
          </td>
          <td className="num">
            <span className="figure-amount">
              <Amount value={figure.amount} />
            </span>
          </td>
          <td className="hide-small">
            <Badge code>{figure.rule}</Badge>
          </td>
          <td className="hide-small">{figure.awaiting_ca_confirmation ? <AwaitingBadge /> : <Badge tone="good">CA confirmed</Badge>}</td>
          <td className="actions hide-small">
            <button
              type="button"
              className="btn sm"
              onClick={(event) => {
                event.stopPropagation();
                onTrace(figure);
              }}
              tabIndex={-1}
            >
              <Search size={14} aria-hidden="true" /> Evidence
            </button>
          </td>
        </tr>
      ))}
    </>
  );
}
