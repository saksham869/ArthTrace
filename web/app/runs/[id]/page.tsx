"use client";

import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import {
  API,
  ApiError,
  DIVIDENDS,
  LEDGER,
  RECON,
  type CaInputSpec,
  type CaseRecord,
  type ConversionEvidence,
  type CreditEvidence,
  type DividendsEvidence,
  type Exception,
  type Figure,
  type FigureEvidence,
  type LedgerEntryEvidence,
  type LedgerEvidence,
  type MatchEvidence,
  type ReconEvidence,
  type ReconItem,
  type ReconLineEvidence,
  type Run,
  type TaxEvidence,
  type Workflow,
  call,
  inr,
  money,
  place,
  post,
  shortId,
} from "@/lib/api";

const BP = ["realised_pnl", "turnover_trade_basis", "turnover_contract_basis"];
const BP_LABELS: Record<string, string> = {
  realised_pnl: "Gross profit or loss",
  turnover_trade_basis: "Turnover, trade basis",
  turnover_contract_basis: "Turnover, contract basis",
};
const CG = ["equity_delivery.short_term_gain", "equity_delivery.long_term_gain", "equity_delivery.sale_value", "equity_delivery.cost"];

// Columns in the order their files print them (testpack/README.md); anything else follows, sorted.
const TRADEBOOK_ORDER = ["symbol", "isin", "trade_date", "exchange", "segment", "series", "trade_type", "auction", "quantity",
  "price", "trade_id", "order_id", "order_execution_time", "expiry_date"];
const DIVIDEND_ORDER = ["pay_date", "payer", "isin", "country", "currency", "gross", "tax_withheld",
  "Pay date", "Security", "ISIN", "Country", "Currency", "Gross", "Tax withheld"];
const BANK_ORDER = ["date", "value_date", "narration", "reference", "currency", "debit", "credit", "balance"];
const LEDGER_ORDER = ["Transaction Date", "Settlement Date", "Exchange", "Segment Type", "Settlement Number", "Bill Cheque No.",
  "Transaction Type", "Particulars/narration", "Voucher No.", "Credit(Rs.)", "Debit(Rs.)", "Closing Balance"];

// A date as people read it: "2025-04-01" reads "01 Apr 2025".
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
function day(iso: string): string {
  const [year, month, date] = iso.split("-");
  return `${date} ${MONTHS[Number(month) - 1]} ${year}`;
}

function inFileOrder(cells: Record<string, string>, order: string[]): string[] {
  const known = order.filter((column) => column in cells);
  return [...known, ...Object.keys(cells).filter((column) => !order.includes(column)).sort()];
}

// An exact rupee value with every digit it has: "10061.175000" reads "₹10,061.175".
const exactRupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 2, maximumFractionDigits: 6 });
function exact(amount: string): string {
  return exactRupees.format(Number(amount));
}

// The line a click 2 is about, in words: "withdrawal of ₹5,000.00 on 02 May 2025".
function reconSubject(pairing: ReconLineEvidence): string {
  const item = [...pairing.ledger, ...pairing.bank].find((one) => pairing.value.id.endsWith(one.id));
  if (!item) return pairing.value.label;
  return item.entry
    ? `${item.kind} of ${inr(reconAmount(item))} on ${day(item.traded ?? "")}`
    : `${item.narration}, ${inr(reconAmount(item))} on ${day(item.posted ?? "")}`;
}

// What moved on a ledger entry or a bank line, as a positive amount.
function reconAmount(item: ReconItem): string {
  if (item.amount !== undefined) return item.amount;
  return Number(item.credit ?? 0) > 0 ? (item.credit as string) : (item.debit ?? "0");
}

// A credit figure, or what it waits for: "₹3,315.09", or "waits" where a CA input is missing.
function credited(amount: string | null | undefined): React.ReactNode {
  return amount === null || amount === undefined ? <span className="meta">waits</span> : inr(amount);
}

// One source row as its file has it; a CSV counts rows, a PDF counts lines on the page.
// What Accept and Reject do to an exception that sets records aside, in the CA's words.
function effect(item: Exception): string | null {
  if (!("excluded" in item.detail)) return "Its check sets nothing aside, so a decision records the review and changes no figure.";
  const now = item.detail.excluded ?? [];
  const instead = item.detail.excluded_if_rejected ?? [];
  if (now.length > 0 && instead.length === 0) return "Accept keeps one copy counted. Reject counts every copy.";
  if (now.length === 0 && instead.length > 0) return "Accept counts every copy. Reject counts it once.";
  return null;
}

function SourceRow({ source, order }: { source: { page: number | null; row: number; cells: Record<string, string> }; order: string[] }) {
  const columns = inFileOrder(source.cells, order);
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th>{source.page === null ? "row" : "line"}</th>
            {columns.map((column) => (
              <th key={column}>{column}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>{source.row}</td>
            {columns.map((column) => (
              <td key={column}>
                {/* a value a PDF wrapped onto the next line keeps its line break */}
                <code style={{ whiteSpace: "pre-line" }}>{source.cells[column]}</code>
              </td>
            ))}
          </tr>
        </tbody>
      </table>
    </div>
  );
}

// One run: figures, two clicks to the source rows, exceptions with decisions, and the evidence pack.
export default function RunPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [run, setRun] = useState<Run | null>(null);
  const [kase, setKase] = useState<CaseRecord | null>(null);
  const [exceptions, setExceptions] = useState<Exception[]>([]);
  const [figure, setFigure] = useState<FigureEvidence | null>(null);
  const [match, setMatch] = useState<MatchEvidence | null>(null);
  const [income, setIncome] = useState<DividendsEvidence | null>(null);
  const [conversion, setConversion] = useState<ConversionEvidence | null>(null);
  const [ledger, setLedger] = useState<LedgerEvidence | null>(null);
  const [entry, setEntry] = useState<LedgerEntryEvidence | null>(null);
  const [recon, setRecon] = useState<ReconEvidence | null>(null);
  const [pairing, setPairing] = useState<ReconLineEvidence | null>(null);
  const [credit, setCredit] = useState<CreditEvidence | null>(null);
  const [tax, setTax] = useState<TaxEvidence | null>(null);
  const [specs, setSpecs] = useState<CaInputSpec[]>([]);
  const [inputs, setInputs] = useState<Record<string, string>>({});
  const [inputNote, setInputNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [reviewer, setReviewer] = useState("CA-1");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const loaded = await call<Run>(`/runs/${id}`);
      setRun(loaded);
      const record = await call<CaseRecord>(`/cases/${loaded.case_id}`);
      setKase(record);
      setInputs(record.ca_inputs ?? loaded.ca_inputs ?? {});
      setExceptions((await call<{ exceptions: Exception[] }>(`/runs/${id}/exceptions`)).exceptions);
      const listed = await call<Workflow[]>("/workflows");
      setSpecs(listed.find((item) => item.id === loaded.workflow?.id)?.ca_inputs ?? []);
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : `Could not reach the service at ${API}.`);
    }
  }, [id]);

  useEffect(() => {
    load();
  }, [load]);

  async function evidence<T>(valueId: string): Promise<T | null> {
    try {
      return await call<T>(`/values/${encodeURIComponent(valueId)}/evidence`);
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : `Could not reach the service at ${API}.`);
      return null;
    }
  }

  async function openFigure(chosen: Figure) {
    setMatch(null);
    setFigure(await evidence<FigureEvidence>(chosen.id));
  }

  async function openIncome(chosen: Figure) {
    setConversion(null);
    setIncome(await evidence<DividendsEvidence>(chosen.id));
  }

  async function openLedger(chosen: Figure) {
    setEntry(null);
    setLedger(await evidence<LedgerEvidence>(chosen.id));
  }

  async function openRecon(chosen: Figure) {
    setPairing(null);
    setRecon(await evidence<ReconEvidence>(chosen.id));
  }

  async function openCredit(chosen: Figure) {
    setTax(null);
    setCredit(await evidence<CreditEvidence>(chosen.id));
  }

  // The CA's inputs go into the case, and the run after them records them in its manifest.
  async function saveInputs(event: React.FormEvent) {
    event.preventDefault();
    if (!run) return;
    setSaving(true);
    setInputNote("");
    try {
      const given = Object.fromEntries(
        Object.entries(inputs)
          .map(([name, value]) => [name, value.trim()])
          .filter(([, value]) => value !== ""),
      );
      await call(`/cases/${run.case_id}/ca_inputs`, {
        method: "PUT",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ ca_inputs: given }),
      });
      const next = await post<Run>(`/cases/${run.case_id}/runs`);
      if (next.id === run.id) {
        setInputNote("Nothing changed: the same inputs give the same run.");
        setSaving(false);
        return;
      }
      router.push(`/runs/${next.id}`);
    } catch (problem) {
      setInputNote(problem instanceof ApiError ? problem.message : "The inputs were not saved.");
      setSaving(false);
    }
  }

  async function decide(exception: Exception, decision: "accepted" | "rejected" | "noted") {
    try {
      const result = await post<{ run: Run }>(`/exceptions/${exception.id}/decisions`, { decision, reviewer_ref: reviewer });
      router.push(`/runs/${result.run.id}`);
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : "The decision was not recorded.");
    }
  }

  async function exportPack() {
    const response = await fetch(`${API}/runs/${id}/export`, { method: "POST" });
    if (!response.ok) return setError("The evidence pack could not be built.");
    const link = document.createElement("a");
    link.href = URL.createObjectURL(await response.blob());
    link.download = `arthtrace-evidence-${id}.zip`;
    link.click();
  }

  if (error) return <div className="error">{error}</div>;
  if (!run) return <p className="note">Loading run {id}…</p>;

  const dividends = run.workflow?.id === DIVIDENDS;
  const isLedger = run.workflow?.id === LEDGER;
  const isRecon = run.workflow?.id === RECON;
  const byField = Object.fromEntries(run.figures.map((item) => [item.field, item]));
  const awaitingAny = run.figures.some((item) => item.awaiting_ca_confirmation);
  const fileNames = Object.fromEntries((kase?.documents ?? []).map((document) => [document.sha256, document.name]));
  const countries = run.figures.filter((item) => item.field.startsWith("dividends.country."));
  const counts = run.counts;

  return (
    <>
      <h1>
        {kase ? `${kase.case_ref}, tax year ${kase.tax_year}` : "Run"}{" "}
        <span className={`badge ${run.origin}`}>{run.origin === "real" ? "Real client files" : "Synthetic test data"}</span>
        {awaitingAny && <span className="badge awaiting">Awaiting CA confirmation</span>}
      </h1>
      <p className="meta">
        Run <code>{run.id}</code> · workflow {run.workflow?.id ?? "itr3_fno"} · engine {run.engine} · manifest{" "}
        <code>{run.manifest_sha256}</code>
        <br />
        {dividends ? (
          <>
            {counts.dividends} dividends counted
            {counts.set_aside > 0 && `, ${counts.set_aside} set aside as duplicates`} · {counts.findings} exceptions ·{" "}
            {counts.rates_from_an_earlier_date} used the last SBI rate before their date ·{" "}
          </>
        ) : isRecon ? (
          <>
            {counts.ledger_movements} deposits and withdrawals, {counts.pairings} paired with {counts.bank_lines} bank lines ·{" "}
            {counts.findings} {counts.findings === 1 ? "exception" : "exceptions"} ·{" "}
          </>
        ) : isLedger ? (
          <>
            {counts.entries} entries · {counts.findings} {counts.findings === 1 ? "exception" : "exceptions"}
            {counts.balance_breaks > 0 && `, ${counts.balance_breaks} where the balance breaks`} ·{" "}
          </>
        ) : (
          <>
            {counts.trades} trades read, {counts.trades_counted} counted · {counts.findings} exceptions ·{" "}
            {counts.open_positions} open at the end ·{" "}
          </>
        )}
        formula check <span className={`badge ${run.formula_check.status}`}>{run.formula_check.status}</span>
        {run.formula_check.status === "passed" && `${run.formula_check.checked} figures equal the engine's to the paisa`}
      </p>

      {dividends ? (
        <>
          <h2>Schedule FSI: dividends from abroad, gross, in rupees</h2>
          <p className="note">
            Click a figure to see its dividends and the SBI rate behind each. Click a dividend to see its line in the statement
            and its row in the rate file.
          </p>
          <table>
            <thead>
              <tr>
                <th>Source country</th>
                <th className="num">Gross income (INR)</th>
              </tr>
            </thead>
            <tbody>
              {countries.map((item) => (
                <tr key={item.id} className={`pick ${income?.value.id === item.id ? "on" : ""}`} onClick={() => openIncome(item)}>
                  <td>{item.field.replace("dividends.country.", "")}</td>
                  <td className="num">{inr(item.amount)}</td>
                </tr>
              ))}
              {byField["dividends.gross_inr"] && (
                <tr
                  className={`pick ${income?.value.id === byField["dividends.gross_inr"].id ? "on" : ""}`}
                  onClick={() => openIncome(byField["dividends.gross_inr"])}
                >
                  <td>
                    <strong>Total</strong>
                  </td>
                  <td className="num">
                    <strong>{inr(byField["dividends.gross_inr"].amount)}</strong>
                  </td>
                </tr>
              )}
            </tbody>
          </table>

          <div id="evidence" />
          {income && (
            <div className="panel step">
              <h3>
                Click 1: {income.value.label}, {inr(income.value.amount)}{" "}
                {income.rules.map((rule) => (
                  <span key={rule.id} className="badge rule">
                    {rule.id} {rule.version}
                  </span>
                ))}
                {income.awaiting_ca_confirmation && <span className="badge awaiting">Awaiting CA confirmation</span>}
              </h3>
              <p className="note">
                {income.conversions.length} dividends, each converted at SBI&apos;s TT buying rate for its specified date.
              </p>
              <table>
                <thead>
                  <tr>
                    <th>Paid</th>
                    <th>Payer</th>
                    <th>ISIN</th>
                    <th className="num">Gross</th>
                    <th>Specified date</th>
                    <th>SBI rate</th>
                    <th className="num">Rupees</th>
                  </tr>
                </thead>
                <tbody>
                  {income.conversions.map((item, index) => (
                    <tr
                      key={item.id}
                      className={`pick ${conversion?.conversion.id === item.id ? "on" : ""}`}
                      onClick={async () => setConversion(await evidence<ConversionEvidence>(income.next[index]))}
                    >
                      <td>{item.dividend.pay_date}</td>
                      <td>{item.dividend.payer}</td>
                      <td>
                        <code>{item.dividend.isin}</code>
                      </td>
                      <td className="num">{money(item.original)}</td>
                      <td>{item.specified_date}</td>
                      <td>
                        {item.rate.value} on {item.rate_date}
                        {item.rate_date !== item.specified_date && <div className="meta">none published that day; the last rate before it</div>}
                      </td>
                      <td className="num">{inr(item.rupees)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {conversion && (
            <div className="panel step">
              <h3>
                Click 2: {conversion.value.label}, {inr(conversion.value.amount)}
              </h3>
              <p>
                {money(conversion.conversion.original)} × {conversion.rate.value} (SBI TT buying rate,{" "}
                {conversion.conversion.original.currency}, {conversion.rate.date}) = {exact(conversion.conversion.converted.amount)},
                rounded to the paisa: {inr(conversion.value.amount)}.
              </p>
              <p>
                Source: <code>{conversion.dividend.source.file}</code>, {place(conversion.dividend.source)}
              </p>
              <SourceRow source={conversion.dividend.source} order={DIVIDEND_ORDER} />
              <p>
                Rate: <code>{conversion.rate.file}</code>, row {conversion.rate.row}: {conversion.rate.date},{" "}
                {conversion.rate.value}
              </p>
              {conversion.conversion.note && <p className="meta">{conversion.conversion.note}</p>}
            </div>
          )}

          {run.foreign_tax && (
            <>
              <h2>Foreign tax credit: {run.foreign_tax.statement.form}</h2>
              <p className="note">
                For tax withheld abroad: each dividend&apos;s tax at SBI&apos;s rate for the last day of the month before it was
                withheld, capped at the treaty rate; for each country, the lower of that and the Indian tax on the same income.
                Under {run.foreign_tax.statement.law}, {run.foreign_tax.statement.form} is due by {day(run.foreign_tax.statement.due)} if
                the return is filed on time.
                {run.foreign_tax.statement.accountant_threshold !== null &&
                  ` An accountant verifies it where the year's foreign tax is ${inr(run.foreign_tax.statement.accountant_threshold)} or more` +
                    `: these dividends alone ${run.foreign_tax.statement.accountant_needed_for_these ? "reach" : "do not reach"} it.`}
              </p>
              {run.foreign_tax.dividends === 0 ? (
                <p className="note">No tax was withheld abroad on these dividends, so there is no credit to claim.</p>
              ) : (
                <>
                  <form className="panel" onSubmit={saveInputs}>
                    <h3>CA inputs</h3>
                    <p className="note">
                      The engine computes; you decide these. They go into the manifest, so a change makes a new run.
                    </p>
                    <div style={{ display: "grid", gridTemplateColumns: "260px 120px 1fr", gap: "8px 12px", alignItems: "center" }}>
                      {specs
                        .filter((spec) => !spec.name.includes("<"))
                        .map((spec) => (
                          <span key={spec.name} style={{ display: "contents" }}>
                            <label htmlFor={`input-${spec.name}`}>{spec.label} ({spec.unit})</label>
                            <input
                              id={`input-${spec.name}`}
                              type="text"
                              inputMode="decimal"
                              value={inputs[spec.name] ?? ""}
                              placeholder="e.g. 31.2"
                              onChange={(e) => setInputs({ ...inputs, [spec.name]: e.target.value })}
                            />
                            <span className="meta">{spec.help}</span>
                          </span>
                        ))}
                      {Object.keys(run.foreign_tax.by_country).map((country) => {
                        const name = `treaty_rate.${country}`;
                        const spec = specs.find((item) => item.name.startsWith("treaty_rate."));
                        return (
                          <span key={name} style={{ display: "contents" }}>
                            <label htmlFor={`input-${name}`}>Treaty rate for dividends from {country} (%)</label>
                            <input
                              id={`input-${name}`}
                              type="text"
                              inputMode="decimal"
                              value={inputs[name] ?? ""}
                              placeholder="e.g. 25"
                              onChange={(e) => setInputs({ ...inputs, [name]: e.target.value })}
                            />
                            <span className="meta">{spec?.help}</span>
                          </span>
                        );
                      })}
                    </div>
                    <p className="row" style={{ marginTop: 10 }}>
                      <button type="submit" disabled={saving}>
                        {saving ? "Running…" : "Save and run again"}
                      </button>
                      {run.foreign_tax.waiting_for.length > 0 && (
                        <span className="meta">The credit waits for: {run.foreign_tax.waiting_for.join(", ")}</span>
                      )}
                    </p>
                    {inputNote && <div className="error">{inputNote}</div>}
                  </form>
                  <table>
                    <thead>
                      <tr>
                        <th>Source country</th>
                        <th className="num">Income (INR)</th>
                        <th className="num">Foreign tax paid</th>
                        <th className="num">Treaty rate</th>
                        <th className="num">Creditable</th>
                        <th className="num">Indian tax</th>
                        <th className="num">Credit</th>
                      </tr>
                    </thead>
                    <tbody>
                      {Object.entries(run.foreign_tax.by_country).map(([country, here]) => {
                        const chosen = byField[`foreign_tax.country.${country}`];
                        return (
                          <tr
                            key={country}
                            className={`pick ${credit?.value.id === chosen?.id ? "on" : ""}`}
                            onClick={() => chosen && openCredit(chosen)}
                          >
                            <td>{country}</td>
                            <td className="num">{inr(here.income_inr)}</td>
                            <td className="num">{inr(here.foreign_tax_inr)}</td>
                            <td className="num">{here.treaty_rate ? `${here.treaty_rate}%` : <span className="meta">waits</span>}</td>
                            <td className="num">{credited(here.creditable_inr)}</td>
                            <td className="num">{credited(here.indian_tax_inr)}</td>
                            <td className="num">{credited(here.credit_inr)}</td>
                          </tr>
                        );
                      })}
                      {byField["foreign_tax.credit_inr"] && (
                        <tr
                          className={`pick ${credit?.value.id === byField["foreign_tax.credit_inr"].id ? "on" : ""}`}
                          onClick={() => openCredit(byField["foreign_tax.credit_inr"])}
                        >
                          <td>
                            <strong>Total</strong>
                          </td>
                          <td className="num">{inr(run.foreign_tax.income_inr)}</td>
                          <td className="num">{inr(run.foreign_tax.foreign_tax_inr)}</td>
                          <td />
                          <td className="num">{credited(run.foreign_tax.creditable_inr)}</td>
                          <td className="num">{credited(run.foreign_tax.indian_tax_inr)}</td>
                          <td className="num">
                            <strong>{credited(run.foreign_tax.credit_inr)}</strong>
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </>
              )}

              {credit && (
                <div className="panel step">
                  <h3>
                    Click 1: {credit.value.label}, {credited(credit.value.amount)}{" "}
                    {credit.rules.map((rule) => (
                      <span key={rule.id} className="badge rule">
                        {rule.id} {rule.version}
                      </span>
                    ))}
                    {credit.awaiting_ca_confirmation && <span className="badge awaiting">Awaiting CA confirmation</span>}
                  </h3>
                  {credit.waiting_for.length > 0 ? (
                    <p>The credit waits for the CA&apos;s inputs: {credit.waiting_for.join(", ")}. Everything else below is worked out.</p>
                  ) : (
                    <p>
                      The lower of the creditable foreign tax, {inr(credit.figures.creditable_inr ?? "0")}, and the Indian tax on the same
                      income, {inr(credit.figures.indian_tax_inr ?? "0")} ({credit.indian_tax_rate}% of {inr(credit.figures.income_inr)}):{" "}
                      {inr(credit.value.amount ?? "0")}.
                      {Number(credit.figures.above_treaty_inr ?? 0) > 0 &&
                        ` ${inr(credit.figures.above_treaty_inr ?? "0")} was withheld above the treaty rate and gets no credit.`}
                    </p>
                  )}
                  <p className="note">Click a dividend to see its line in the statement and the SBI rate for its tax.</p>
                  <div className="scroll">
                    <table>
                      <thead>
                        <tr>
                          <th>Paid</th>
                          <th>Payer</th>
                          <th className="num">Gross</th>
                          <th className="num">Tax withheld</th>
                          <th className="num">Treaty allows</th>
                          <th>Specified date</th>
                          <th>SBI rate</th>
                          <th className="num">Tax (INR)</th>
                          <th className="num">Creditable (INR)</th>
                        </tr>
                      </thead>
                      <tbody>
                        {credit.lines.map((line, index) => (
                          <tr
                            key={line.conversion.id}
                            className={`pick ${tax?.conversion.id === line.conversion.id ? "on" : ""}`}
                            onClick={async () => setTax(await evidence<TaxEvidence>(credit.next[index]))}
                          >
                            <td>{line.pay_date}</td>
                            <td>{line.dividend.payer}</td>
                            <td className="num">
                              {line.currency} {line.gross}
                            </td>
                            <td className="num">
                              {line.currency} {line.withheld}
                            </td>
                            <td className="num">{line.allowed === null ? <span className="meta">waits</span> : `${line.currency} ${line.allowed}`}</td>
                            <td>{line.conversion.specified_date}</td>
                            <td>
                              {line.conversion.rate.value} on {line.conversion.rate_date}
                            </td>
                            <td className="num">{inr(line.rupees)}</td>
                            <td className="num">{credited(line.creditable_rupees)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {tax && (
                <div className="panel step">
                  <h3>
                    Click 2: {tax.value.label}, {inr(tax.value.amount)}
                  </h3>
                  <p>
                    {money(tax.conversion.original)} × {tax.rate.value} (SBI TT buying rate, {tax.conversion.original.currency},{" "}
                    {tax.rate.date}) = {exact(tax.conversion.converted.amount)}, rounded to the paisa: {inr(tax.value.amount)}. The tax
                    was withheld when the dividend was paid, so the rate is for {tax.conversion.specified_date}, the last day of the month
                    before.
                  </p>
                  <p>
                    {tax.treaty.allowed === null
                      ? "The treaty limit waits for the country's treaty rate (a CA input)."
                      : `Treaty: ${tax.treaty.treaty_rate}% of the gross allows ${tax.conversion.original.currency} ${tax.treaty.allowed}, so ` +
                        `${tax.conversion.original.currency} ${tax.treaty.creditable} is creditable: ${inr(tax.treaty.creditable_rupees ?? "0")}.`}
                  </p>
                  <p>
                    Source: <code>{tax.dividend.source.file}</code>, {place(tax.dividend.source)}
                  </p>
                  <SourceRow source={tax.dividend.source} order={DIVIDEND_ORDER} />
                  <p>
                    Rate: <code>{tax.rate.file}</code>, row {tax.rate.row}: {tax.rate.date}, {tax.rate.value}
                  </p>
                  {tax.conversion.note && <p className="meta">{tax.conversion.note}</p>}
                </div>
              )}
            </>
          )}
        </>
      ) : isRecon ? (
        <>
          <h2>Funds ledger against the bank statement</h2>
          <p className="note">
            Each deposit pairs with a bank debit and each withdrawal with a bank credit, of the same amount, within three days.
            Click a figure to see its lines. Click a line to see it beside the line it paired with, each in its own statement.
          </p>
          <table>
            <thead>
              <tr>
                <th>Line</th>
                <th className="num">Lines</th>
                <th className="num">Amount (INR)</th>
              </tr>
            </thead>
            <tbody>
              {run.figures.map((item) => {
                const total = item.field.split(".").length === 2 && !item.field.startsWith("recon.bank");
                return (
                  <tr key={item.id} className={`pick ${recon?.value.id === item.id ? "on" : ""}`} onClick={() => openRecon(item)}>
                    <td style={{ paddingLeft: total || item.field.startsWith("recon.bank") ? undefined : 28 }}>
                      {total ? <strong>{item.label}</strong> : item.label}
                    </td>
                    <td className="num">{item.entries ?? ""}</td>
                    <td className="num">{total ? <strong>{inr(item.amount)}</strong> : inr(item.amount)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>

          <div id="evidence" />
          {recon && (
            <div className="panel step">
              <h3>
                Click 1: {recon.value.label}, {inr(recon.value.amount)}{" "}
                <span className="badge rule">
                  {recon.rule.id} {recon.rule.version}
                </span>
                {recon.awaiting_ca_confirmation && <span className="badge awaiting">Awaiting CA confirmation</span>}
              </h3>
              <p className="note">
                {recon.lines.length === 0
                  ? "No lines."
                  : `${recon.lines.length} ${recon.lines.length === 1 ? "line" : "lines"}, oldest first.`}
              </p>
              {recon.lines.length > 0 && (
                <table>
                  <thead>
                    <tr>
                      <th>Date</th>
                      <th>{recon.lines[0].entry ? "Kind" : "Narration"}</th>
                      <th className="num">Amount</th>
                      <th>Status</th>
                      <th>Where</th>
                    </tr>
                  </thead>
                  <tbody>
                    {recon.lines.map((item, index) => (
                      <tr
                        key={item.id}
                        className={`pick ${pairing && [...pairing.ledger, ...pairing.bank].some((one) => one.id === item.id) ? "on" : ""}`}
                        onClick={async () => setPairing(await evidence<ReconLineEvidence>(recon.next[index]))}
                      >
                        <td style={{ whiteSpace: "nowrap" }}>{day(item.traded ?? item.posted ?? "")}</td>
                        <td>{item.entry ? item.kind : item.narration}</td>
                        <td className="num">{inr(reconAmount(item))}</td>
                        <td>{item.status}</td>
                        <td className="meta">{place(item.place)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          )}

          {pairing && (
            <div className="panel step">
              <h3>Click 2: {reconSubject(pairing)}</h3>
              <p>
                <strong>{pairing.status}</strong>: {pairing.said}.
              </p>
              <h3>Funds ledger</h3>
              {pairing.ledger.length === 0 && <p className="meta">No ledger deposit or withdrawal.</p>}
              {pairing.ledger.map((item) => (
                <div key={item.id}>
                  <p>
                    {item.kind} of {inr(reconAmount(item))} on {day(item.traded ?? "")}. Source: <code>{item.place.file}</code>,{" "}
                    {place(item.place)}
                  </p>
                  <SourceRow source={item.place} order={LEDGER_ORDER} />
                </div>
              ))}
              <h3>Bank statement</h3>
              {pairing.bank.length === 0 && <p className="meta">No bank line of the same amount within three days.</p>}
              {pairing.bank.map((item) => (
                <div key={item.id}>
                  <p>
                    {item.narration}, {inr(reconAmount(item))} on {day(item.posted ?? "")}. Source: <code>{item.place.file}</code>,{" "}
                    {place(item.place)}
                  </p>
                  <SourceRow source={item.place} order={BANK_ORDER} />
                </div>
              ))}
            </div>
          )}
        </>
      ) : isLedger ? (
        <>
          <h2>
            Funds ledger{run.statement && `, ${day(run.statement.period.from)} to ${day(run.statement.period.to)}`}
          </h2>
          <p className="note">
            Click a figure to see the entries behind it. Click an entry to see its line in the statement and how its balance
            follows from the one before it. Settlement bills are cash, not profit.
          </p>
          <table>
            <thead>
              <tr>
                <th>Line</th>
                <th className="num">Entries</th>
                <th className="num">Amount (INR)</th>
              </tr>
            </thead>
            <tbody>
              {run.figures.map((item) => {
                const strong = item.entries === null || item.entries === undefined;
                return (
                  <tr key={item.id} className={`pick ${ledger?.value.id === item.id ? "on" : ""}`} onClick={() => openLedger(item)}>
                    <td>{strong ? <strong>{item.label}</strong> : item.label}</td>
                    <td className="num">{item.entries ?? ""}</td>
                    <td className="num">{strong ? <strong>{inr(item.amount)}</strong> : inr(item.amount)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {run.statement && run.statement.other_codes.length > 0 && (
            <p className="meta">Types ArthTrace does not know yet, totalled as other: {run.statement.other_codes.join(", ")}.</p>
          )}

          <div id="evidence" />
          {ledger && (
            <div className="panel step">
              <h3>
                Click 1: {ledger.value.label}, {inr(ledger.value.amount)}{" "}
                <span className="badge rule">
                  {ledger.rule.id} {ledger.rule.version}
                </span>
                {ledger.awaiting_ca_confirmation && <span className="badge awaiting">Awaiting CA confirmation</span>}
              </h3>
              <p className="note">
                {ledger.entries.length === 0
                  ? "No entries: every balance follows from the one before it."
                  : `${ledger.entries.length} ${ledger.entries.length === 1 ? "entry" : "entries"}, oldest first.`}
              </p>
              {ledger.entries.length > 0 && (
                <table>
                  <thead>
                    <tr>
                      <th>No.</th>
                      <th>Date</th>
                      <th>Settled</th>
                      <th>Type</th>
                      <th>Reference</th>
                      <th className="num">Credit</th>
                      <th className="num">Debit</th>
                      <th className="num">Balance printed</th>
                      <th className="num">Balance from entries</th>
                    </tr>
                  </thead>
                  <tbody>
                    {ledger.entries.map((item, index) => (
                      <tr
                        key={item.id}
                        className={`pick ${entry?.entry.record.id === item.id ? "on" : ""}`}
                        onClick={async () => setEntry(await evidence<LedgerEntryEvidence>(ledger.next[index]))}
                      >
                        <td>{item.sequence}</td>
                        <td style={{ whiteSpace: "nowrap" }}>{day(item.traded)}</td>
                        <td style={{ whiteSpace: "nowrap" }}>{day(item.settled)}</td>
                        <td>{item.code}</td>
                        <td>
                          <code>{item.reference || item.voucher}</code>
                        </td>
                        <td className="num">{inr(item.credit)}</td>
                        <td className="num">{inr(item.debit)}</td>
                        <td className="num">{inr(item.balance)}</td>
                        <td className="num">
                          {Number(item.balance) === Number(item.expected_balance) ? (
                            inr(item.expected_balance)
                          ) : (
                            <strong>{inr(item.expected_balance)}</strong>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          )}

          {entry && (
            <div className="panel step">
              <h3>
                Click 2: entry {String(entry.entry.record.sequence)} of {day(String(entry.entry.record.traded))}, balance{" "}
                {inr(entry.value.amount)}
              </h3>
              <p>
                {inr(entry.balance.before)} ({entry.balance.before_is}) + credit {inr(entry.balance.credit)} − debit{" "}
                {inr(entry.balance.debit)} = {inr(entry.balance.expected)}. The statement prints {inr(entry.balance.printed)}
                {Number(entry.balance.difference) === 0
                  ? ": they agree."
                  : `: a difference of ${inr(entry.balance.difference)}, raised as exception E3.`}
              </p>
              <p>
                Source: <code>{entry.entry.source.file}</code>, {place(entry.entry.source)}
              </p>
              <SourceRow source={entry.entry.source} order={LEDGER_ORDER} />
            </div>
          )}
        </>
      ) : (
        <>
          <h2>Schedule BP, before charges</h2>
          <p className="note">Click a figure to see the closed trades and rule behind it. Click a closed trade to see its source rows.</p>
          <table>
            <thead>
              <tr>
                <th>Line</th>
                <th className="num">Non-speculative: F&amp;O</th>
                <th className="num">Speculative: same-day equity</th>
              </tr>
            </thead>
            <tbody>
              {BP.map((name) => (
                <tr key={name}>
                  <td>{BP_LABELS[name]}</td>
                  {["fo", "equity_intraday"].map((bucket) => {
                    const item = byField[`${bucket}.${name}`];
                    const on = figure?.value.id === item.id;
                    return (
                      <td key={bucket} className={`num ${on ? "on" : ""}`}>
                        <a href="#evidence" onClick={() => openFigure(item)}>
                          {inr(item.amount)}
                        </a>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>

          <h2>Schedule CG, before expenses</h2>
          <table>
            <tbody>
              {CG.map((field) => {
                const item = byField[field];
                return (
                  <tr key={field} className={`pick ${figure?.value.id === item.id ? "on" : ""}`} onClick={() => openFigure(item)}>
                    <td>{item.label}</td>
                    <td className="num">{inr(item.amount)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>

          <div id="evidence" />
          {figure && (
            <div className="panel step">
              <h3>
                Click 1: {figure.value.label}, {inr(figure.value.amount)}{" "}
                <span className="badge rule">
                  {figure.rule.id} {figure.rule.version}
                </span>
                {figure.awaiting_ca_confirmation && <span className="badge awaiting">Awaiting CA confirmation</span>}
              </h3>
              <p className="note">{figure.matches.length} closed quantities, first in, first out.</p>
              <table>
                <thead>
                  <tr>
                    <th>Instrument</th>
                    <th className="num">Quantity</th>
                    <th>Bought</th>
                    <th className="num">Buy price</th>
                    <th>Sold</th>
                    <th className="num">Sell price</th>
                    <th className="num">P&amp;L</th>
                  </tr>
                </thead>
                <tbody>
                  {figure.matches.map((item, index) => (
                    <tr
                      key={item.id}
                      className={`pick ${match?.match.id === item.id ? "on" : ""}`}
                      onClick={async () => setMatch(await evidence<MatchEvidence>(figure.next[index]))}
                    >
                      <td>
                        {item.instrument_key}
                        {item.opened_by === "SELL" && <span className="meta"> (short: sold first)</span>}
                      </td>
                      <td className="num">{item.quantity}</td>
                      <td>{item.buy.date}</td>
                      <td className="num">{Number(item.buy.price).toFixed(2)}</td>
                      <td>{item.sell.date}</td>
                      <td className="num">{Number(item.sell.price).toFixed(2)}</td>
                      <td className="num">{inr(item.pnl)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {match && (
            <div className="panel step">
              <h3>
                Click 2: {match.value.label}, P&amp;L {inr(match.value.amount)}
              </h3>
              {match.trades.map((item) => (
                <div key={item.trade.id}>
                  <p>
                    <strong>{item.trade.side}</strong> {String(item.trade.quantity)} at {String(item.trade.price)} on{" "}
                    {String(item.trade.trade_date)}, trade {item.trade.trade_id}. Source: <code>{item.source.file}</code>,{" "}
                    {place(item.source)}
                  </p>
                  <SourceRow source={item.source} order={TRADEBOOK_ORDER} />
                </div>
              ))}
            </div>
          )}
        </>
      )}

      <h2>Exceptions</h2>
      {exceptions.length === 0 ? (
        <p className="note">No exceptions in this run.</p>
      ) : (
        <>
          <p className="row note">
            Reviewer reference
            <input type="text" style={{ width: 140 }} value={reviewer} onChange={(e) => setReviewer(e.target.value)} />
            Accept keeps what the engine did, Reject reverses it, and Note only records a remark. Each decision starts a new run
            with a new manifest hash.
          </p>
          <table>
            <thead>
              <tr>
                <th>Code</th>
                <th>Severity</th>
                <th>What</th>
                <th>Status</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {exceptions.map((item) => (
                <tr key={item.id}>
                  <td>{item.code}</td>
                  <td>{item.severity}</td>
                  <td>
                    {item.detail.what}
                    {Array.isArray(item.detail.rows) && ` (rows ${(item.detail.rows as number[]).join(", ")})`}
                    {item.detail.copies?.map((copy) => (
                      <div key={copy.record} className="meta">
                        <code>{fileNames[copy.document_sha256] ?? shortId(copy.document_sha256)}</code> {place(copy)}:{" "}
                        {(item.set_aside ?? item.detail.excluded ?? []).includes(copy.record) ? "set aside" : "counted"}
                      </div>
                    ))}
                    {item.detail.lines?.map((line) => (
                      <div key={`${line.record}-${line.role}`} className="meta">
                        <code>{fileNames[line.document_sha256] ?? shortId(line.document_sha256)}</code> {place(line)}: {line.role}
                      </div>
                    ))}
                    {effect(item) && <div className="meta">{effect(item)}</div>}
                  </td>
                  <td>{item.status}</td>
                  <td>
                    <span className="row">
                      <button className="quiet" onClick={() => decide(item, "accepted")}>
                        Accept
                      </button>
                      <button className="quiet" onClick={() => decide(item, "rejected")}>
                        Reject
                      </button>
                      <button className="quiet" onClick={() => decide(item, "noted")}>
                        Note
                      </button>
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      <h2>Evidence pack</h2>
      <p className="note">The working paper (Excel, live formulas), the manifest and its hash, and the records behind every figure.</p>
      <button onClick={exportPack}>Download evidence pack</button>
      <p className="meta" style={{ marginTop: 16 }}>
        Decisions recorded in this run: {run.decisions.length || "none"}
        {run.decisions.map((item) => ` · exception ${shortId(item.exception_id)} ${item.decision} by ${item.reviewer_ref || "a reviewer"}`)}
      </p>
    </>
  );
}
