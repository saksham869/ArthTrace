"use client";

import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import {
  API,
  ApiError,
  type CaseRecord,
  type Exception,
  type Figure,
  type FigureEvidence,
  type MatchEvidence,
  type Run,
  call,
  inr,
  post,
  shortId,
} from "@/lib/api";

const BP = ["realised_pnl", "turnover_trade_basis", "turnover_contract_basis"];
const BP_LABELS: Record<string, string> = {
  realised_pnl: "Gross profit or loss",
  turnover_trade_basis: "Turnover, trade basis",
  turnover_contract_basis: "Turnover, contract basis",
};
// Zerodha's tradebook columns, in file order (testpack/README.md); anything else follows, sorted.
const FILE_ORDER = ["symbol", "isin", "trade_date", "exchange", "segment", "series", "trade_type", "auction", "quantity",
  "price", "trade_id", "order_id", "order_execution_time", "expiry_date"];

function inFileOrder(cells: Record<string, string>): string[] {
  const known = FILE_ORDER.filter((column) => column in cells);
  return [...known, ...Object.keys(cells).filter((column) => !FILE_ORDER.includes(column)).sort()];
}

const CG = ["equity_delivery.short_term_gain", "equity_delivery.long_term_gain", "equity_delivery.sale_value", "equity_delivery.cost"];

// One run: figures, two clicks to the source rows, exceptions with decisions, and the evidence pack.
export default function RunPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [run, setRun] = useState<Run | null>(null);
  const [kase, setKase] = useState<CaseRecord | null>(null);
  const [exceptions, setExceptions] = useState<Exception[]>([]);
  const [figure, setFigure] = useState<FigureEvidence | null>(null);
  const [match, setMatch] = useState<MatchEvidence | null>(null);
  const [reviewer, setReviewer] = useState("CA-1");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const loaded = await call<Run>(`/runs/${id}`);
      setRun(loaded);
      setKase(await call<CaseRecord>(`/cases/${loaded.case_id}`));
      setExceptions((await call<{ exceptions: Exception[] }>(`/runs/${id}/exceptions`)).exceptions);
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : `Could not reach the service at ${API}.`);
    }
  }, [id]);

  useEffect(() => {
    load();
  }, [load]);

  async function openFigure(chosen: Figure) {
    setMatch(null);
    setFigure(await call<FigureEvidence>(`/values/${encodeURIComponent(chosen.id)}/evidence`));
  }

  async function openMatch(valueId: string) {
    setMatch(await call<MatchEvidence>(`/values/${encodeURIComponent(valueId)}/evidence`));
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

  const byField = Object.fromEntries(run.figures.map((item) => [item.field, item]));
  const awaitingAny = run.figures.some((item) => item.awaiting_ca_confirmation);

  return (
    <>
      <h1>
        {kase ? `${kase.case_ref}, tax year ${kase.tax_year}` : "Run"}{" "}
        <span className={`badge ${run.origin}`}>{run.origin === "real" ? "Real client files" : "Synthetic test data"}</span>
        {awaitingAny && <span className="badge awaiting">Awaiting CA confirmation</span>}
      </h1>
      <p className="meta">
        Run <code>{run.id}</code> · engine {run.engine} · manifest <code>{run.manifest_sha256}</code>
        <br />
        {run.counts.trades} trades read, {run.counts.trades_counted} counted · {run.counts.findings} exceptions ·{" "}
        {run.counts.open_positions} open at the end · formula check{" "}
        <span className={`badge ${run.formula_check.status}`}>{run.formula_check.status}</span>
        {run.formula_check.status === "passed" && `${run.formula_check.checked} figures equal the engine's to the paisa`}
      </p>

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
                  onClick={() => openMatch(figure.next[index])}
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
                {String(item.trade.trade_date)}, trade {item.trade.trade_id}. Source: <code>{item.source.file}</code>, row{" "}
                {item.source.row}
              </p>
              <div className="scroll">
                <table>
                  <thead>
                    <tr>
                      <th>row</th>
                      {inFileOrder(item.source.cells).map((column) => (
                        <th key={column}>{column}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td>{item.source.row}</td>
                      {inFileOrder(item.source.cells).map((column) => (
                        <td key={column}>
                          <code>{item.source.cells[column]}</code>
                        </td>
                      ))}
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          ))}
        </div>
      )}

      <h2>Exceptions</h2>
      {exceptions.length === 0 ? (
        <p className="note">No exceptions in this run.</p>
      ) : (
        <>
          <p className="row note">
            Reviewer reference
            <input type="text" style={{ width: 140 }} value={reviewer} onChange={(e) => setReviewer(e.target.value)} />A
            decision is an input: it starts a new run with a new manifest hash.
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
                  </td>
                  <td>{item.status}</td>
                  <td className="row">
                    <button className="quiet" onClick={() => decide(item, "accepted")}>
                      Accept
                    </button>
                    <button className="quiet" onClick={() => decide(item, "rejected")}>
                      Reject
                    </button>
                    <button className="quiet" onClick={() => decide(item, "noted")}>
                      Note
                    </button>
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
