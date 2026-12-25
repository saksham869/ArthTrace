"use client";

import { DIVIDENDS, FNO, LEDGER, RECON, SETTLEMENTS, type Run } from "@/lib/api";
import { formatDate, plural } from "@/lib/format";

type Stat = { label: string; value: number | string | undefined; tone?: "bad" | "warn" };

function Stats({ items }: { items: Stat[] }) {
  return (
    <dl className="stats">
      {items
        .filter((item) => item.value !== undefined)
        .map((item) => (
          <div key={item.label} className="stat">
            <dt>{item.label}</dt>
            <dd style={item.tone && Number(item.value) > 0 ? { color: `var(--${item.tone})` } : undefined}>
              {typeof item.value === "number" ? item.value.toLocaleString("en-IN") : item.value}
            </dd>
          </div>
        ))}
    </dl>
  );
}

// What the run read and found, in the words of its workflow. Counts only: every figure is in the table.
export default function WorkflowPanel({ run }: { run: Run }) {
  const counts = run.counts;
  switch (run.workflow.id) {
    case FNO:
      return (
        <Stats
          items={[
            { label: "Source documents", value: counts.documents },
            { label: "Trades read", value: counts.trades },
            { label: "Trades counted", value: counts.trades_counted },
            { label: "Exceptions", value: counts.findings, tone: "warn" },
            { label: "Positions open at the year's end", value: counts.open_positions, tone: "warn" },
            { label: "Sales without a purchase", value: counts.sales_without_purchase, tone: "warn" },
          ]}
        />
      );
    case DIVIDENDS:
      return (
        <Stats
          items={[
            { label: "Source documents", value: counts.documents },
            { label: "Reference files", value: counts.reference_files },
            { label: "Dividends counted", value: counts.dividends },
            { label: "Set aside as duplicates", value: counts.set_aside, tone: "warn" },
            { label: "Exceptions", value: counts.findings, tone: "warn" },
            { label: "Used the last SBI rate before their date", value: counts.rates_from_an_earlier_date },
          ]}
        />
      );
    case LEDGER:
      return (
        <div className="stack">
          <Stats
            items={[
              { label: "Entries", value: counts.entries },
              { label: "Exceptions", value: counts.findings, tone: "warn" },
              { label: "Balances that break", value: counts.balance_breaks, tone: "bad" },
              { label: "Entries for the CA to classify", value: counts.other, tone: "warn" },
              { label: "Currency", value: run.statement?.currency },
            ]}
          />
          {run.statement && (
            <p className="small muted">
              The statement covers {formatDate(run.statement.period.from)} to {formatDate(run.statement.period.to)}; its entries run from{" "}
              {formatDate(run.statement.dates.first)} to {formatDate(run.statement.dates.last)}.
              {run.statement.other_codes.length > 0 && ` Codes the engine does not classify: ${run.statement.other_codes.join(", ")}.`}
            </p>
          )}
        </div>
      );
    case RECON:
      return (
        <Stats
          items={[
            { label: "Source documents", value: counts.documents },
            { label: "Ledger deposits and withdrawals", value: counts.ledger_movements },
            { label: "Bank lines", value: counts.bank_lines },
            { label: "Pairings", value: counts.pairings },
            { label: "Missing from the bank (E15)", value: counts.missing, tone: "bad" },
            { label: "Could pair more than one way (E16)", value: counts.ambiguous, tone: "warn" },
          ]}
        />
      );
    case SETTLEMENTS:
      return (
        <Stats
          items={[
            { label: "Source documents", value: counts.documents },
            { label: "Report lines", value: counts.report_lines },
            { label: "Settlements", value: counts.settlements },
            { label: "Bank lines", value: counts.bank_lines },
            { label: "Paired with their bank line", value: counts.pairings },
            { label: "Credited short or over (E22)", value: counts.short, tone: "bad" },
            { label: "Missing from the bank (E15)", value: counts.missing, tone: "bad" },
            { label: "Could pair more than one way (E16)", value: counts.ambiguous, tone: "warn" },
            { label: "Lines that disagree (E21)", value: counts.disagree, tone: "bad" },
            { label: "Lines that do not add up (E20)", value: counts.lines_off, tone: "bad" },
            { label: "Not settled yet", value: counts.not_settled },
          ]}
        />
      );
    default:
      return <p className="small muted">{plural(Object.keys(counts).length, "count")} reported: {Object.entries(counts).map(([key, value]) => `${key} ${value}`).join(", ")}.</p>;
  }
}
