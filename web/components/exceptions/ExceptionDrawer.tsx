"use client";

import { Check, Loader2 } from "lucide-react";
import { useEffect, useState } from "react";
import { api, problemText, type DecisionRecord, type Exception, type Run } from "@/lib/api";
import { formatDateTime, shortHash } from "@/lib/format";
import { DECISIONS, reviewerProblem, type DecisionKind } from "@/lib/workflow";
import Drawer from "../common/Drawer";
import { Badge, Notice } from "../common/ui";
import { exceptionSubtitle, exceptionTitle, plainDetails, statusLabel, statusTone } from "./words";

type Place = { record: string; document_sha256: string; page: number | null; row: number; role?: string };

function where(place: { page: number | null; row: number }): string {
  return place.page === null ? `row ${place.row}` : `page ${place.page}, line ${place.row}`;
}

function RecordList({ ids }: { ids: string[] }) {
  if (!ids.length) return <span className="faint">nothing</span>;
  return (
    <span className="row" style={{ gap: 4 }}>
      {ids.map((id) => (
        <code key={id} className="tiny" title={id}>
          {shortHash(id, 10, 4)}
        </code>
      ))}
    </span>
  );
}

// One exception: what the engine found, the lines it points at, what it sets aside, and the CA's decision.
export default function ExceptionDrawer({
  runId,
  exception,
  position,
  total,
  fileNames,
  onClose,
  onDecided,
}: {
  runId: string;
  exception: Exception | null;
  position: number;
  total: number;
  fileNames: Record<string, string>;
  onClose: () => void;
  onDecided: (result: { decision: DecisionRecord; run: Run }) => void;
}) {
  const [choice, setChoice] = useState<DecisionKind | "">("");
  const [reviewer, setReviewer] = useState("");
  const [note, setNote] = useState("");
  const [touched, setTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    setChoice("");
    setNote("");
    setTouched(false);
    setError("");
  }, [exception?.id]);

  if (!exception) return null;
  const detail = exception.detail;
  const places: Place[] = [...((detail.lines as Place[] | undefined) ?? []), ...((detail.copies as Place[] | undefined) ?? [])];
  const rows = Array.isArray(detail.rows) ? (detail.rows as number[]) : [];
  const excluded = Array.isArray(detail.excluded) ? detail.excluded : null;
  const ifRejected = Array.isArray(detail.excluded_if_rejected) ? detail.excluded_if_rejected : null;
  const problem = reviewerProblem(reviewer);
  const subtitle = exceptionSubtitle(exception);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setTouched(true);
    if (!exception || !choice || problem || busy) return;
    setBusy(true);
    setError("");
    try {
      const result = await api.decide(runId, exception.id, { decision: choice, reviewer_ref: reviewer.trim(), note: note.trim() });
      onDecided(result);
    } catch (failure) {
      setError(problemText(failure, "The decision was not recorded."));
      setBusy(false);
    }
  }

  return (
    <Drawer
      open
      onClose={onClose}
      label="Exception"
      title={exceptionTitle(exception)}
      subtitle={
        <div className="row tiny faint">
          <Badge code tone={exception.severity === "high" ? "bad" : exception.severity === "medium" ? "warn" : "neutral"}>
            {exception.code}
          </Badge>
          <span>
            {exception.severity} severity · {position + 1} of {total}
          </span>
          <Badge tone={statusTone(exception.status)}>{statusLabel(exception.status)}</Badge>
        </div>
      }
      footer={
        <span className="tiny faint">
          <kbd>J</kbd> <kbd>K</kbd> next and previous · <kbd>Esc</kbd> closes
        </span>
      }
    >
      {subtitle && <p>{subtitle}.</p>}

      <dl className="meta-grid">
        {exception.check && (
          <div>
            <dt>Check</dt>
            <dd className="mono">
              {exception.check.id} {exception.check.version}
            </dd>
          </div>
        )}
        {plainDetails(detail).map(([key, value]) => (
          <div key={key}>
            <dt>{key}</dt>
            <dd className="mono">
              {/^[0-9a-f]{64}$/.test(value) ? (
                <code className="tiny" title={value}>
                  {shortHash(value, 10, 4)}
                </code>
              ) : (
                value
              )}
            </dd>
          </div>
        ))}
        {rows.length > 0 && (
          <div>
            <dt>rows in the file</dt>
            <dd className="mono">{rows.join(", ")}</dd>
          </div>
        )}
      </dl>

      {places.length > 0 && (
        <section className="stack" style={{ gap: 8 }}>
          <h3 style={{ fontSize: 14 }}>The lines it points at</h3>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Line</th>
                  <th>File</th>
                  <th>Where</th>
                  <th>Record</th>
                </tr>
              </thead>
              <tbody>
                {places.map((place) => (
                  <tr key={`${place.record}-${place.role ?? ""}`}>
                    <td className="small">{place.role ?? "a copy"}</td>
                    <td className="mono tiny wrap-anywhere">{fileNames[place.document_sha256] ?? shortHash(place.document_sha256)}</td>
                    <td className="small">{where(place)}</td>
                    <td>
                      <code className="tiny" title={place.record}>
                        {shortHash(place.record, 10, 4)}
                      </code>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {(excluded || (exception.set_aside?.length ?? 0) > 0) && (
        <section className="stack" style={{ gap: 8 }}>
          <h3 style={{ fontSize: 14 }}>What it sets aside</h3>
          <dl className="review">
            <div className="review-item">
              <dt>This run sets aside</dt>
              <dd>
                <RecordList ids={exception.set_aside ?? []} />
              </dd>
            </div>
            {excluded && (
              <div className="review-item">
                <dt>While open, accepted or noted</dt>
                <dd>
                  <RecordList ids={excluded} />
                </dd>
              </div>
            )}
            {excluded && (
              <div className="review-item">
                <dt>If you reject it</dt>
                <dd>{ifRejected?.length ? <RecordList ids={ifRejected} /> : <span>nothing: every copy counts</span>}</dd>
              </div>
            )}
          </dl>
        </section>
      )}

      {exception.decision && (
        <Notice tone="info">
          Decided: <strong>{statusLabel(exception.decision.decision)}</strong> by <span className="mono">{exception.decision.reviewer_ref || "no reference"}</span>
          {exception.decision.at ? `, ${formatDateTime(exception.decision.at)}` : ""}
          {exception.decision.note ? `. Note: ${exception.decision.note}` : "."}
        </Notice>
      )}

      <form className="stack decision" onSubmit={submit} noValidate>
        <h3 style={{ fontSize: 14 }}>{exception.decision ? "Change the decision" : "Your decision"}</h3>
        <div className="choices" role="radiogroup" aria-label="Decision" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(180px, 1fr))" }}>
          {(Object.keys(DECISIONS) as DecisionKind[]).map((kind) => (
            <button key={kind} type="button" role="radio" aria-checked={choice === kind} className="choice" onClick={() => setChoice(kind)}>
              <h3>{DECISIONS[kind].label}</h3>
              <span className="small muted">{DECISIONS[kind].meaning}</span>
            </button>
          ))}
        </div>
        {touched && !choice && <span className="field-error">Choose accept, reject or note.</span>}
        <div className="fields">
          <div className="field">
            <label htmlFor="reviewer-ref">Reviewer reference</label>
            <input
              id="reviewer-ref"
              type="text"
              autoComplete="off"
              value={reviewer}
              onChange={(event) => setReviewer(event.target.value)}
              aria-invalid={touched && Boolean(problem)}
              aria-describedby="reviewer-hint"
              placeholder="CA-01"
            />
            <span id="reviewer-hint" className="hint">
              Reviewer reference, for example CA-01. Do not enter a person&apos;s name.
            </span>
            {touched && problem && <span className="field-error">{problem}</span>}
          </div>
        </div>
        <div className="field">
          <label htmlFor="decision-note">Note (optional)</label>
          <textarea id="decision-note" value={note} onChange={(event) => setNote(event.target.value)} maxLength={500} />
          <span className="hint">Kept in the case and the manifest. No client names or account numbers.</span>
        </div>
        {error && <Notice tone="bad">{error}</Notice>}
        <div className="row">
          <button type="submit" className="btn primary" disabled={busy}>
            {busy ? <Loader2 size={14} className="spin" aria-hidden="true" /> : <Check size={14} aria-hidden="true" />}
            {busy ? "Recording and running again…" : "Record decision"}
          </button>
          <span className="small faint">A decision makes a new run. This run stays as it is.</span>
        </div>
      </form>
    </Drawer>
  );
}
