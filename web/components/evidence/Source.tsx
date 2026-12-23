"use client";

import { FileText } from "lucide-react";
import type { Source } from "@/lib/api";

// The columns that carry the value being traced, in the layouts the engine reads today. They are only
// highlighted; every cell of the line is shown as the file has it.
const KEY_CELLS = [
  "price",
  "quantity",
  "trade_type",
  "trade_date",
  "gross",
  "tax withheld",
  "isin",
  "type",
  "pay date",
  "currency",
  "closing balance",
  "credit(rs.)",
  "debit(rs.)",
  "credit",
  "debit",
  "amount",
  "date",
  "rate",
];

export function placeText(source: { page: number | null; row: number }): string {
  return source.page === null ? `row ${source.row}` : `page ${source.page}, line ${source.row}`;
}

// One line of a source file: where it is, and every cell as the file wrote it.
export function SourceLine({ title, source, extra }: { title: string; source: Source; extra?: React.ReactNode }) {
  const cells = Object.entries(source.cells ?? {});
  return (
    <div className="source">
      <div className="source-head">
        <span className="row" style={{ gap: 6 }}>
          <FileText size={14} aria-hidden="true" />
          <strong style={{ fontWeight: 500 }}>{title}</strong>
        </span>
        <span className="mono">
          {source.file || "a file no longer in the case"} · {placeText(source)}
        </span>
      </div>
      {cells.length ? (
        <dl>
          {cells.map(([name, value]) => {
            const hit = KEY_CELLS.includes(name.trim().toLowerCase());
            return (
              <div key={name} style={{ display: "contents" }}>
                <dt>{name}</dt>
                <dd className={hit ? "hit" : undefined}>{value === "" ? <span className="faint">(empty)</span> : value}</dd>
              </div>
            );
          })}
        </dl>
      ) : (
        <p className="small faint" style={{ padding: "8px 12px" }}>
          The service gave no cells for this line.
        </p>
      )}
      {extra && <div style={{ padding: "8px 12px", borderTop: "1px solid var(--border)" }}>{extra}</div>}
    </div>
  );
}

// A row of the reference rate file, which the service reports as its row, date and value.
export function RateLine({ rate }: { rate: { file: string; row: number; date: string; value: string } }) {
  return (
    <div className="source">
      <div className="source-head">
        <span className="row" style={{ gap: 6 }}>
          <FileText size={14} aria-hidden="true" />
          <strong style={{ fontWeight: 500 }}>SBI TT buying rate</strong>
        </span>
        <span className="mono">
          {rate.file || "the case's rate file"} · row {rate.row}
        </span>
      </div>
      <dl>
        <dt>date</dt>
        <dd className="hit">{rate.date}</dd>
        <dt>rate</dt>
        <dd className="hit">{rate.value}</dd>
      </dl>
    </div>
  );
}
