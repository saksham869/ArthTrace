"use client";

import { ChevronRight } from "lucide-react";
import type { Exception } from "@/lib/api";
import { exceptionSubtitle, exceptionTitle, statusLabel, statusTone } from "./words";
import { Badge } from "../common/ui";

// The run's exceptions, one row each. J and K move the selection, Enter opens it (RunWorkspace listens).
export default function ExceptionTable({
  exceptions,
  selected,
  onSelect,
  onOpen,
}: {
  exceptions: Exception[];
  selected: number;
  onSelect: (index: number) => void;
  onOpen: (index: number) => void;
}) {
  return (
    <div className="table-wrap">
      <table className="table" aria-label="Exceptions">
        <thead>
          <tr>
            <th>Code</th>
            <th>What the engine found</th>
            <th className="hide-small">Severity</th>
            <th>Status</th>
            <th className="hide-small">Reviewer</th>
            <th aria-hidden="true" />
          </tr>
        </thead>
        <tbody>
          {exceptions.map((item, index) => (
            <tr
              key={item.id}
              id={`exception-${index}`}
              className="pick"
              tabIndex={0}
              aria-selected={index === selected}
              onClick={() => {
                onSelect(index);
                onOpen(index);
              }}
              onFocus={() => onSelect(index)}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  onOpen(index);
                }
              }}
            >
              <td>
                <Badge code tone={item.severity === "high" ? "bad" : item.severity === "medium" ? "warn" : "neutral"}>
                  {item.code}
                </Badge>
              </td>
              <td className="label">
                <div>{exceptionTitle(item)}</div>
                {exceptionSubtitle(item) && <div className="tiny faint">{exceptionSubtitle(item)}</div>}
              </td>
              <td className="small hide-small">{item.severity}</td>
              <td>
                <Badge tone={statusTone(item.status)}>{statusLabel(item.status)}</Badge>
              </td>
              <td className="mono small hide-small">{item.decision?.reviewer_ref || <span className="faint">—</span>}</td>
              <td className="num" aria-hidden="true">
                <ChevronRight size={14} className="faint" />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
