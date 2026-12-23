"use client";

import { Check, Loader2, MapPin, Plus, Trash2, Undo2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { api, problemText, type Reading, type ReadingPage } from "@/lib/api";
import { CA_REFERENCE } from "@/lib/maps";
import {
  applyCorrection,
  changed,
  drafts,
  nextWord,
  placeWords,
  refusalPlace,
  removeCorrection,
  shownLine,
  stripOf,
  toCheck,
  toSave,
  undoCorrection,
  type Draft,
  type Shown,
} from "@/lib/scans";
import Drawer from "../common/Drawer";
import { ErrorState, Loading, Notice } from "../common/ui";

type Load = { state: "loading" } | { state: "ok"; value: Reading } | { state: "failed"; message: string };
type Picked = { page: number; line: number; places: number[] };
type Row = { line: number; words: Shown[] };

const SIZE = 12; // the words' size in pixels, as placeWords measures them
const ROW = 24; // one row of words under a strip

const SAID: Record<Shown["state"], (word: Shown) => string> = {
  read: (word) => `OCR ${word.confidence}% sure`,
  unsure: (word) => `OCR only ${word.confidence}% sure`,
  corrected: (word) => `corrected; OCR read ${word.read}`,
  pending: (word) => `correction not saved yet; OCR read ${word.read}`,
  dropping: () => "to be dropped once saved",
  restoring: () => "correction taken back; OCR's words return once saved",
};

// A CA checks a scan's reading against the scan: each line of the page, as scanned, above the words OCR read
// in it, each word under its own box. A word picked is corrected, joined with the next or dropped; nothing
// reaches the case until the CA saves with their reference, and the service checks every correction again.
export default function ReadingPanel({
  open,
  caseId,
  sha,
  name,
  refusal,
  again,
  onClose,
  onSaved,
}: {
  open: boolean;
  caseId: string;
  sha: string; // the scan's SHA-256, which names its reading
  name: string;
  refusal: string; // the service's words for the upload it refused, or ""
  again: boolean; // saving sends the refused file again
  onClose: () => void;
  onSaved: (reading: Reading) => void;
}) {
  const [load, setLoad] = useState<Load>({ state: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [page, setPage] = useState(1);
  const [all, setAll] = useState(false);
  const [list, setList] = useState<Draft[]>([]);
  const [picked, setPicked] = useState<Picked | null>(null);
  const [text, setText] = useState("");
  const [hover, setHover] = useState("");
  const [flash, setFlash] = useState("");
  const [reference, setReference] = useState("");
  const [touched, setTouched] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [width, setWidth] = useState(0);
  const area = useRef<HTMLDivElement>(null);
  const named = refusalPlace(refusal);

  useEffect(() => {
    if (!open || !sha) return;
    const controller = new AbortController();
    setLoad({ state: "loading" });
    setPicked(null);
    setSaveError("");
    api.getReading(caseId, sha, controller.signal).then(
      (value) => {
        setLoad({ state: "ok", value });
        setList(drafts(value));
        const place = refusalPlace(refusal);
        setPage(place && place.page <= value.pages.length ? place.page : 1);
        setAll(false);
      },
      (problem) => {
        if (!controller.signal.aborted) setLoad({ state: "failed", message: problemText(problem, "The reading could not be loaded.") });
      },
    );
    return () => controller.abort();
  }, [open, caseId, sha, refusal, attempt]);

  useEffect(() => {
    const element = area.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    observer.observe(element);
    return () => observer.disconnect();
  }, [load.state, open]);

  useEffect(() => {
    if (!flash) return;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    document.getElementById(`reading-line-${flash}`)?.scrollIntoView({ block: "center", behavior: still ? "auto" : "smooth" });
    const timer = window.setTimeout(() => setFlash(""), 1600);
    return () => window.clearTimeout(timer);
  }, [flash]);

  const reading = load.state === "ok" ? load.value : null;
  const pages: Row[][] = useMemo(
    () => (reading ? reading.pages.map((sheet) => sheet.lines.map((row) => ({ line: row.line, words: shownLine(row.words, sheet.page, reading, list) }))) : []),
    [reading, list],
  );
  const isNamed = (pageNumber: number, line: number) => named?.page === pageNumber && named.line === line;
  const checking = (pageNumber: number) => pages[pageNumber - 1]?.filter((row) => toCheck(row.words) || isNamed(pageNumber, row.line)) ?? [];
  const sheet: ReadingPage | undefined = reading?.pages[page - 1];
  const rows = all ? (pages[page - 1] ?? []) : checking(page);
  const unsureLines = pages.reduce((sum, sheetRows) => sum + sheetRows.filter((row) => row.words.some((word) => word.state === "unsure")).length, 0);
  const dirty = reading ? changed(list, reading) : false;
  const fresh = list.filter((item) => !item.saved).length;
  const takenBack = reading ? reading.corrections.filter((item) => !list.some((kept) => kept.saved && kept.page === item.page && kept.words[0] === item.words[0])) : [];
  const referenceProblem = fresh && !CA_REFERENCE.test(reference.trim()) ? "Letters, digits, dot, dash or underscore, up to 32: a reference, never a name." : "";
  const dpi = typeof window !== "undefined" && window.devicePixelRatio > 1.25 ? 200 : 150;

  function wordsOf(target: Picked): Shown[] {
    const row = pages[target.page - 1]?.find((item) => item.line === target.line);
    return row ? row.words.filter((word) => word.places.some((place) => target.places.includes(place))) : [];
  }

  function lineOf(item: { page: number; words: number[] }): number | null {
    return pages[item.page - 1]?.find((row) => row.words.some((word) => word.places.includes(item.words[0])))?.line ?? null;
  }

  function pick(pageNumber: number, line: number, word: Shown) {
    setPicked({ page: pageNumber, line, places: word.places });
    setText(word.state === "dropping" ? word.read : word.text);
  }

  function refocus(target: Picked) {
    window.setTimeout(() => document.querySelector<HTMLElement>(`[data-word="${target.page}-${target.line}-${target.places[0]}"]`)?.focus(), 0);
  }

  function done(target: Picked) {
    setPicked(null);
    refocus(target);
  }

  function correct(event: FormEvent) {
    event.preventDefault();
    if (!picked) return;
    const words = wordsOf(picked);
    const value = text.trim();
    if (!value) return drop();
    const read = words.map((word) => word.read).join(" ");
    const unchanged = words.length === 1 ? value === words[0].text && words[0].state !== "restoring" : words.every((word) => word.state === "read" || word.state === "unsure") && value === read;
    if (!unchanged) setList((current) => applyCorrection(current, { page: picked.page, words: picked.places, text: value, by: "", read, saved: false }));
    done(picked);
  }

  function drop() {
    if (!picked) return;
    const read = wordsOf(picked).map((word) => word.read).join(" ");
    setList((current) => applyCorrection(current, { page: picked.page, words: picked.places, text: "", by: "", read, saved: false }));
    done(picked);
  }

  function undo() {
    if (!picked || !reading) return;
    setList((current) => undoCorrection(current, reading, picked.page, picked.places));
    done(picked);
  }

  function takeBack() {
    if (!picked) return;
    setList((current) => removeCorrection(current, picked.page, picked.places[0]));
    done(picked);
  }

  function extend() {
    if (!picked) return;
    const row = pages[picked.page - 1]?.find((item) => item.line === picked.line);
    const next = row ? nextWord(row.words, picked.places) : null;
    if (!next) return;
    setPicked({ ...picked, places: [...picked.places, ...next.places] });
    setText((value) => `${value} ${next.state === "dropping" ? next.read : next.text}`);
  }

  function show(target: { page: number; line: number }) {
    setPage(target.page);
    setFlash(`${target.page}-${target.line}`);
  }

  async function save() {
    setTouched(true);
    if (!reading || referenceProblem || !dirty) return;
    setSaving(true);
    setSaveError("");
    try {
      const value = await api.putCorrections(caseId, sha, toSave(list, reference.trim()));
      setLoad({ state: "ok", value });
      setList(drafts(value));
      setPicked(null);
      onSaved(value);
    } catch (problem) {
      setSaveError(problemText(problem, "The corrections were not saved."));
    } finally {
      setSaving(false);
    }
  }

  function moveAlong(event: KeyboardEvent<HTMLButtonElement>) {
    if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
    const buttons = Array.from(event.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>("button") ?? []);
    const next = buttons[buttons.indexOf(event.currentTarget) + (event.key === "ArrowRight" ? 1 : -1)];
    if (next) {
      event.preventDefault();
      next.focus();
    }
  }

  const title = "Check the scan's reading";
  const subtitle = <span className="mono small faint">{name}</span>;
  if (load.state === "loading") {
    return (
      <Drawer open={open} onClose={onClose} title={title} subtitle={subtitle} label="Check a scan's reading" wide>
        <Loading text="Loading the reading…" />
      </Drawer>
    );
  }
  if (load.state === "failed" || !reading || !sheet) {
    return (
      <Drawer open={open} onClose={onClose} title={title} subtitle={subtitle} label="Check a scan's reading" wide>
        <ErrorState title="The reading cannot be shown" message={load.state === "failed" ? load.message : "The reading has no pages."} onRetry={() => setAttempt((count) => count + 1)} />
      </Drawer>
    );
  }

  const refused = refusal.replace(/\s*It is a scan, read by OCR:[\s\S]*$/, "");
  const footer = (
    <div className="reading-foot">
      <div className="field">
        <label htmlFor="reading-reference">CA reference</label>
        <input
          id="reading-reference"
          type="text"
          value={reference}
          onChange={(event) => setReference(event.target.value)}
          aria-invalid={touched && Boolean(referenceProblem)}
          aria-describedby="reading-reference-hint"
          autoComplete="off"
          spellCheck={false}
        />
        {touched && referenceProblem ? (
          <span id="reading-reference-hint" className="field-error">
            {referenceProblem}
          </span>
        ) : (
          <span id="reading-reference-hint" className="hint">
            Kept with each new correction. A membership number or the firm&apos;s reference, never a name.
          </span>
        )}
      </div>
      <div className="stack" style={{ gap: 6, alignItems: "flex-end" }}>
        <span className="tiny faint" aria-live="polite">
          {dirty ? [fresh && `${fresh} not saved yet`, takenBack.length && `${takenBack.length} taken back`].filter(Boolean).join(", ") : "No changes to save"}
        </span>
        <button type="button" className="btn primary" onClick={() => void save()} disabled={!dirty || saving}>
          {saving ? <Loader2 size={14} className="spin" aria-hidden="true" /> : <Check size={14} aria-hidden="true" />}
          {again ? "Save and add the scan again" : "Save corrections"}
        </button>
      </div>
      {saveError && (
        <div style={{ flexBasis: "100%" }}>
          <Notice tone="bad">{saveError}</Notice>
        </div>
      )}
    </div>
  );

  return (
    <Drawer open={open} onClose={onClose} title={title} subtitle={subtitle} label="Check a scan's reading" footer={footer} wide>
      {refused && (
        <Notice tone="warn">
          <span className="stack" style={{ gap: 8 }}>
            <span>The upload was refused: {refused}</span>
            {named && named.page <= reading.pages.length && (
              <span>
                <button type="button" className="btn sm" onClick={() => show(named)}>
                  <MapPin size={14} aria-hidden="true" /> Show page {named.page}, line {named.line}
                </button>
              </span>
            )}
          </span>
        </Notice>
      )}
      <p className="muted reading-lede">
        Each line of the scan sits above the words OCR read in it. Pick a misread word to correct it. {lede(reading, unsureLines)}
      </p>
      {!reading.pictures && (
        <Notice tone="info">The case keeps this reading without the scan, so its lines are not shown here. Upload the scan to see them above its words.</Notice>
      )}
      <div className="spread">
        {reading.pages.length > 1 &&
          (reading.pages.length <= 8 ? (
            <div className="segmented" role="group" aria-label="Page">
              {reading.pages.map((item) => (
                <button key={item.page} type="button" aria-pressed={item.page === page} onClick={() => setPage(item.page)}>
                  Page {item.page}
                </button>
              ))}
            </div>
          ) : (
            <select aria-label="Page" value={page} onChange={(event) => setPage(Number(event.target.value))} style={{ width: "auto" }}>
              {reading.pages.map((item) => (
                <option key={item.page} value={item.page}>
                  Page {item.page} ({checking(item.page).length} to check)
                </option>
              ))}
            </select>
          ))}
        <div className="segmented" role="group" aria-label="Lines shown">
          <button type="button" aria-pressed={!all} onClick={() => setAll(false)}>
            Lines to check ({checking(page).length})
          </button>
          <button type="button" aria-pressed={all} onClick={() => setAll(true)}>
            All lines ({pages[page - 1]?.length ?? 0})
          </button>
        </div>
      </div>
      <ul className="reading-key" aria-label="What the marks mean">
        <li data-state="unsure">Unsure, under {reading.low}%</li>
        <li data-state="corrected">Corrected</li>
        <li data-state="pending">Not saved yet</li>
      </ul>

      <div className="reading-lines">
        <div ref={area} className="reading-lines-inner">
          {(pages[page - 1]?.length ?? 0) === 0 ? (
            <div className="state">
              <h3>OCR found no words on page {page}</h3>
              <p>If the scan shows words there, it may be too faint or blurred to read: a sharper scan of the page reads better.</p>
            </div>
          ) : rows.length === 0 ? (
            <div className="state">
              <h3>Nothing on page {page} to check</h3>
              <p>OCR was sure of every word on this page, and none is corrected.</p>
              <button type="button" className="btn sm" onClick={() => setAll(true)}>
                Show all lines
              </button>
            </div>
          ) : (
            rows.map((row) => {
              const key = `${page}-${row.line}`;
              const fit = width ? placeWords(row.words, sheet.width, width, SIZE) : null;
              const here = picked?.page === page && picked.line === row.line ? picked : null;
              const unsure = row.words.filter((word) => word.state === "unsure").length;
              const strip = stripOf(row.words, sheet.height);
              return (
                <div key={key} id={`reading-line-${key}`} className="reading-line" data-flash={flash === key}>
                  <div className="reading-line-head">
                    <span>Line {row.line}</span>
                    <span>
                      {isNamed(page, row.line) ? "Named in the refusal" : ""}
                      {isNamed(page, row.line) && unsure ? "; " : ""}
                      {unsure ? `${unsure === 1 ? "one word" : `${unsure} words`} OCR was unsure of` : ""}
                    </span>
                  </div>
                  {reading.pictures && (
                    <div className="scan-strip" style={{ aspectRatio: `${sheet.width} / ${strip.height}` }} role="img" aria-label={`Line ${row.line} of page ${page}, as scanned`}>
                      <img src={api.readingPageUrl(caseId, sha, page, dpi)} alt="" draggable={false} decoding="async" style={{ top: `${(-strip.top / strip.height) * 100}%` }} />
                      {row.words.map((word) => {
                        const id = `${key}-${word.places[0]}`;
                        return (
                          <span
                            key={id}
                            className="scan-box"
                            data-state={word.state}
                            data-picked={Boolean(here && word.places.some((place) => here.places.includes(place)))}
                            data-hover={hover === id}
                            aria-hidden="true"
                            onClick={() => pick(page, row.line, word)}
                            style={{
                              left: `${(word.box[0] / sheet.width) * 100}%`,
                              top: `${((word.box[1] - strip.top) / strip.height) * 100}%`,
                              width: `${((word.box[2] - word.box[0]) / sheet.width) * 100}%`,
                              height: `${((word.box[3] - word.box[1]) / strip.height) * 100}%`,
                            }}
                          />
                        );
                      })}
                    </div>
                  )}
                  <div className="reading-words" role="group" aria-label={`Line ${row.line}, as OCR read it`} style={{ height: (fit?.rows ?? 1) * ROW }}>
                    {row.words.map((word, index) => {
                      const id = `${key}-${word.places[0]}`;
                      const spot = fit?.placed[index];
                      const chosen = Boolean(here && word.places.some((place) => here.places.includes(place)));
                      const said = SAID[word.state](word);
                      return (
                        <button
                          key={id}
                          type="button"
                          className="reading-word"
                          data-word={id}
                          data-state={word.state}
                          aria-pressed={chosen}
                          aria-label={`${word.text}: ${said}`}
                          title={said}
                          tabIndex={chosen || (!here && index === 0) ? 0 : -1}
                          onClick={() => pick(page, row.line, word)}
                          onKeyDown={moveAlong}
                          onMouseEnter={() => setHover(id)}
                          onMouseLeave={() => setHover("")}
                          onFocus={() => setHover(id)}
                          onBlur={() => setHover("")}
                          style={spot ? { left: spot.left, top: spot.row * ROW, width: spot.wide } : { visibility: "hidden" }}
                        >
                          {word.text}
                        </button>
                      );
                    })}
                  </div>
                  {here && (
                    <Editor
                      key={here.places.join()}
                      words={wordsOf(here)}
                      text={text}
                      onText={setText}
                      canJoin={Boolean(nextWord(row.words, here.places))}
                      onCorrect={correct}
                      onDrop={drop}
                      onJoin={extend}
                      onUndo={undo}
                      onTakeBack={takeBack}
                      onCancel={() => done(here)}
                    />
                  )}
                </div>
              );
            })
          )}
        </div>
      </div>

      <section aria-labelledby="reading-corrections" className="stack" style={{ gap: 8 }}>
        <h3 id="reading-corrections" style={{ fontSize: 14 }}>
          Corrections ({list.length})
        </h3>
        {list.length === 0 && takenBack.length === 0 ? (
          <p className="small faint">None yet. A correction you make shows here until it is saved with your reference.</p>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Where</th>
                  <th>OCR read</th>
                  <th>Corrected to</th>
                  <th>By</th>
                  <th>
                    <span className="sr-only">Change</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {[...list.map((item) => ({ item, back: false })), ...takenBack.map((item) => ({ item: { ...item, saved: true }, back: true }))].map(({ item, back }) => {
                  const line = lineOf(item);
                  return (
                    <tr key={`${item.page}-${item.words[0]}-${back}`}>
                      <td style={{ whiteSpace: "nowrap" }}>
                        <button type="button" className="link-button" onClick={() => line !== null && show({ page: item.page, line })} disabled={line === null}>
                          Page {item.page}
                          {line !== null ? `, line ${line}` : ""}
                        </button>
                      </td>
                      <td className="mono wrap-anywhere">{item.read}</td>
                      <td className="mono wrap-anywhere">{back ? <s>{item.text || "dropped"}</s> : item.text || <span className="faint">dropped</span>}</td>
                      <td>{back ? <span className="waiting">taken back, not saved yet</span> : item.saved ? item.by : <span className="waiting">not saved yet</span>}</td>
                      <td className="actions">
                        <button
                          type="button"
                          className="btn ghost sm"
                          onClick={() => setList((current) => (item.saved && !back ? removeCorrection(current, item.page, item.words[0]) : undoCorrection(current, reading, item.page, item.words)))}
                        >
                          {back ? "Keep it" : item.saved ? "Take back" : "Undo"}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </Drawer>
  );
}

// What OCR made of the scan, in one sentence.
function lede(reading: Reading, unsureLines: number): string {
  const by = reading.engine.ocr ? ` (${reading.engine.ocr})` : "";
  const pages = reading.pages.length === 1 ? "one page" : `${reading.pages.length} pages`;
  if (reading.words === 0) return `OCR${by} found no words on its ${pages}.`;
  const read = `OCR${by} read ${reading.words.toLocaleString("en-IN")} ${reading.words === 1 ? "word" : "words"} on ${pages}`;
  if (unsureLines === 0) return `${read}, and was sure of every word not yet corrected.`;
  return `${read}, and was unsure of words in ${unsureLines === 1 ? "one line" : `${unsureLines} lines`}.`;
}

// The picked words: what OCR read there, and the CA's correction of them.
function Editor({
  words,
  text,
  onText,
  canJoin,
  onCorrect,
  onDrop,
  onJoin,
  onUndo,
  onTakeBack,
  onCancel,
}: {
  words: Shown[];
  text: string;
  onText: (value: string) => void;
  canJoin: boolean;
  onCorrect: (event: FormEvent) => void;
  onDrop: () => void;
  onJoin: () => void;
  onUndo: () => void;
  onTakeBack: () => void;
  onCancel: () => void;
}) {
  const read = words.map((word) => word.read).join(" ");
  const sure = words.filter((word) => word.state === "read" || word.state === "unsure").map((word) => `${word.confidence}%`);
  const savedOne = words.length === 1 && words[0].state === "corrected";
  const draftOne = words.length === 1 && (words[0].state === "pending" || words[0].state === "dropping" || words[0].state === "restoring");
  const many = words.length > 1;
  return (
    <form
      className="reading-editor"
      onSubmit={onCorrect}
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.preventDefault(); // closes the editor, not the panel
          onCancel();
        }
      }}
      aria-label="Correct the picked words"
    >
      <p className="small">
        OCR read <code className="reading-read">{read}</code>
        {sure.length > 0 && <span className="faint"> ({many ? `${words.length} words, ` : ""}sure {sure.join(" and ")})</span>}
      </p>
      <div className="row">
        <label className="sr-only" htmlFor="reading-text">
          The words as the scan shows them
        </label>
        <input id="reading-text" type="text" className="reading-input" value={text} onChange={(event) => onText(event.target.value)} maxLength={200} autoComplete="off" spellCheck={false} autoFocus />
        <button type="submit" className="btn sm primary">
          <Check size={14} aria-hidden="true" /> Correct
        </button>
        <button type="button" className="btn sm" onClick={onJoin} disabled={!canJoin} title={canJoin ? undefined : "The next word on this line is not the next one OCR read"}>
          <Plus size={14} aria-hidden="true" /> Take in the next word
        </button>
        <button type="button" className="btn sm danger" onClick={onDrop}>
          <Trash2 size={14} aria-hidden="true" /> Drop {many ? "these words" : "this word"}
        </button>
        {savedOne && (
          <button type="button" className="btn sm" onClick={onTakeBack}>
            <Undo2 size={14} aria-hidden="true" /> Take back the correction
          </button>
        )}
        {draftOne && (
          <button type="button" className="btn sm" onClick={onUndo}>
            <Undo2 size={14} aria-hidden="true" /> Undo
          </button>
        )}
        <button type="button" className="btn sm ghost" onClick={onCancel}>
          Cancel
        </button>
      </div>
      <p className="hint">Type the words as the scan shows them. Taking in the next word joins words OCR split, such as an amount read as two.</p>
    </form>
  );
}
