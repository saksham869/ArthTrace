"use client";

import { ChevronRight } from "lucide-react";
import type { CaInputSpec, CaseRecord, CountryCredit, Figure, Run } from "@/lib/api";
import { formatDate, formatInr, isPositive } from "@/lib/format";
import CaInputsForm from "../cases/CaInputsForm";
import { Amount, Badge, Notice } from "../common/ui";

// The foreign tax credit, country by country, with the CA inputs it waits for. A figure that waits shows
// "Waiting for CA input", never ₹0.
export default function CreditPanel({
  run,
  kase,
  specs,
  onTrace,
  onRunAgain,
}: {
  run: Run;
  kase: CaseRecord | null;
  specs: CaInputSpec[];
  onTrace: (figure: Figure) => void;
  onRunAgain: (kase: CaseRecord) => Promise<void>;
}) {
  const tax = run.foreign_tax;
  if (!tax) return <p className="small muted">This run has no foreign tax credit: it was made before the credit was worked out.</p>;
  const byField = Object.fromEntries(run.figures.map((figure) => [figure.field, figure]));
  const recorded = Object.entries(run.ca_inputs ?? {});

  if (tax.dividends === 0) return <Notice tone="info">No tax was withheld abroad on these dividends, so there is no credit to claim.</Notice>;

  const row = (name: string, here: CountryCredit, figure: Figure | undefined, total = false) => (
    <tr
      key={name}
      className={figure ? "pick" : undefined}
      tabIndex={figure ? 0 : undefined}
      onClick={() => figure && onTrace(figure)}
      onKeyDown={(event) => {
        if (figure && (event.key === "Enter" || event.key === " ")) {
          event.preventDefault();
          onTrace(figure);
        }
      }}
      aria-label={figure ? `${figure.label}: open its evidence` : undefined}
    >
      <td>{total ? <strong>Total</strong> : name}</td>
      <td className="num">{here.dividends}</td>
      <td className="num">
        <Amount value={here.income_inr} />
      </td>
      <td className="num">
        <Amount value={here.foreign_tax_inr} />
      </td>
      <td className="num">{total ? "" : here.treaty_rate ? `${here.treaty_rate}%` : <span className="waiting">Waiting</span>}</td>
      <td className="num">
        <Amount value={here.creditable_inr} />
      </td>
      <td className="num">
        <Amount value={here.indian_tax_inr} />
      </td>
      <td className="num">{total ? <strong><Amount value={here.credit_inr} /></strong> : <Amount value={here.credit_inr} />}</td>
      <td className="num" aria-hidden="true">
        {figure && <ChevronRight size={14} className="faint" />}
      </td>
    </tr>
  );

  return (
    <div className="stack">
      <p className="small muted">
        Each dividend&apos;s tax at SBI&apos;s rate for the last day of the month before it was withheld, capped at the treaty rate; for each
        country, the lower of that and the Indian tax on the same income. {tax.statement.form} under {tax.statement.law}, due by{" "}
        {formatDate(tax.statement.due)} when the return is filed on time.
        {tax.statement.accountant_threshold !== null &&
          ` An accountant verifies it where the year's foreign tax is ${formatInr(tax.statement.accountant_threshold)} or more: these dividends alone ${tax.statement.accountant_needed_for_these ? "reach" : "do not reach"} it.`}
      </p>
      {tax.waiting_for.length > 0 && (
        <Notice tone="warn">
          The credit is waiting for CA input: {tax.waiting_for.join(", ")}. Give {tax.waiting_for.length === 1 ? "it" : "them"} below and run again.
        </Notice>
      )}
      {isPositive(tax.above_treaty_inr) && <Notice tone="info">{formatInr(tax.above_treaty_inr)} was withheld above the treaty rate and gets no credit (E14).</Notice>}
      <div className="table-wrap">
        <table className="table" aria-label="Foreign tax credit by country">
          <thead>
            <tr>
              <th>Country</th>
              <th className="num">Dividends</th>
              <th className="num">Income</th>
              <th className="num">Foreign tax</th>
              <th className="num">Treaty rate</th>
              <th className="num">Creditable</th>
              <th className="num">Indian tax</th>
              <th className="num">Credit</th>
              <th aria-hidden="true" />
            </tr>
          </thead>
          <tbody>
            {Object.entries(tax.by_country).map(([country, here]) => row(country, here, byField[`foreign_tax.country.${country}`]))}
            {row("total", tax, byField["foreign_tax.credit_inr"], true)}
          </tbody>
        </table>
      </div>
      <div className="row small">
        <span className="faint">This run used:</span>
        {recorded.length ? (
          recorded.map(([name, value]) => (
            <Badge key={name} code>
              {name} = {value}
            </Badge>
          ))
        ) : (
          <span className="faint">no CA inputs</span>
        )}
      </div>
      {kase ? (
        <section className="section" aria-labelledby="ca-inputs-title">
          <div className="section-head">
            <h3 id="ca-inputs-title" style={{ fontSize: 14 }}>
              CA inputs
            </h3>
          </div>
          <div className="section-body">
            <CaInputsForm
              kase={kase}
              specs={specs}
              knownKeys={Object.keys(tax.by_country)}
              waitingFor={tax.waiting_for}
              submitLabel="Save and run again"
              onSaved={onRunAgain}
            />
          </div>
        </section>
      ) : (
        <p className="small faint">The case could not be loaded, so its inputs cannot be changed from here.</p>
      )}
    </div>
  );
}
