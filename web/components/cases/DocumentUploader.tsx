"use client";

import { AlertCircle, CheckCircle2, FileJson, FileText, Loader2, Lock, ScanText, TableProperties, Trash2, Upload, X } from "lucide-react";
import { useRef, useState } from "react";
import { api, ApiError, problemText, type CaseRecord, type StoredMap, type Workflow } from "@/lib/api";
import { fileSize } from "@/lib/format";
import { KINDS, teachableKinds } from "@/lib/maps";
import { scanRefusal, sha256Hex } from "@/lib/scans";
import { refusalKind } from "@/lib/uploads";
import MapBuilder from "../maps/MapBuilder";
import { useShell } from "../shell/AppShell";
import { Notice } from "../common/ui";
import ReadingPanel from "./ReadingPanel";

type Item = {
  key: string;
  file: File;
  state: "queued" | "uploading" | "added" | "refused" | "locked";
  progress: number;
  message: string;
  teach: string[]; // the kinds of map a CA of the firm could teach, when no reader knows its layout
  sha: string | null; // the file's SHA-256, once known: a scan's reading is kept by it
  scan: "check" | "unread" | null; // a scan the service read by OCR, or one it cannot read on this computer
};

// A file a CA is teaching ArthTrace to read, and the kind of document the CA says it is.
type Teaching = { item: Item; kind: string };

// A scan's reading open for a CA to check: for a file just refused, saving sends it again.
type Checking = { sha: string; name: string; refusal: string; item: Item | null };

// One request per file, so one refused file never hides the ones the service accepted. The service decides
// what it reads; its words for a refusal are shown as they are.
export default function DocumentUploader({
  kase,
  workflow,
  onChange,
}: {
  kase: CaseRecord;
  workflow: Workflow;
  onChange: (kase: CaseRecord) => void;
}) {
  const [items, setItems] = useState<Item[]>([]);
  const [over, setOver] = useState(false);
  const [passwords, setPasswords] = useState<Record<string, string>>({});
  const [removing, setRemoving] = useState<string | null>(null);
  const [removeError, setRemoveError] = useState("");
  const [teaching, setTeaching] = useState<Teaching | null>(null);
  const [checking, setChecking] = useState<Checking | null>(null);
  const readingPicker = useRef<HTMLInputElement>(null);
  const readingFor = useRef<Item | null>(null);
  const { toast } = useShell();
  const queue = useRef<Item[]>([]);
  const running = useRef(false);
  const picker = useRef<HTMLInputElement>(null);
  const counter = useRef(0);

  function commit() {
    setItems([...queue.current]);
  }

  function update(key: string, change: Partial<Item>) {
    queue.current = queue.current.map((item) => (item.key === key ? { ...item, ...change } : item));
    commit();
  }

  async function send(item: Item, password?: string) {
    update(item.key, { state: "uploading", progress: 0, message: "", teach: [], scan: null });
    try {
      const result = await api.uploadDocument(kase.id, item.file, { password, onProgress: (progress) => update(item.key, { progress }) });
      const kept = result.added.find((stored) => stored.unlocked_from) ? "Unlocked and added; the password was used once and not kept." : "Added to the case.";
      update(item.key, { state: "added", progress: 1, message: kept, sha: result.added[0]?.sha256 ?? null });
      onChange(await api.getCase(kase.id));
    } catch (problem) {
      const message = problemText(problem, "The file was not added.");
      const status = problem instanceof ApiError ? problem.status : 0;
      const teach = teachableKinds(workflow, item.file.name, status, message);
      const scan = status === 422 ? scanRefusal(message) : null;
      update(item.key, { state: refusalKind(status, message, item.file.name), progress: 0, message, teach, scan });
      if (scan) {
        try {
          update(item.key, { sha: await sha256Hex(item.file) });
          onChange(await api.getCase(kase.id)); // the case now keeps the scan's reading
        } catch {
          // the refusal stands as shown; the reading can be opened once the case is read again
        }
      }
    }
  }

  async function drain() {
    if (running.current) return;
    running.current = true;
    try {
      for (;;) {
        const next = queue.current.find((item) => item.state === "queued");
        if (!next) break;
        await send(next);
      }
    } finally {
      running.current = false;
    }
  }

  function add(files: FileList | File[]) {
    const fresh = Array.from(files).map((file) => {
      counter.current += 1;
      return { key: `${counter.current}-${file.name}`, file, state: "queued" as const, progress: 0, message: "", teach: [], sha: null, scan: null };
    });
    if (!fresh.length) return;
    queue.current = [...queue.current, ...fresh];
    commit();
    void drain();
  }

  async function unlock(item: Item) {
    const password = passwords[item.key] ?? "";
    setPasswords((all) => ({ ...all, [item.key]: "" })); // cleared at once: used for this one attempt only
    if (!password) return;
    await send(item, password);
  }

  function dismiss(key: string) {
    queue.current = queue.current.filter((item) => item.key !== key);
    setPasswords((all) => {
      const { [key]: _gone, ...rest } = all;
      return rest;
    });
    commit();
  }

  async function remove(name: string) {
    setRemoving(name);
    setRemoveError("");
    try {
      onChange(await api.removeDocument(kase.id, name));
    } catch (problem) {
      setRemoveError(problemText(problem, `${name} was not removed.`));
    } finally {
      setRemoving(null);
    }
  }

  // The CA confirmed a map of the file's layout: the file is sent again, and the service reads it with the map. A
  // password-protected PDF goes with the password the CA gave the panel, for this one upload.
  function recorded(map: StoredMap, password: string) {
    const item = teaching?.item;
    setTeaching(null);
    toast("good", `Map ${map.id} version ${map.version} is recorded for ${kase.firm_ref}. Adding ${item?.file.name ?? "the file"} again.`);
    if (item) void send(item, password || undefined);
  }

  // The CA saved corrections to a scan's reading: a scan just refused is sent again and read through them.
  async function corrected() {
    const open = checking;
    setChecking(null);
    const item = open?.item && queue.current.find((entry) => entry.key === open.item?.key && entry.state === "refused");
    if (item) {
      toast("good", `Corrections saved. Adding ${item.file.name} again.`);
      void send(item);
      return;
    }
    toast("good", "Corrections saved. The case's next run reads the scan with them.");
    try {
      onChange(await api.getCase(kase.id));
    } catch {
      // the case is read again on its next change
    }
  }

  // A reading made with arth ocr on another computer, for a scan this one cannot read: kept, then the scan
  // is sent again.
  async function giveReading(file: File) {
    const item = readingFor.current;
    readingFor.current = null;
    if (!item) return;
    try {
      const reading = await api.putReading(kase.id, file);
      if (item.sha && reading.sha256 !== item.sha) {
        toast("bad", `${file.name} is the reading of another file, not of ${item.file.name}. It is kept with the case, and ${item.file.name} was not sent again.`);
        return;
      }
      toast("good", `The reading is kept with the case. Adding ${item.file.name} again.`);
      void send(item);
    } catch (problem) {
      toast("bad", problemText(problem, `${file.name} was not kept.`));
    }
  }

  const busy = items.some((item) => item.state === "uploading" || item.state === "queued");
  const readingOf = (sha: string | null) => (sha ? kase.readings?.[sha] : undefined);

  return (
    <div className="stack">
      <p className="muted">
        This workflow reads {workflow.reads}. The service checks every file as a run would, and a file it does not read is refused with its
        reason.
      </p>
      <div
        className="dropzone"
        data-over={over}
        onDragOver={(event) => {
          event.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(event) => {
          event.preventDefault();
          setOver(false);
          add(event.dataTransfer.files);
        }}
      >
        <Upload size={20} aria-hidden="true" className="faint" />
        <p>
          Drop source files here, or{" "}
          <button type="button" className="btn sm" onClick={() => picker.current?.click()}>
            browse files
          </button>
        </p>
        <p className="hint">Several files at once are fine; each is sent and checked on its own.</p>
        <input
          ref={picker}
          id="documents"
          type="file"
          multiple
          className="sr-only"
          aria-label="Choose source files"
          onChange={(event) => {
            if (event.target.files) add(event.target.files);
            event.target.value = "";
          }}
        />
      </div>

      {items.length > 0 && (
        <ul className="files" aria-label="Uploads" aria-live="polite">
          {items.map((item) => (
            <li key={item.key}>
              {item.state === "added" ? (
                <CheckCircle2 size={16} aria-hidden="true" style={{ color: "var(--good)" }} />
              ) : item.state === "refused" ? (
                <AlertCircle size={16} aria-hidden="true" style={{ color: "var(--bad)" }} />
              ) : item.state === "locked" ? (
                <Lock size={16} aria-hidden="true" style={{ color: "var(--warn)" }} />
              ) : item.state === "uploading" ? (
                <Loader2 size={16} aria-hidden="true" className="spin" />
              ) : (
                <FileText size={16} aria-hidden="true" className="faint" />
              )}
              <div className="stack" style={{ gap: 4 }}>
                <span className="spread">
                  <span className="name">{item.file.name}</span>
                  <span className="tiny faint">{fileSize(item.file.size)}</span>
                </span>
                {item.state === "uploading" && (
                  <div className="progress" role="progressbar" aria-label={`Uploading ${item.file.name}`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(item.progress * 100)}>
                    <span style={{ width: `${Math.max(4, item.progress * 100)}%` }} />
                  </div>
                )}
                {item.state === "queued" && <span className="tiny faint">Waiting to upload</span>}
                {item.state === "added" && <span className="tiny" style={{ color: "var(--good)" }}>{item.message}</span>}
                {item.state === "refused" && (
                  <span className="small" style={{ color: "var(--bad)" }}>
                    Refused: {item.message}
                  </span>
                )}
                {(item.state === "added" || item.state === "refused") && item.sha && readingOf(item.sha) && (
                  <span className="row" style={{ gap: 8 }}>
                    <button type="button" className="btn sm" onClick={() => item.sha && setChecking({ sha: item.sha, name: item.file.name, refusal: item.state === "refused" ? item.message : "", item })}>
                      <ScanText size={14} aria-hidden="true" /> Check the scan&apos;s reading
                    </button>
                    <span className="tiny faint">{scanNote(readingOf(item.sha))}</span>
                  </span>
                )}
                {item.state === "refused" && item.scan === "unread" && (
                  <span className="row" style={{ gap: 8 }}>
                    <button
                      type="button"
                      className="btn sm"
                      onClick={() => {
                        readingFor.current = item;
                        readingPicker.current?.click();
                      }}
                    >
                      <FileJson size={14} aria-hidden="true" /> Upload its reading
                    </button>
                    <span className="tiny faint">Made with arth ocr on a computer with Tesseract; the scan is then sent again.</span>
                  </span>
                )}
                {item.state === "refused" && item.teach.length === 1 && (
                  <span className="row" style={{ gap: 8 }}>
                    <button type="button" className="btn sm" onClick={() => setTeaching({ item, kind: item.teach[0] })}>
                      <TableProperties size={14} aria-hidden="true" /> Teach ArthTrace this layout
                    </button>
                    <span className="tiny faint">A CA of {kase.firm_ref} maps it once; then the firm&apos;s files in this layout are read.</span>
                  </span>
                )}
                {item.state === "refused" && item.teach.length > 1 && (
                  <span className="stack" style={{ gap: 6 }}>
                    <span className="row" style={{ gap: 8 }} role="group" aria-label={`Teach ArthTrace the layout of ${item.file.name}`}>
                      {item.teach.map((kind) => (
                        <button type="button" className="btn sm" key={kind} onClick={() => setTeaching({ item, kind })}>
                          <TableProperties size={14} aria-hidden="true" /> Map it as {article(KINDS[kind].document)} {KINDS[kind].document}
                        </button>
                      ))}
                    </span>
                    <span className="tiny faint">Say which file this is. A CA of {kase.firm_ref} maps its layout once; then the firm&apos;s files in that layout are read.</span>
                  </span>
                )}
                {item.state === "locked" && (
                  <form
                    className="stack"
                    style={{ gap: 6 }}
                    onSubmit={(event) => {
                      event.preventDefault();
                      void unlock(item);
                    }}
                  >
                    <span className="small" style={{ color: "var(--warn)" }}>
                      {item.message}
                    </span>
                    <div className="row">
                      <label className="sr-only" htmlFor={`password-${item.key}`}>
                        Password for {item.file.name}
                      </label>
                      <input
                        id={`password-${item.key}`}
                        type="password"
                        autoComplete="off"
                        value={passwords[item.key] ?? ""}
                        onChange={(event) => setPasswords((all) => ({ ...all, [item.key]: event.target.value }))}
                        placeholder="PDF password"
                        style={{ maxWidth: 240 }}
                      />
                      <button type="submit" className="btn sm" disabled={!(passwords[item.key] ?? "")}>
                        <Lock size={14} aria-hidden="true" /> Unlock and add
                      </button>
                    </div>
                    <span className="hint">Used once to unlock, never stored.</span>
                  </form>
                )}
              </div>
              {item.state === "refused" || item.state === "added" || item.state === "locked" ? (
                <button type="button" className="btn ghost icon sm" onClick={() => dismiss(item.key)} aria-label={`Clear ${item.file.name} from this list`}>
                  <X size={14} aria-hidden="true" />
                </button>
              ) : (
                <span />
              )}
            </li>
          ))}
        </ul>
      )}

      <section aria-labelledby="in-case">
        <h3 id="in-case" style={{ fontSize: 14, margin: "8px 0" }}>
          In this case ({kase.documents.length})
        </h3>
        {kase.documents.length === 0 ? (
          <p className="small faint">No documents yet. A run needs at least one.</p>
        ) : (
          <ul className="files">
            {kase.documents.map((document) => (
              <li key={document.sha256}>
                <FileText size={16} aria-hidden="true" className="faint" />
                <div className="stack" style={{ gap: 2 }}>
                  <span className="name">{document.name}</span>
                  <span className="tiny faint">
                    {fileSize(document.size)} · SHA-256 <span className="mono">{document.sha256.slice(0, 12)}…</span>
                    {document.unlocked_from ? " · kept as an unlocked copy" : ""}
                  </span>
                  {readingOf(document.sha256) && (
                    <span className="row" style={{ gap: 8 }}>
                      <span className="tiny faint">{scanNote(readingOf(document.sha256))}</span>
                      <button type="button" className="link-button tiny" onClick={() => setChecking({ sha: document.sha256, name: document.name, refusal: "", item: null })}>
                        Check the scan&apos;s reading
                      </button>
                    </span>
                  )}
                </div>
                <button
                  type="button"
                  className="btn ghost sm danger"
                  onClick={() => remove(document.name)}
                  disabled={removing !== null || busy}
                  aria-label={`Remove ${document.name} from the case`}
                >
                  {removing === document.name ? <Loader2 size={14} className="spin" aria-hidden="true" /> : <Trash2 size={14} aria-hidden="true" />}
                  Remove
                </button>
              </li>
            ))}
          </ul>
        )}
        {removeError && (
          <div style={{ marginTop: 8 }}>
            <Notice tone="bad">{removeError}</Notice>
          </div>
        )}
      </section>
      <MapBuilder
        open={teaching !== null}
        firm={kase.firm_ref}
        kind={teaching?.kind ?? ""}
        file={teaching?.item.file ?? null}
        caseId={kase.id}
        onClose={() => setTeaching(null)}
        onRecorded={recorded}
      />
      <ReadingPanel
        open={checking !== null}
        caseId={kase.id}
        sha={checking?.sha ?? ""}
        name={checking?.name ?? ""}
        refusal={checking?.refusal ?? ""}
        again={Boolean(checking?.item && checking.item.state === "refused")}
        onClose={() => setChecking(null)}
        onSaved={() => void corrected()}
      />
      <input
        ref={readingPicker}
        type="file"
        accept=".json,application/json"
        className="sr-only"
        tabIndex={-1}
        aria-label="Choose a scan's reading"
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (file) void giveReading(file);
        }}
      />
    </div>
  );
}

// What a scan's kept reading holds, in a few words.
function scanNote(brief: { pages: number; low_lines: number; corrections: number } | undefined): string {
  if (!brief) return "";
  const corrections = brief.corrections === 1 ? "one correction" : `${brief.corrections} corrections`;
  const unsure = brief.low_lines === 1 ? "one line" : `${brief.low_lines} lines`;
  return `Read from a scan by OCR: unsure of words in ${unsure}, ${corrections}.`;
}

// "a" or "an" before a document's name, as a sentence says it.
function article(words: string): string {
  return /^[aeiou]/i.test(words) ? "an" : "a";
}
