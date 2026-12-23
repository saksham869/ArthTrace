"use client";

import { FlaskConical, Loader2, ShieldCheck, Undo2 } from "lucide-react";
import { Fragment, useEffect, useRef, useState, type FormEvent } from "react";
import { api, problemText, type CheckedDividend, type CheckedLine, type FirmMaps, type MapCheck, type MapPreview, type StatementMapJson, type StoredMap } from "@/lib/api";
import { exactTitle, formatInr } from "@/lib/format";
import {
  DIVIDEND_KIND,
  KINDS,
  CA_REFERENCE,
  buildMap,
  columnName,
  emptyDraft,
  fieldsFor,
  firstText,
  headerProblem,
  idOf,
  mapIdFrom,
  mapCurrency,
  markersUnder,
  newestVersion,
  nextVersion,
  samplesUnder,
  stillNeeded,
  titleKey,
  titlesOf,
  type KindSpec,
  type MapDraft,
  type Side,
} from "@/lib/maps";
import Drawer from "../common/Drawer";
import { CopyButton, ErrorState, Loading, Notice } from "../common/ui";

type Load<T> = { state: "loading" } | { state: "ok"; value: T } | { state: "failed"; message: string };

const NUMBER_LABELS: Record<string, string> = {
  "1,23,456.78": "1,23,456.78 (Indian)",
  "123,456.78": "123,456.78 (thousands)",
  "123456.78": "123456.78 (no commas)",
};
const NOTE_LIMIT = 500;

function zeroless(amount: string): string {
  return /^-?0+(\.0+)?$/.test(amount) ? "" : amount;
}

// An amount as a person compares it with the statement: rupees grouped the Indian way, any other currency as the
// engine read it. The exact value is in the title.
function money(amount: string | undefined, currency: string | undefined): string {
  if (!amount) return "";
  return currency === "INR" ? formatInr(amount) : `${amount} ${currency ?? ""}`.trim();
}

// Teaching ArthTrace a layout it has no reader for, from the file it refused: the CA picks the header row,
// the column for each field and how the file writes dates and numbers, tries the map on the file as a run
// reads it, then confirms it for the firm. Nothing is kept until a CA confirms.
export default function MapBuilder({
  open,
  firm,
  kind,
  file,
  onClose,
  onRecorded,
}: {
  open: boolean;
  firm: string;
  kind: string; // the kind of document the map reads, such as bank.statement
  file: File | null;
  onClose: () => void;
  onRecorded: (map: StoredMap) => void;
}) {
  const spec: KindSpec | undefined = KINDS[kind];
  const [preview, setPreview] = useState<Load<MapPreview>>({ state: "loading" });
  const [listed, setListed] = useState<Load<FirmMaps>>({ state: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [draft, setDraft] = useState<MapDraft>(() => emptyDraft(spec));
  const [headerNote, setHeaderNote] = useState("");
  const [tried, setTried] = useState<{ key: string; result: MapCheck } | null>(null);
  const [trying, setTrying] = useState(false);
  const [tryError, setTryError] = useState("");
  const [recordError, setRecordError] = useState("");
  const loadedFor = useRef<{ file: File; firm: string; kind: string; attempt: number } | null>(null);
  const latest = useRef(0);

  // Loads the file's rows and the firm's maps for a new file, firm or retry. Closing the panel and opening it
  // again for the same file keeps the CA's picks, and a load still on its way when the panel closes lands.
  useEffect(() => {
    if (!open || !file) return;
    const loaded = loadedFor.current;
    if (loaded && loaded.file === file && loaded.firm === firm && loaded.kind === kind && loaded.attempt === attempt) {
      api.firmMaps(firm).then(
        (value) => setListed({ state: "ok", value }),
        () => undefined,
      ); // the firm's versions may have moved on while the panel was closed
      return;
    }
    loadedFor.current = { file, firm, kind, attempt };
    const mine = ++latest.current;
    const live = () => mine === latest.current; // an answer for an earlier file or try is dropped
    setPreview({ state: "loading" });
    setListed({ state: "loading" });
    setDraft(emptyDraft(KINDS[kind]));
    setHeaderNote("");
    setTried(null);
    setTryError("");
    setRecordError("");
    api.previewMap(firm, file).then(
      (value) => live() && setPreview({ state: "ok", value }),
      (problem) => live() && setPreview({ state: "failed", message: problemText(problem, "The file could not be shown.") }),
    );
    api.firmMaps(firm).then(
      (value) => live() && setListed({ state: "ok", value }),
      (problem) => live() && setListed({ state: "failed", message: problemText(problem, "The firm's maps could not be loaded.") }),
    );
  }, [open, file, firm, kind, attempt]);

  const title = "Teach ArthTrace this layout";
  const subtitle = <span className="tiny faint">{file?.name}</span>;
  if (preview.state === "failed" || listed.state === "failed") {
    const message = preview.state === "failed" ? preview.message : listed.state === "failed" ? listed.message : "";
    return (
      <Drawer open={open} onClose={onClose} title={title} subtitle={subtitle} label="Teach a layout">
        <ErrorState title="This file cannot be mapped here" message={message} onRetry={() => setAttempt((count) => count + 1)} />
      </Drawer>
    );
  }
  if (!spec) {
    return (
      <Drawer open={open} onClose={onClose} title={title} subtitle={subtitle} label="Teach a layout">
        <Notice tone="warn">This screen cannot build a map of kind {kind} yet.</Notice>
      </Drawer>
    );
  }
  if (preview.state === "loading" || listed.state === "loading" || !file) {
    return (
      <Drawer open={open} onClose={onClose} title={title} subtitle={subtitle} label="Teach a layout">
        <Loading text="Reading the file's rows…" />
      </Drawer>
    );
  }

  const rows = preview.value;
  const firmMaps = listed.value;
  const formats = firmMaps.formats;
  const readsKind = firmMaps.kinds.some((item) => item.kind === spec.kind);
  const headerIndex = draft.headerRow === null ? -1 : rows.rows.findIndex((row) => row.row === draft.headerRow);
  const header = headerIndex >= 0 ? titlesOf(rows.rows[headerIndex].cells) : [];
  const column = (title: string | undefined) => (title ? header.indexOf(title) : -1);
  const samples = (field: string, count = 3) => samplesUnder(rows, headerIndex, column(draft.columns[field]), draft.end, count);
  const id = idOf(draft);
  const version = nextVersion(firmMaps.history, id);
  const existing = newestVersion(firmMaps.history, id);
  const needed = stillNeeded(draft, spec);
  const map: StatementMapJson | null = needed.length ? null : buildMap(draft, header, version, formats.format, spec);
  const key = map ? JSON.stringify(map) : "";
  const result = tried && tried.key === key ? tried.result : null;
  const stale = Boolean(tried) && !result;
  const readable = Boolean(result?.fits && !result.refused && (result.count ?? 0) > 0);
  const width = Math.max(1, ...rows.rows.map((row) => row.cells.length));
  const side = markersUnder(rows, headerIndex, column(draft.columns.side), draft.end);
  // The row the table ends at, as the engine finds it: the first under the header whose first cell starts
  // with the end text, capitals and spaces aside.
  const endKey = titleKey(draft.end);
  const endIndex = headerIndex < 0 || !endKey ? -1 : rows.rows.findIndex((row, index) => index > headerIndex && titleKey(firstText(row)).startsWith(endKey));

  // After a refused confirmation the firm's versions may have moved on; the draft stays as it is.
  function reloadMaps() {
    api.firmMaps(firm).then(
      (value) => setListed({ state: "ok", value }),
      () => undefined,
    );
  }

  function change(next: Partial<MapDraft>) {
    setDraft((current) => ({ ...current, ...next }));
  }

  function chooseHeader(index: number) {
    const problem = headerProblem(rows, index);
    setHeaderNote(problem);
    if (problem) return;
    change({ headerRow: rows.rows[index].row, columns: {}, sides: {} });
  }

  async function tryMap() {
    if (!map || !file) return;
    setTrying(true);
    setTryError("");
    setRecordError("");
    try {
      setTried({ key: JSON.stringify(map), result: await api.checkMap(firm, file, map) });
    } catch (problem) {
      setTried(null);
      setTryError(problemText(problem, "The map could not be tried."));
    } finally {
      setTrying(false);
    }
  }

  return (
    <Drawer open={open} onClose={onClose} title={title} subtitle={subtitle} label="Teach a layout">
      <Notice tone="info">
        No reader in ArthTrace knows this {spec.document}&apos;s layout. Map it once for {firm}: choose the row with the column titles, the column for each field,
        and how the file writes dates and numbers. Try the map on this file, then confirm it as a CA. Nothing is kept until then, and no column or format is chosen
        for you.
      </Notice>
      {!readsKind && <Notice tone="warn">This service reads no {spec.document} maps, so this screen cannot build one.</Notice>}

      <section className="section" aria-labelledby="map-header">
        <div className="section-head">
          <div>
            <h3 id="map-header" style={{ fontSize: 14 }}>
              1. The row with the column titles
            </h3>
            <p>
              {rows.form === "csv" ? "CSV file" : `${rows.form === "xls" ? "Excel 97-2003 workbook" : "Excel workbook"}, sheet ${rows.sheet}`} · {rows.total_rows} rows with text
              {rows.omitted > 0 ? ` · ${rows.omitted} rows after row ${rows.gap_after} not shown` : ""}
            </p>
          </div>
          {draft.headerRow !== null && (
            <button type="button" className="btn sm" onClick={() => change({ headerRow: null, columns: {}, sides: {}, end: "" })}>
              <Undo2 size={14} aria-hidden="true" /> Choose another row
            </button>
          )}
        </div>
        <div className="section-body stack" style={{ gap: 10 }}>
          <p className="small muted">
            {draft.headerRow === null
              ? `Click the row that names the columns. A map looks for it among the first ${rows.max_preamble} rows with text; the rows above it, such as the bank's name and the account, are not read.`
              : `Row ${draft.headerRow} names the columns. Under it, press "Ends the table" on the first row that is not a line, such as a summary.`}
          </p>
          {headerNote && <Notice tone="warn">{headerNote}</Notice>}
          <div className="table-wrap" style={{ maxHeight: 320, overflowY: "auto", border: "1px solid var(--border)", borderRadius: 8 }}>
            <table className="table" aria-label={`The rows of ${file.name}`}>
              <thead>
                <tr>
                  <th scope="col" className="num sticky-start">
                    Row
                  </th>
                  {Array.from({ length: width }, (_, index) => (
                    <th key={index} scope="col">
                      {columnName(index, rows.form)}
                    </th>
                  ))}
                  {draft.headerRow !== null && <th scope="col" />}
                </tr>
              </thead>
              <tbody>
                {rows.rows.map((row, index) => {
                  const picking = draft.headerRow === null && index < rows.max_preamble;
                  const below = headerIndex >= 0 && index > headerIndex && (endIndex < 0 || index <= endIndex);
                  const ends = index === endIndex;
                  const unread = headerIndex >= 0 && (index < headerIndex || (endIndex >= 0 && index > endIndex));
                  return (
                    <Fragment key={row.row}>
                      <tr
                        className={picking ? "pick" : undefined}
                        aria-selected={index === headerIndex}
                        tabIndex={picking ? 0 : undefined}
                        aria-label={picking ? `Row ${row.row}: use as the header row` : undefined}
                        onClick={picking ? () => chooseHeader(index) : undefined}
                        onKeyDown={
                          picking
                            ? (event) => {
                                if (event.key === "Enter" || event.key === " ") {
                                  event.preventDefault();
                                  chooseHeader(index);
                                }
                              }
                            : undefined
                        }
                        style={unread ? { opacity: 0.55 } : undefined}
                      >
                        <td className="num mono tiny faint sticky-start">{row.row}</td>
                        {Array.from({ length: width }, (_, at) => {
                          const cell = row.cells[at] ?? "";
                          return (
                            <td key={at} className="small" title={cell.length > 24 ? cell : undefined} style={{ maxWidth: 180, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", fontWeight: index === headerIndex ? 600 : undefined }}>
                              {cell}
                            </td>
                          );
                        })}
                        {draft.headerRow !== null && (
                          <td className="actions">
                            {below &&
                              (ends ? (
                                <span className="tiny" style={{ color: "var(--accent)" }}>
                                  The table ends here
                                </span>
                              ) : (
                                <button type="button" className="btn ghost sm reveal" onClick={() => change({ end: firstText(row) })} aria-label={`Row ${row.row} ends the table`}>
                                  Ends the table
                                </button>
                              ))}
                          </td>
                        )}
                      </tr>
                      {rows.gap_after === row.row && (
                        <tr>
                          <td colSpan={width + (draft.headerRow !== null ? 2 : 1)} className="tiny faint" style={{ textAlign: "center" }}>
                            {rows.omitted} rows not shown
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      {draft.headerRow !== null && (
        <>
          <section className="section" aria-labelledby="map-columns">
            <div className="section-head">
              <h3 id="map-columns" style={{ fontSize: 14 }}>
                2. The column for each field
              </h3>
              {spec.amounts && (
                <div className="segmented" role="group" aria-label="How the bank prints amounts">
                  <button type="button" aria-pressed={draft.amounts === "two"} onClick={() => change({ amounts: "two", sides: {} })}>
                    Debit and credit columns
                  </button>
                  <button type="button" aria-pressed={draft.amounts === "one"} onClick={() => change({ amounts: "one" })}>
                    An amount and a side column
                  </button>
                </div>
              )}
            </div>
            <div className="section-body stack">
              <div className="fields">
                {fieldsFor(draft, spec).map((field) => {
                  const optional = spec.optional.includes(field);
                  const shown = samples(field.field);
                  return (
                    <div className="field" key={field.field}>
                      <label htmlFor={`map-field-${field.field}`}>
                        {field.label}
                        {optional ? <span className="faint"> (optional)</span> : null}
                      </label>
                      <select id={`map-field-${field.field}`} value={draft.columns[field.field] ?? ""} onChange={(event) => change({ columns: { ...draft.columns, [field.field]: event.target.value } })}>
                        <option value="">{optional ? "Not printed" : "Choose a column"}</option>
                        {header.map((title, at) => (
                          <option key={title} value={title}>
                            {title} ({columnName(at, rows.form)})
                          </option>
                        ))}
                      </select>
                      <span className="hint">{shown.length ? `Shows ${shown.join(" · ")}` : field.help}</span>
                    </div>
                  );
                })}
              </div>
              {spec.amounts && draft.amounts === "one" && draft.columns.side && (
                <div className="stack" style={{ gap: 8 }}>
                  <span className="small" style={{ fontWeight: 500 }}>
                    What each mark in {draft.columns.side} means
                  </span>
                  {side.markers.length === 0 && <span className="small faint">The column shows no marks in the rows above.</span>}
                  <div className="fields">
                    {side.markers.map((marker) => (
                      <div className="field" key={marker}>
                        <label htmlFor={`map-side-${marker}`}>
                          <span className="mono">{marker}</span>
                        </label>
                        <select
                          id={`map-side-${marker}`}
                          value={draft.sides[marker] ?? ""}
                          onChange={(event) => change({ sides: { ...draft.sides, [marker]: event.target.value as Side } })}
                        >
                          <option value="">Choose</option>
                          <option value="debit">Debit: money out</option>
                          <option value="credit">Credit: money in</option>
                        </select>
                      </div>
                    ))}
                  </div>
                  {side.more && <Notice tone="warn">The column shows more than {side.markers.length} different marks, more than a map can name.</Notice>}
                </div>
              )}
            </div>
          </section>

          <section className="section" aria-labelledby="map-formats">
            <div className="section-head">
              <h3 id="map-formats" style={{ fontSize: 14 }}>
                3. How the file writes it
              </h3>
            </div>
            <div className="section-body stack">
              <div className="fields">
                <div className="field">
                  <label htmlFor="map-dates">Dates</label>
                  <select id="map-dates" value={draft.dates} onChange={(event) => change({ dates: event.target.value })}>
                    <option value="">Choose a format</option>
                    {formats.dates.map((format) => (
                      <option key={format} value={format}>
                        {format}
                      </option>
                    ))}
                  </select>
                  <span className="hint">{samples(spec.dateField).length ? `The date column shows ${samples(spec.dateField).join(" · ")}` : "Choose the date column first."}</span>
                </div>
                <div className="field">
                  <label htmlFor="map-numbers">Numbers</label>
                  <select id="map-numbers" value={draft.numbers} onChange={(event) => change({ numbers: event.target.value })}>
                    <option value="">Choose a style</option>
                    {formats.numbers.map((style) => (
                      <option key={style} value={style}>
                        {NUMBER_LABELS[style] ?? style}
                      </option>
                    ))}
                  </select>
                  <span className="hint">
                    {samples(spec.numberField).length ? `The ${spec.kind === DIVIDEND_KIND ? "gross" : "balance"} column shows ${samples(spec.numberField).join(" · ")}` : "A number with no commas reads in every style."}
                  </span>
                </div>
                {spec.order && (
                <div className="field">
                  <label htmlFor="map-order">Order of the lines</label>
                  <select id="map-order" value={draft.order} onChange={(event) => change({ order: event.target.value })}>
                    <option value="">Choose</option>
                    {formats.orders.map((order) => (
                      <option key={order} value={order}>
                        {order[0].toUpperCase() + order.slice(1)}
                      </option>
                    ))}
                  </select>
                  <span className="hint">{samples(spec.dateField, 4).length > 1 ? `The first lines are dated ${samples(spec.dateField, 4).join(" · ")}` : "Which line the statement lists first."}</span>
                </div>
                )}
                <div className="field">
                  <label htmlFor="map-end">The table ends at a row starting</label>
                  <input id="map-end" type="text" value={draft.end} onChange={(event) => change({ end: event.target.value })} autoComplete="off" spellCheck={false} placeholder="Such as Statement Summary" />
                  <span className="hint">Optional: leave it empty when the lines run to the file&apos;s end.</span>
                </div>
              </div>
              {spec.marks && (
                <label className="check small">
                  <input type="checkbox" checked={draft.marks} onChange={(event) => change({ marks: event.target.checked })} />
                  <span>Balances are printed with Cr or Dr after them, such as 2,05,000.00 Cr. Cr reads as money in the account, Dr as an overdrawn balance.</span>
                </label>
              )}
            </div>
          </section>

          <section className="section" aria-labelledby="map-name">
            <div className="section-head">
              <h3 id="map-name" style={{ fontSize: 14 }}>
                4. Name the map
              </h3>
            </div>
            <div className="section-body stack">
              <div className="fields">
                <div className="field" style={{ gridColumn: "1 / -1" }}>
                  <label htmlFor="map-title">Title</label>
                  <input id="map-title" type="text" value={draft.title} onChange={(event) => change({ title: event.target.value })} autoComplete="off" maxLength={200} placeholder="Such as the bank and the account: savings account download" />
                </div>
                <div className="field">
                  <label htmlFor="map-id">Map id</label>
                  <input id="map-id" type="text" className="mono" value={draft.id} onChange={(event) => change({ id: event.target.value })} autoComplete="off" spellCheck={false} placeholder={mapIdFrom(draft.title) || "made from the title"} />
                  <span className="hint">Made from the title unless you write one.</span>
                </div>
                {mapCurrency(draft, spec) ? (
                  <div className="field">
                    <label htmlFor="map-currency">{spec.currencyColumn ? `Currency of every ${spec.noun[0]}` : "Account currency"}</label>
                    <input id="map-currency" type="text" className="mono" value={draft.currency} onChange={(event) => change({ currency: event.target.value })} autoComplete="off" spellCheck={false} maxLength={3} placeholder={spec.currencyColumn ? "Such as USD" : undefined} />
                    {spec.currencyColumn && <span className="hint">The file prints no currency column, so the map gives the one currency they are all paid in.</span>}
                  </div>
                ) : (
                  <div className="field">
                    <span className="label">Currency</span>
                    <span className="small muted">Each {spec.noun[0]}&apos;s currency comes from the {draft.columns.currency} column.</span>
                  </div>
                )}
              </div>
              {id && (
                <p className="small muted">
                  {existing
                    ? `${firm} has version ${existing.version} of ${id} (${existing.title})${existing.withdrawn_at ? ", withdrawn" : ""}. This one would be version ${version}: from then on the firm's uploads and runs read with it, and runs made before keep the version they used.`
                    : `This would be version 1 of ${id}.`}
                </p>
              )}
            </div>
          </section>
        </>
      )}

      <section className="section" aria-labelledby="map-try">
        <div className="section-head">
          <h3 id="map-try" style={{ fontSize: 14 }}>
            5. Try it on this file
          </h3>
          <button type="button" className="btn primary sm" onClick={tryMap} disabled={!map || trying}>
            {trying ? <Loader2 size={14} className="spin" aria-hidden="true" /> : <FlaskConical size={14} aria-hidden="true" />} Try the map
          </button>
        </div>
        <div className="section-body stack" aria-live="polite">
          {needed.length > 0 && <p className="small muted">Still needed: {needed.join("; ")}.</p>}
          {tryError && <Notice tone="bad">{tryError}</Notice>}
          {recordError && <Notice tone="bad">The map was not recorded: {recordError}</Notice>}
          {stale && !tryError && <Notice tone="warn">The map changed after it was tried. Try it again.</Notice>}
          {result && <TryResult result={result} spec={spec} />}
        </div>
      </section>

      {readable && map && result && (
        <ConfirmForm
          firm={firm}
          map={map}
          spec={spec}
          result={result}
          onRecorded={onRecorded}
          onFailed={(message) => {
            setRecordError(message);
            reloadMaps();
          }}
        />
      )}
    </Drawer>
  );
}

function TryResult({ result, spec }: { result: MapCheck; spec: KindSpec }) {
  if (!result.fits) return <Notice tone="bad">The map does not fit this file: {result.said}</Notice>;
  const ends = result.end_row ? `, and the table ends at row ${result.end_row}` : "";
  if (result.refused) {
    return (
      <Notice tone="bad">
        The header is at row {result.header_row}
        {ends}, but a line does not fit the map: {result.refused}. Fix the map, or end the table before that row if it is not a line.
      </Notice>
    );
  }
  const span = result.rows ? ` from rows ${result.rows[0]} to ${result.rows[1]}` : "";
  const count = result.count ?? 0;
  const read = `${count} ${spec.noun[count === 1 ? 0 : 1]} read${span}${ends}.`;
  const shown = result.lines ?? [];
  const more = count > shown.length && <span className="tiny faint">The first {shown.length} of {count}, in the file&apos;s order.</span>;
  const frame = { maxHeight: 280, overflowY: "auto" as const, border: "1px solid var(--border)", borderRadius: 8 };
  if (spec.kind === DIVIDEND_KIND) {
    const dividends = shown as CheckedDividend[];
    return (
      <div className="stack" style={{ gap: 10 }}>
        <Notice tone="good">
          {read} {result.summary}.
        </Notice>
        <div className="table-wrap" style={frame}>
          <table className="table" aria-label="The dividends the map reads">
            <thead>
              <tr>
                <th scope="col" className="num">
                  Row
                </th>
                <th scope="col">Paid</th>
                <th scope="col">Payer</th>
                <th scope="col">ISIN</th>
                <th scope="col">Country</th>
                <th scope="col" className="num">
                  Gross
                </th>
                <th scope="col" className="num">
                  Tax withheld
                </th>
              </tr>
            </thead>
            <tbody>
              {dividends.map((item) => (
                <tr key={item.row}>
                  <td className="num mono tiny faint">{item.row}</td>
                  <td className="mono small" style={{ whiteSpace: "nowrap" }}>
                    {item.pay_date}
                  </td>
                  <td className="small">{item.payer}</td>
                  <td className="mono small">{item.isin}</td>
                  <td className="mono small">{item.country}</td>
                  <td className="num mono small" style={{ whiteSpace: "nowrap" }}>
                    {money(item.gross, item.currency)}
                  </td>
                  <td className="num mono small" style={{ whiteSpace: "nowrap" }}>
                    {money(item.tax_withheld, item.currency)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {more}
      </div>
    );
  }
  const lines = shown as CheckedLine[];
  return (
    <div className="stack" style={{ gap: 10 }}>
      <Notice tone={result.balances_follow ? "good" : "warn"}>
        {read} Opening balance {money(result.opening, result.currency)}, closing balance {money(result.closing, result.currency)}.{" "}
        {result.balances_follow
          ? "Every balance follows from the one before."
          : `${result.breaks} balances do not follow from the line before: check the debit and credit columns and the order. If the statement itself breaks there, a run shows it as finding E3.`}
      </Notice>
      <div className="table-wrap" style={frame}>
        <table className="table" aria-label="The lines the map reads">
          <thead>
            <tr>
              <th scope="col" className="num">
                Row
              </th>
              <th scope="col">Date</th>
              <th scope="col">Narration</th>
              <th scope="col" className="num">
                Debit
              </th>
              <th scope="col" className="num">
                Credit
              </th>
              <th scope="col" className="num">
                Balance
              </th>
            </tr>
          </thead>
          <tbody>
            {lines.map((line) => (
              <tr key={line.row}>
                <td className="num mono tiny faint">{line.row}</td>
                <td className="mono small" style={{ whiteSpace: "nowrap" }}>
                  {line.posted}
                </td>
                <td className="small">{line.narration}</td>
                <td className="num mono small" title={zeroless(line.debit) ? exactTitle(line.debit, line.currency) : undefined}>
                  {money(zeroless(line.debit), line.currency)}
                </td>
                <td className="num mono small" title={zeroless(line.credit) ? exactTitle(line.credit, line.currency) : undefined}>
                  {money(zeroless(line.credit), line.currency)}
                </td>
                <td className="num mono small" title={exactTitle(line.balance, line.currency)}>
                  {money(line.balance, line.currency)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {more}
    </div>
  );
}

function ConfirmForm({
  firm,
  map,
  spec,
  result,
  onRecorded,
  onFailed,
}: {
  firm: string;
  map: StatementMapJson;
  spec: KindSpec;
  result: MapCheck;
  onRecorded: (map: StoredMap) => void;
  onFailed: (message: string) => void;
}) {
  const [reference, setReference] = useState("");
  const [note, setNote] = useState("");
  const [compared, setCompared] = useState(false);
  const [touched, setTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const referenceProblem = CA_REFERENCE.test(reference.trim()) ? "" : "Letters, digits, dot, dash or underscore, up to 32: a reference, never a name.";
  const tooLong = note.trim().length > NOTE_LIMIT ? `A note has at most ${NOTE_LIMIT} characters.` : "";

  async function confirm(event: FormEvent) {
    event.preventDefault();
    setTouched(true);
    if (referenceProblem || tooLong || !compared || busy) return;
    setBusy(true);
    try {
      const answer = await api.recordMap(firm, { map, confirmed_by: reference.trim(), note: note.trim() });
      onRecorded(answer.map);
    } catch (failure) {
      onFailed(problemText(failure, "The service gave no reason."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="section" aria-labelledby="map-confirm">
      <div className="section-head">
        <h3 id="map-confirm" style={{ fontSize: 14 }}>
          6. Confirm it as a CA of {firm}
        </h3>
        <CopyButton text={JSON.stringify(map, null, 2)} label="Copy the map" describe="Copy the map's JSON" />
      </div>
      <form className="section-body stack" onSubmit={confirm} noValidate aria-label="Confirm the map">
        <div className="fields">
          <div className="field">
            <label htmlFor="map-ca-reference">CA reference</label>
            <input
              id="map-ca-reference"
              type="text"
              value={reference}
              onChange={(event) => setReference(event.target.value)}
              aria-invalid={touched && Boolean(referenceProblem)}
              aria-describedby="map-ca-reference-hint"
              autoComplete="off"
              spellCheck={false}
            />
            <span id="map-ca-reference-hint" className="hint">
              A membership number or the firm&apos;s reference for the CA, never a name.
            </span>
            {touched && referenceProblem && <span className="field-error">{referenceProblem}</span>}
          </div>
          <div className="field">
            <label htmlFor="map-ca-note">Note (optional)</label>
            <textarea id="map-ca-note" value={note} onChange={(event) => setNote(event.target.value)} aria-invalid={Boolean(tooLong)} maxLength={NOTE_LIMIT + 50} />
            {tooLong && <span className="field-error">{tooLong}</span>}
          </div>
        </div>
        <label className="check small">
          <input type="checkbox" checked={compared} onChange={(event) => setCompared(event.target.checked)} aria-invalid={touched && !compared} />
          <span>
            I compared the {result.count} {spec.noun[result.count === 1 ? 0 : 1]} this map reads {spec.compared}.
          </span>
        </label>
        {touched && !compared && <span className="field-error">Tick this once you have compared the lines with the statement.</span>}
        <p className="tiny faint">
          The service records today&apos;s date. From then on {firm}&apos;s uploads and runs read files in this layout, and each run records the map version that
          read its files. A map is never changed: a change is a new version.
        </p>
        <div className="row">
          <button type="submit" className="btn primary" disabled={busy}>
            <ShieldCheck size={14} aria-hidden="true" /> {busy ? "Recording…" : `Confirm version ${map.version} of ${map.id}`}
          </button>
        </div>
      </form>
    </section>
  );
}
