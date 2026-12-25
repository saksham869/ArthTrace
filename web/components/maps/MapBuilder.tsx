"use client";

import { FlaskConical, KeyRound, Loader2, ShieldCheck, Undo2 } from "lucide-react";
import { Fragment, useEffect, useRef, useState, type FormEvent } from "react";
import {
  api,
  problemText,
  type CheckedBankPayment,
  type CheckedSettlementLine,
  type CheckedAisSale,
  type CheckedTdsLine,
  type CheckedDividend,
  type CheckedLine,
  type CheckedPayment,
  type FirmMaps,
  type MapCheck,
  type MapPreview,
  type StatementMapJson,
  type StoredMap,
} from "@/lib/api";
import { exactTitle, formatInr } from "@/lib/format";
import {
  APPROVED_KIND,
  DIVIDEND_KIND,
  KINDS,
  REPORT_KIND,
  SETTLEMENT_KIND,
  AIS_KIND,
  TDS_KIND,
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
  markersApply,
  markersUnder,
  newestVersion,
  nextVersion,
  onlyIn,
  passedOver,
  place,
  samplesUnder,
  stillNeeded,
  titleKey,
  titlesOf,
  where,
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
const FORM_LABELS: Record<string, string> = { csv: "CSV file", html: "Web page saved as a spreadsheet" }; // a workbook names its sheet
const NOTE_LIMIT = 500;
const MAX_SKIP = 20; // the engine's: a map passes over lines starting with at most 20 texts
const LOCKED = /password-protected|password does not open/;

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
// reads it, then confirms it for the firm. Nothing is kept until a CA confirms. A PDF shows its lines by page;
// once the CA picks the header line, the service splits the lines under it into its columns, as a run does. A
// password-protected PDF's password is asked for here, held in memory for this file only and sent with each read.
export default function MapBuilder({
  open,
  firm,
  kind,
  file,
  caseId = "",
  onClose,
  onRecorded,
}: {
  open: boolean;
  firm: string;
  kind: string; // the kind of document the map reads, such as bank.statement
  file: File | null;
  caseId?: string; // the case the file is for: a scan reads through the reading the case keeps of it
  onClose: () => void;
  onRecorded: (map: StoredMap, password: string) => void; // a PDF's password, for the one upload that follows, or ""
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
  const [table, setTable] = useState<Load<MapPreview> | null>(null); // a PDF's lines split under the chosen header
  const [secretInput, setSecretInput] = useState("");
  const [skipText, setSkipText] = useState("");
  const loadedFor = useRef<{ file: File; firm: string; kind: string; attempt: number } | null>(null);
  const latest = useRef(0);
  const latestTable = useRef(0);
  const secretFor = useRef<{ file: File; password: string } | null>(null); // never stored, never shown
  const secret = () => (file && secretFor.current?.file === file ? secretFor.current.password : "");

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
    setTable(null);
    setSkipText("");
    api.previewMap(firm, file, { password: secretFor.current?.file === file ? secretFor.current.password : "", caseId }).then(
      (value) => live() && setPreview({ state: "ok", value }),
      (problem) => live() && setPreview({ state: "failed", message: problemText(problem, "The file could not be shown.") }),
    );
    api.firmMaps(firm).then(
      (value) => live() && setListed({ state: "ok", value }),
      (problem) => live() && setListed({ state: "failed", message: problemText(problem, "The firm's maps could not be loaded.") }),
    );
  }, [open, file, firm, kind, attempt, caseId]);

  // A PDF's lines split under the header the CA picked, as a run splits them; asked again when the header changes.
  const pdfForm = preview.state === "ok" && preview.value.form === "pdf";
  const { headerRow, headerPage, headerBelow } = draft;
  useEffect(() => {
    if (!open || !file || !pdfForm || headerRow === null || headerPage === null) return;
    const mine = ++latestTable.current;
    setTable({ state: "loading" });
    const password = secretFor.current?.file === file ? secretFor.current.password : "";
    api.previewMap(firm, file, { password, caseId, header: { page: headerPage, line: headerRow, below: headerBelow } }).then(
      (value) => mine === latestTable.current && setTable({ state: "ok", value }),
      (problem) => mine === latestTable.current && setTable({ state: "failed", message: problemText(problem, "The lines under the header could not be read.") }),
    );
  }, [open, file, firm, caseId, pdfForm, headerRow, headerPage, headerBelow]);

  const title = "Teach ArthTrace this layout";
  const subtitle = <span className="tiny faint">{file?.name}</span>;
  if (preview.state === "failed" && file && LOCKED.test(preview.message)) {
    const wrong = /does not open/.test(preview.message);
    return (
      <Drawer open={open} onClose={onClose} title={title} subtitle={subtitle} label="Teach a layout">
        <form
          className="stack"
          aria-label="Unlock the PDF to read it"
          onSubmit={(event) => {
            event.preventDefault();
            if (!secretInput) return;
            secretFor.current = { file, password: secretInput };
            setSecretInput("");
            setAttempt((count) => count + 1);
          }}
        >
          <Notice tone={wrong ? "bad" : "info"}>
            {wrong ? "That password does not open this PDF. " : "This PDF is password-protected. "}
            Give its password to read its lines here. It is sent with each read of this panel, used in memory, and kept nowhere: not by the service, not in this
            browser.
          </Notice>
          <div className="field">
            <label htmlFor="map-pdf-password">PDF password</label>
            <input id="map-pdf-password" type="password" value={secretInput} onChange={(event) => setSecretInput(event.target.value)} autoComplete="off" />
          </div>
          <div className="row">
            <button type="submit" className="btn primary sm" disabled={!secretInput}>
              <KeyRound size={14} aria-hidden="true" /> Read the PDF
            </button>
          </div>
        </form>
      </Drawer>
    );
  }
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

  const first = preview.value;
  const pdf = first.form === "pdf";
  const picked = draft.headerRow !== null;
  const splitting = pdf && picked && table?.state !== "ok"; // a PDF's lines under its header are on their way
  const rows = pdf && picked && table?.state === "ok" ? table.value : first;
  const firmMaps = listed.value;
  const formats = firmMaps.formats;
  const readsKind = firmMaps.kinds.some((item) => item.kind === spec.kind);
  const headerIndex = draft.headerRow === null ? -1 : rows.rows.findIndex((row) => row.row === draft.headerRow && (row.page ?? null) === draft.headerPage);
  const header = headerIndex >= 0 && !splitting ? titlesOf(rows.rows[headerIndex].cells) : [];
  const headerLine = pdf && picked ? first.rows.find((row) => row.row === draft.headerRow && row.page === draft.headerPage) : undefined;
  const column = (title: string | undefined) => (title ? header.indexOf(title) : -1);
  const samples = (field: string, count = 3) => samplesUnder(rows, headerIndex, column(draft.columns[field]), draft.end, count, draft.skip);
  const id = idOf(draft);
  const version = nextVersion(firmMaps.history, id);
  const existing = newestVersion(firmMaps.history, id);
  const needed = stillNeeded(draft, spec, first.form);
  const map: StatementMapJson | null = needed.length || splitting ? null : buildMap(draft, header, version, formats.format, spec, first.form);
  const key = map ? JSON.stringify(map) : "";
  const result = tried && tried.key === key ? tried.result : null;
  const stale = Boolean(tried) && !result;
  const readable = Boolean(result?.fits && !result.refused && (result.count ?? 0) > 0);
  const width = Math.max(1, ...rows.rows.map((row) => row.cells.length));
  const markerField = spec.markerField ?? "side";
  const numberField = spec.taxSign && draft.amounts === "one" ? "amount" : spec.numberField; // whose values show the style
  const side = markersUnder(rows, headerIndex, column(draft.columns[markerField]), draft.end, draft.skip);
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
    const row = rows.rows[index];
    setTable(null);
    change({ headerRow: row.row, headerPage: row.page ?? null, headerBelow: false, columns: {}, sides: {}, wraps: [] });
  }

  // A PDF's header printed over two lines: its titles join the line below, as the engine joins them.
  function chooseBelow(on: boolean) {
    if (!headerLine) return;
    const problem = headerProblem(first, first.rows.indexOf(headerLine), on ? headerLine.below : undefined);
    setHeaderNote(problem);
    if (problem) return;
    setTable(null);
    change({ headerBelow: on, columns: {}, sides: {}, wraps: [] });
  }

  function clearHeader() {
    setTable(null);
    setHeaderNote("");
    change({ headerRow: null, headerPage: null, headerBelow: false, columns: {}, sides: {}, wraps: [], end: "", skip: [] });
  }

  function passOver(text: string) {
    const kept = text.trim();
    if (!kept || draft.skip.length >= MAX_SKIP || draft.skip.some((item) => titleKey(item) === titleKey(kept))) return;
    change({ skip: [...draft.skip, kept] });
  }

  async function tryMap() {
    if (!map || !file) return;
    setTrying(true);
    setTryError("");
    setRecordError("");
    try {
      setTried({ key: JSON.stringify(map), result: await api.checkMap(firm, file, map, secret(), caseId) });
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
        No reader in ArthTrace knows this {spec.document}&apos;s layout. Map it once for {firm}: choose the {pdf ? "line" : "row"} with the column titles, the
        column for each field, and how the file writes dates and numbers. Try the map on this file, then confirm it as a CA. Nothing is kept until then, and no column or format is chosen
        for you.
      </Notice>
      {!readsKind && <Notice tone="warn">This service reads no {spec.document} maps, so this screen cannot build one.</Notice>}

      <section className="section" aria-labelledby="map-header">
        <div className="section-head">
          <div>
            <h3 id="map-header" style={{ fontSize: 14 }}>
              1. The {pdf ? "line" : "row"} with the column titles
            </h3>
            <p>
              {pdf
                ? `PDF · ${first.pages ?? 1} ${first.pages === 1 ? "page" : "pages"} · ${rows.total_rows} lines`
                : `${FORM_LABELS[rows.form] ?? `${rows.form === "xls" ? "Excel 97-2003 workbook" : "Excel workbook"}, sheet ${rows.sheet}`} · ${rows.total_rows} rows with text`}
              {rows.omitted > 0 ? ` · ${rows.omitted} ${pdf ? "lines" : "rows"} after ${place(rows.gap_after_page, rows.gap_after ?? 0)} not shown` : ""}
            </p>
          </div>
          {draft.headerRow !== null && (
            <button type="button" className="btn sm" onClick={clearHeader}>
              <Undo2 size={14} aria-hidden="true" /> Choose another {pdf ? "line" : "row"}
            </button>
          )}
        </div>
        <div className="section-body stack" style={{ gap: 10 }}>
          <p className="small muted">
            {draft.headerRow === null
              ? pdf
                ? "Click the line that names the columns. It may be on any page, and on a page that prints it again the lines above it, such as the bank's name, are not read."
                : `Click the row that names the columns. A map looks for it among the first ${rows.max_preamble} rows with text; the rows above it, such as the bank's name and the account, are not read.`
              : `${where({ row: draft.headerRow, page: draft.headerPage ?? undefined })} names the columns. Under it, press "Ends the table" on the first ${pdf ? "line" : "row"} that is not a ${spec.rowNoun}, such as ${spec.endExample}, and "Pass over" on any other that is not, such as ${spec.skipExample}${pdf ? ", a balance carried forward or a page footer" : ""}.`}
          </p>
          {headerLine?.below && (
            <label className="check small">
              <input type="checkbox" checked={draft.headerBelow} onChange={(event) => chooseBelow(event.target.checked)} />
              <span>The titles take two lines. With the line below they read: {headerLine.below.join(" · ")}</span>
            </label>
          )}
          {headerNote && <Notice tone="warn">{headerNote}</Notice>}
          {splitting && table?.state === "failed" && <Notice tone="bad">{table.message}</Notice>}
          {splitting && table?.state !== "failed" && <Loading text="Splitting the lines under the header into its columns…" />}
          <div className="table-wrap" style={{ maxHeight: 320, overflowY: "auto", border: "1px solid var(--border)", borderRadius: 8 }}>
            <table className="table" aria-label={`The rows of ${file.name}`}>
              <thead>
                <tr>
                  <th scope="col" className="num sticky-start">
                    {pdf ? "Page · line" : "Row"}
                  </th>
                  {Array.from({ length: width }, (_, index) => (
                    <th key={index} scope="col">
                      {columnName(index, rows.form)}
                    </th>
                  ))}
                  {draft.headerRow !== null && (
                    <th scope="col">
                      <span className="sr-only">Ends the table or passed over</span>
                    </th>
                  )}
                </tr>
              </thead>
              <tbody>
                {rows.rows.map((row, index) => {
                  const picking = draft.headerRow === null && (pdf || index < rows.max_preamble);
                  const below = headerIndex >= 0 && !splitting && index > headerIndex && (endIndex < 0 || index <= endIndex);
                  const ends = index === endIndex;
                  const skipped = below && !ends && passedOver(row, draft.skip);
                  const unread = headerIndex >= 0 && (index < headerIndex || (endIndex >= 0 && index > endIndex) || skipped);
                  return (
                    <Fragment key={`${row.page ?? 0}-${row.row}`}>
                      <tr
                        className={picking ? "pick" : undefined}
                        aria-selected={index === headerIndex}
                        tabIndex={picking ? 0 : undefined}
                        aria-label={picking ? `${where(row)}: use as the header ${pdf ? "line" : "row"}` : undefined}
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
                        style={unread ? { color: "var(--text-3)" } : undefined}
                      >
                        <td className="num mono tiny faint sticky-start" style={{ whiteSpace: "nowrap" }}>
                          {pdf ? `${row.page} · ${row.row}` : row.row}
                        </td>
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
                              ) : skipped ? (
                                <span className="tiny faint">Passed over</span>
                              ) : (
                                <span className="row" style={{ gap: 4, flexWrap: "nowrap", justifyContent: "flex-end" }}>
                                  <button type="button" className="btn ghost sm reveal" onClick={() => passOver(firstText(row))} aria-label={`Pass over lines starting like ${where(row).toLowerCase()}`}>
                                    Pass over
                                  </button>
                                  <button type="button" className="btn ghost sm reveal" onClick={() => change({ end: firstText(row) })} aria-label={`${where(row)} ends the table`}>
                                    Ends the table
                                  </button>
                                </span>
                              ))}
                          </td>
                        )}
                      </tr>
                      {rows.gap_after === row.row && (rows.gap_after_page ?? undefined) === row.page && (
                        <tr>
                          <td colSpan={width + (draft.headerRow !== null ? 2 : 1)} className="tiny faint" style={{ textAlign: "center" }}>
                            {rows.omitted} {pdf ? "lines" : "rows"} not shown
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

      {draft.headerRow !== null && !splitting && (
        <>
          <section className="section" aria-labelledby="map-columns">
            <div className="section-head">
              <h3 id="map-columns" style={{ fontSize: 14 }}>
                2. The column for each field
              </h3>
              {spec.amounts && (
                <div className="segmented" role="group" aria-label={`How the ${spec.document} prints amounts`}>
                  <button
                    type="button"
                    aria-pressed={draft.amounts === "two"}
                    onClick={() => change({ amounts: "two", taxSign: "", ...(spec.markerAlone ? {} : { sides: {} }) })}
                  >
                    {spec.amountsLabels?.[0] ?? "Two columns"}
                  </button>
                  <button type="button" aria-pressed={draft.amounts === "one"} onClick={() => change({ amounts: "one" })}>
                    {spec.amountsLabels?.[1] ?? "One column"}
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
              {pdf && spec.wrapping.some((field) => draft.columns[field]) && (
                <div className="stack" style={{ gap: 6 }}>
                  {spec.wrapping
                    .filter((field) => draft.columns[field])
                    .map((field) => {
                      const label = fieldsFor(draft, spec).find((item) => item.field === field)?.label ?? field;
                      const alone = onlyIn(rows, headerIndex, column(draft.columns[field]), draft.end, draft.skip);
                      return (
                        <label className="check small" key={field}>
                          <input
                            type="checkbox"
                            checked={draft.wraps.includes(field)}
                            onChange={(event) => change({ wraps: event.target.checked ? [...draft.wraps, field] : draft.wraps.filter((item) => item !== field) })}
                          />
                          <span>
                            {label} ({draft.columns[field]}) may wrap onto the line below, as a long description does: such a line joins the one above it.{" "}
                            {alone ? `${alone} ${alone === 1 ? "line" : "lines"} under the header ${alone === 1 ? "has" : "have"} text in this column alone.` : "No line under the header has text in this column alone."}
                          </span>
                        </label>
                      );
                    })}
                </div>
              )}
              {markersApply(draft, spec) && (
                <div className="stack" style={{ gap: 8 }}>
                  <span className="small" style={{ fontWeight: 500 }}>
                    What each mark in {draft.columns[markerField]} means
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
                          {(spec.markerOptions ?? []).map((option) => (
                            <option key={option.value} value={option.value}>
                              {option.label}
                            </option>
                          ))}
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
                    {samples(numberField).length ? `The ${numberField === "amount" ? "amount" : spec.numberLabel} column shows ${samples(numberField).join(" · ")}` : "A number with no commas reads in every style."}
                  </span>
                </div>
                {spec.taxSign && spec.amounts && draft.amounts === "one" && (
                  <div className="field">
                    <label htmlFor="map-tax-sign">A tax row prints the tax as</label>
                    <select id="map-tax-sign" value={draft.taxSign} onChange={(event) => change({ taxSign: event.target.value as MapDraft["taxSign"] })}>
                      <option value="">Choose</option>
                      <option value="minus">A negative amount, such as -6.50</option>
                      <option value="plus">A positive amount, such as 6.50</option>
                    </select>
                    <span className="hint">
                      {samples("amount", 4).length ? `The amount column shows ${samples("amount", 4).join(" · ")}` : "Each tax row pairs with the dividend of the same date, ISIN and currency."}
                    </span>
                  </div>
                )}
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
                  <label htmlFor="map-end">The table ends at a {pdf ? "line" : "row"} starting</label>
                  <input id="map-end" type="text" value={draft.end} onChange={(event) => change({ end: event.target.value })} autoComplete="off" spellCheck={false} placeholder={`Such as ${spec.endExample}`} />
                  <span className="hint">Optional: leave it empty when the lines run to the file&apos;s end.</span>
                </div>
                <div className="field" style={{ gridColumn: "1 / -1" }}>
                  <label htmlFor="map-skip">Lines to pass over, starting</label>
                  <div className="row" style={{ gap: 6, flexWrap: "nowrap" }}>
                    <input
                      id="map-skip"
                      type="text"
                      value={skipText}
                      onChange={(event) => setSkipText(event.target.value)}
                      onKeyDown={(event) => {
                        if (event.key === "Enter") {
                          event.preventDefault();
                          passOver(skipText);
                          setSkipText("");
                        }
                      }}
                      autoComplete="off"
                      spellCheck={false}
                      placeholder={`Such as ${spec.skipPlaceholder}`}
                    />
                    <button
                      type="button"
                      className="btn sm"
                      disabled={!skipText.trim() || draft.skip.length >= MAX_SKIP}
                      onClick={() => {
                        passOver(skipText);
                        setSkipText("");
                      }}
                    >
                      Add
                    </button>
                  </div>
                  <span className="hint">
                    Optional. A line starting with one of these, spaces and capitals aside, is passed over and listed when the map is tried; any other line that does
                    not fit is refused. At most {MAX_SKIP}.
                  </span>
                  {draft.skip.length > 0 && (
                    <ul className="stack" style={{ gap: 4, listStyle: "none", padding: 0, margin: 0 }} aria-label="Lines the map passes over">
                      {draft.skip.map((text) => (
                        <li key={text} className="row small" style={{ gap: 6 }}>
                          <span className="mono">{text}</span>
                          <button type="button" className="btn ghost sm" onClick={() => change({ skip: draft.skip.filter((item) => item !== text) })} aria-label={`Stop passing over lines starting ${text}`}>
                            Remove
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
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
                {spec.rupeesOnly ? (
                  <div className="field">
                    <span className="label">Currency</span>
                    <span className="small muted">Rupees: {spec.rupeesSource ?? "the file"} gives every value in INR.</span>
                  </div>
                ) : mapCurrency(draft, spec) ? (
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
          onRecorded={(stored) => onRecorded(stored, secret())}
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
  const ends = result.end_row ? `, and the table ends at ${place(result.end_page, result.end_row)}` : "";
  if (result.refused) {
    return (
      <Notice tone="bad">
        The header is at {place(result.header_page, result.header_row ?? 0)}
        {ends}, but a line does not fit the map: {result.refused}. Fix the map, pass over that line, or end the table before it if it is not a line.
      </Notice>
    );
  }
  const pages = result.pages ?? [null, null];
  const span = result.rows
    ? pages[0]
      ? ` from ${place(pages[0], result.rows[0])} to ${place(pages[1], result.rows[1])}`
      : ` from rows ${result.rows[0]} to ${result.rows[1]}`
    : "";
  const count = result.count ?? 0;
  const read = `${count} ${spec.noun[count === 1 ? 0 : 1]} read${span}${ends}.`;
  const shown = result.lines ?? [];
  const more = count > shown.length && <span className="tiny faint">The first {shown.length} of {count}, in the file&apos;s order.</span>;
  const skipped = result.skipped ?? [];
  const passed = skipped.length > 0 && (
    <p className="small muted">
      Passed over: {skipped.slice(0, 6).map((item) => `${place(item.page, item.row)} (${item.text.length > 40 ? `${item.text.slice(0, 40)}…` : item.text})`).join("; ")}
      {skipped.length > 6 ? `, and ${skipped.length - 6} more` : ""}.
    </p>
  );
  const label = result.form === "pdf" ? "Page · line" : "Row";
  const at = (item: { page?: number | null; row: number }) => (item.page ? `${item.page} · ${item.row}` : item.row);
  const frame = { maxHeight: 280, overflowY: "auto" as const, border: "1px solid var(--border)", borderRadius: 8 };
  if (spec.kind === APPROVED_KIND) {
    const payments = shown as CheckedPayment[];
    const unchecked = result.names_preparer === false || result.names_source_account === false;
    return (
      <div className="stack" style={{ gap: 10 }}>
        <Notice tone={unchecked ? "warn" : "good"}>
          {read} {result.summary}.
        </Notice>
        {passed}
        <div className="table-wrap" style={frame} role="region" tabIndex={0} aria-label="The approved payments the map reads">
          <table className="table" aria-label="The approved payments the map reads">
            <thead>
              <tr>
                <th scope="col" className="num">
                  {label}
                </th>
                <th scope="col">Payment id</th>
                <th scope="col">Beneficiary</th>
                <th scope="col">Account</th>
                <th scope="col">To be paid</th>
                <th scope="col">Approved by</th>
                <th scope="col" className="num">
                  Amount
                </th>
              </tr>
            </thead>
            <tbody>
              {payments.map((item) => (
                <tr key={`${item.page ?? 0}-${item.row}`}>
                  <td className="num mono tiny faint" style={{ whiteSpace: "nowrap" }}>
                    {at(item)}
                  </td>
                  <td className="mono small" style={{ whiteSpace: "nowrap" }}>
                    {item.payment_id}
                  </td>
                  <td className="small">{item.beneficiary}</td>
                  <td className="mono small" style={{ whiteSpace: "nowrap" }}>
                    {item.account}
                    <span className="faint tiny" style={{ display: "block" }}>
                      {item.bank_code}
                    </span>
                  </td>
                  <td className="mono small" style={{ whiteSpace: "nowrap" }}>
                    {item.pay_from}
                    {item.pay_from !== item.pay_until && (
                      <span className="faint tiny" style={{ display: "block" }}>
                        to {item.pay_until}
                      </span>
                    )}
                  </td>
                  <td className="small" style={{ whiteSpace: "nowrap" }}>
                    {item.approved_by}
                    <span className="faint tiny mono" style={{ display: "block" }}>
                      on {item.approved_on}
                    </span>
                  </td>
                  <td className="num mono small" style={{ whiteSpace: "nowrap" }} title={exactTitle(item.amount, item.currency)}>
                    {money(item.amount, item.currency)}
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
  if (spec.kind === REPORT_KIND) {
    const lines = shown as CheckedBankPayment[];
    return (
      <div className="stack" style={{ gap: 10 }}>
        <Notice tone={result.names_debit_account === false ? "warn" : "good"}>
          {read} {result.summary}.
        </Notice>
        {passed}
        <div className="table-wrap" style={frame} role="region" tabIndex={0} aria-label="The bank's lines the map reads">
          <table className="table" aria-label="The bank's lines the map reads">
            <thead>
              <tr>
                <th scope="col" className="num">
                  {label}
                </th>
                <th scope="col">Date</th>
                <th scope="col">Status</th>
                <th scope="col">Payment id</th>
                <th scope="col">Account</th>
                <th scope="col" className="num">
                  Amount
                </th>
              </tr>
            </thead>
            <tbody>
              {lines.map((item) => (
                <tr key={`${item.page ?? 0}-${item.row}`}>
                  <td className="num mono tiny faint" style={{ whiteSpace: "nowrap" }}>
                    {at(item)}
                  </td>
                  <td className="mono small" style={{ whiteSpace: "nowrap" }}>
                    {item.executed_on}
                  </td>
                  <td className="small">{item.status[0].toUpperCase() + item.status.slice(1)}</td>
                  <td className="mono small">{item.payment_id || <span className="faint">None given</span>}</td>
                  <td className="mono small">
                    {item.account} <span className="faint">{item.bank_code}</span>
                  </td>
                  <td className="num mono small" style={{ whiteSpace: "nowrap" }} title={exactTitle(item.amount, item.currency)}>
                    {money(item.amount, item.currency)}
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
  if (spec.kind === SETTLEMENT_KIND) {
    const lines = shown as CheckedSettlementLine[];
    return (
      <div className="stack" style={{ gap: 10 }}>
        <Notice tone="good">
          {read} {result.summary}.
        </Notice>
        {passed}
        <div className="table-wrap" style={frame} role="region" tabIndex={0} aria-label="The report's lines the map reads">
          <table className="table" aria-label="The report's lines the map reads">
            <thead>
              <tr>
                <th scope="col" className="num">
                  {label}
                </th>
                <th scope="col">Date</th>
                <th scope="col">Type</th>
                <th scope="col">Line id</th>
                <th scope="col">Settlement</th>
                <th scope="col" className="num">
                  Amount
                </th>
                <th scope="col" className="num">
                  Net
                </th>
              </tr>
            </thead>
            <tbody>
              {lines.map((item) => (
                <tr key={`${item.page ?? 0}-${item.row}`}>
                  <td className="num mono tiny faint" style={{ whiteSpace: "nowrap" }}>
                    {at(item)}
                  </td>
                  <td className="mono small" style={{ whiteSpace: "nowrap" }}>
                    {item.created_on}
                  </td>
                  <td className="small">{item.type[0].toUpperCase() + item.type.slice(1)}</td>
                  <td className="mono small" style={{ whiteSpace: "nowrap" }}>
                    {item.entity_id}
                  </td>
                  <td className="mono small" style={{ whiteSpace: "nowrap" }}>
                    {item.settlement_id ? (
                      <>
                        {item.settlement_id}
                        <span className="faint tiny" style={{ display: "block" }}>
                          on {item.settled_on}
                        </span>
                      </>
                    ) : (
                      <span className="faint">Not settled yet</span>
                    )}
                  </td>
                  <td className="num mono small" style={{ whiteSpace: "nowrap" }} title={exactTitle(item.amount, item.currency)}>
                    {money(item.amount, item.currency)}
                  </td>
                  <td className="num mono small" style={{ whiteSpace: "nowrap" }} title={exactTitle(item.net, item.currency)}>
                    {money(item.net, item.currency)}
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
  if (spec.kind === TDS_KIND) {
    const items = shown as CheckedTdsLine[];
    return (
      <div className="stack" style={{ gap: 10 }}>
        <Notice tone="good">
          {read} {result.summary}.
        </Notice>
        {passed}
        <div className="table-wrap" style={frame} role="region" tabIndex={0} aria-label="The lines of tax deducted the map reads">
          <table className="table" aria-label="The lines of tax deducted the map reads">
            <thead>
              <tr>
                <th scope="col" className="num">
                  {label}
                </th>
                <th scope="col">Date</th>
                <th scope="col">Deductor</th>
                <th scope="col">Section</th>
                <th scope="col">Status</th>
                <th scope="col" className="num">
                  Amount paid
                </th>
                <th scope="col" className="num">
                  Tax deducted
                </th>
              </tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={`${item.page ?? 0}-${item.row}`}>
                  <td className="num mono tiny faint" style={{ whiteSpace: "nowrap" }}>
                    {at(item)}
                  </td>
                  <td className="mono small" style={{ whiteSpace: "nowrap" }}>
                    {item.transaction_date}
                  </td>
                  <td className="small">
                    {item.deductor}
                    <span className="mono tiny faint" style={{ display: "block" }}>
                      {item.tan}
                    </span>
                  </td>
                  <td className="mono small" style={{ whiteSpace: "nowrap" }}>
                    {item.section}
                    {item.kind && (
                      <span className="faint tiny" style={{ display: "block", fontFamily: "inherit" }}>
                        {item.kind === "interest" ? "Interest" : "Dividend"}
                      </span>
                    )}
                  </td>
                  <td className="mono small">{item.booking_status || <span className="faint">None given</span>}</td>
                  <td className="num mono small" style={{ whiteSpace: "nowrap" }} title={exactTitle(item.amount_paid, "INR")}>
                    {money(item.amount_paid, "INR")}
                  </td>
                  <td className="num mono small" style={{ whiteSpace: "nowrap" }} title={exactTitle(item.tax_deducted, "INR")}>
                    {money(item.tax_deducted, "INR")}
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
  if (spec.kind === AIS_KIND) {
    const sales = shown as CheckedAisSale[];
    return (
      <div className="stack" style={{ gap: 10 }}>
        <Notice tone="good">
          {read} {result.summary}.
        </Notice>
        {passed}
        <div className="table-wrap" style={frame} role="region" tabIndex={0} aria-label="The AIS's sales the map reads">
          <table className="table" aria-label="The AIS's sales the map reads">
            <thead>
              <tr>
                <th scope="col" className="num">
                  {label}
                </th>
                <th scope="col">Date</th>
                <th scope="col">ISIN</th>
                <th scope="col">Security</th>
                <th scope="col" className="num">
                  Quantity
                </th>
                <th scope="col" className="num">
                  Sale value
                </th>
              </tr>
            </thead>
            <tbody>
              {sales.map((item) => (
                <tr key={`${item.page ?? 0}-${item.row}`}>
                  <td className="num mono tiny faint" style={{ whiteSpace: "nowrap" }}>
                    {at(item)}
                  </td>
                  <td className="mono small" style={{ whiteSpace: "nowrap" }}>
                    {item.sold_on}
                  </td>
                  <td className="mono small" style={{ whiteSpace: "nowrap" }}>
                    {item.isin}
                  </td>
                  <td className="small">
                    {item.security || <span className="faint">No name given</span>}
                    {item.fund_units && (
                      <span className="faint tiny" style={{ display: "block" }}>
                        A mutual fund&apos;s units
                      </span>
                    )}
                  </td>
                  <td className="num mono small" style={{ whiteSpace: "nowrap" }}>
                    {item.quantity}
                  </td>
                  <td className="num mono small" style={{ whiteSpace: "nowrap" }} title={exactTitle(item.sale_consideration, "INR")}>
                    {money(item.sale_consideration, "INR")}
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
  if (spec.kind === DIVIDEND_KIND) {
    const dividends = shown as CheckedDividend[];
    return (
      <div className="stack" style={{ gap: 10 }}>
        <Notice tone="good">
          {read} {result.summary}.
        </Notice>
        {passed}
        <div className="table-wrap" style={frame} role="region" tabIndex={0} aria-label="The dividends the map reads">
          <table className="table" aria-label="The dividends the map reads">
            <thead>
              <tr>
                <th scope="col" className="num">
                  {label}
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
                <tr key={`${item.page ?? 0}-${item.row}`}>
                  <td className="num mono tiny faint" style={{ whiteSpace: "nowrap" }}>
                    {at(item)}
                  </td>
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
      {passed}
      <div className="table-wrap" style={frame} role="region" tabIndex={0} aria-label="The lines the map reads">
        <table className="table" aria-label="The lines the map reads">
          <thead>
            <tr>
              <th scope="col" className="num">
                {label}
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
              <tr key={`${line.page ?? 0}-${line.row}`}>
                <td className="num mono tiny faint" style={{ whiteSpace: "nowrap" }}>
                  {at(line)}
                </td>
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
        {touched && !compared && (
          <span className="field-error">
            Tick this once you have compared the {spec.noun[1]} with the {spec.document}.
          </span>
        )}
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
