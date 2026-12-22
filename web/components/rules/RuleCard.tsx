"use client";

import { ShieldCheck, Undo2 } from "lucide-react";
import { useId, useRef, useState, type FormEvent } from "react";
import { api, problemText, type FirmRules } from "@/lib/api";
import { caReferenceProblem, NOTE_LIMIT, noteProblem, ruleAnchor, ruleDates, signOffText, type FirmRule } from "@/lib/rules";
import { formatDateTime } from "@/lib/format";
import { AwaitingBadge, Badge, CopyButton } from "../common/ui";

const PLACES: Record<string, string> = { IN: "India" };

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

// The parameters as the engine holds them: each name, and its value in words or a nested list.
export function ParamsList({ params }: { params: Record<string, unknown> }) {
  return (
    <dl className="params">
      {Object.entries(params).map(([name, value]) => (
        <div key={name}>
          <dt>{name.replaceAll("_", " ")}</dt>
          <dd>{isRecord(value) ? <ParamsList params={value} /> : Array.isArray(value) ? value.map(String).join(", ") : String(value)}</dd>
        </div>
      ))}
    </dl>
  );
}

type Changed = (message: string, next?: FirmRules) => void;

// One rule version: what it does, in words and parameters, and the firm's sign-off on it. Signing off asks
// for the CA's reference (never a name) and a tick that the basis and parameters were read; the day is the
// service's. A sign-off covers this exact version and its parameter hash, nothing else.
export default function RuleCard({ rule, firm, onChanged }: { rule: FirmRule; firm: string; onChanged: Changed }) {
  const id = useId();
  const details = useRef<HTMLDetailsElement>(null);
  const [mode, setMode] = useState<"idle" | "sign" | "withdraw">("idle");
  const [reference, setReference] = useState("");
  const [note, setNote] = useState("");
  const [reviewed, setReviewed] = useState(false);
  const [touched, setTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  const dates = ruleDates(rule);
  const name = `${rule.id} ${rule.version}`;
  const referenceProblem = caReferenceProblem(reference);
  const tooLong = noteProblem(note);
  const signOff = rule.confirmation;

  function open() {
    setMode("sign");
    setProblem("");
    if (details.current) details.current.open = true; // the parameters stay in view while the CA signs off
  }

  function reset() {
    setMode("idle");
    setReference("");
    setNote("");
    setReviewed(false);
    setTouched(false);
    setProblem("");
  }

  async function confirm(event: FormEvent) {
    event.preventDefault();
    setTouched(true);
    if (referenceProblem || tooLong || !reviewed || busy) return;
    setBusy(true);
    setProblem("");
    try {
      const body = { rule_id: rule.id, version: rule.version, params_sha256: rule.params_sha256, confirmed_by: reference.trim(), note: note.trim(), reviewed: true as const };
      const answer = await api.confirmRule(firm, body);
      reset();
      onChanged(`${name}: ${signOffText(answer.confirmation)}. Each case of ${firm} records it from its next run.`);
    } catch (failure) {
      setProblem(problemText(failure, "The sign-off was not recorded."));
    } finally {
      setBusy(false);
    }
  }

  async function withdraw() {
    if (busy) return;
    setBusy(true);
    setProblem("");
    try {
      const next = await api.withdrawRule(firm, rule);
      reset();
      onChanged(`${name}: sign-off withdrawn. Runs made before keep it; each case's next run shows the rule awaiting confirmation.`, next);
    } catch (failure) {
      setProblem(problemText(failure, "The sign-off was not withdrawn."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className="rule" id={ruleAnchor(rule)} aria-labelledby={`${id}-title`}>
      <div className="rule-head">
        <div className="stack" style={{ gap: 4, minWidth: 0 }}>
          <span className="row" style={{ gap: 8 }}>
            <h3 id={`${id}-title`} className="mono">
              {rule.id}
            </h3>
            <span className="mono small faint">{rule.version}</span>
            <Badge title={rule.jurisdiction ? `Applies under the law of ${PLACES[rule.jurisdiction] ?? rule.jurisdiction}` : "The same arithmetic everywhere"}>
              {rule.jurisdiction ? (PLACES[rule.jurisdiction] ?? rule.jurisdiction) : "Any jurisdiction"}
            </Badge>
          </span>
          <span className="small">{rule.basis}</span>
          <span className="tiny faint">{dates ? `Applies ${dates}` : "Applies on any date"}</span>
        </div>
        {signOff ? (
          <Badge tone="good" title={`Recorded ${formatDateTime(signOff.recorded_at)}`}>
            {signOffText(signOff)}
          </Badge>
        ) : (
          <AwaitingBadge />
        )}
      </div>

      <details ref={details} className="rule-params">
        <summary>Parameters</summary>
        <ParamsList params={rule.params} />
        <div className="row" style={{ gap: 6, flexWrap: "nowrap", alignItems: "flex-start" }}>
          <span className="tiny faint" style={{ flex: "none" }}>
            Parameter hash
          </span>
          <code className="hash grow">{rule.params_sha256}</code>
          <CopyButton text={rule.params_sha256} label="Copy" />
        </div>
      </details>

      {signOff?.note && <p className="small muted">Note with the sign-off: {signOff.note}</p>}
      {problem && (
        <p className="field-error" role="alert">
          {problem}
        </p>
      )}

      {mode === "sign" && (
        <form className="stack rule-form" onSubmit={confirm} noValidate aria-label={`Sign off ${name}`}>
          <div className="fields">
            <div className="field">
              <label htmlFor={`${id}-reference`}>CA reference</label>
              <input
                id={`${id}-reference`}
                type="text"
                value={reference}
                onChange={(event) => setReference(event.target.value)}
                aria-invalid={touched && Boolean(referenceProblem)}
                aria-describedby={`${id}-reference-hint`}
                autoComplete="off"
                spellCheck={false}
              />
              <span id={`${id}-reference-hint`} className="hint">
                A membership number or the firm&apos;s reference for the CA, never a name.
              </span>
              {touched && referenceProblem && <span className="field-error">{referenceProblem}</span>}
            </div>
            <div className="field">
              <label htmlFor={`${id}-note`}>Note (optional)</label>
              <textarea id={`${id}-note`} value={note} onChange={(event) => setNote(event.target.value)} aria-invalid={Boolean(tooLong)} maxLength={NOTE_LIMIT + 50} />
              {tooLong && <span className="field-error">{tooLong}</span>}
            </div>
          </div>
          <label className="check small">
            <input type="checkbox" checked={reviewed} onChange={(event) => setReviewed(event.target.checked)} aria-invalid={touched && !reviewed} />
            <span>I have read this rule&apos;s basis and parameters, and the parameter hash above is the one I am confirming.</span>
          </label>
          {touched && !reviewed && <span className="field-error">Tick this once you have read the basis and parameters.</span>}
          <p className="tiny faint">
            The service records today&apos;s date. Each case of {firm} records this sign-off from its next run; a run made before keeps what it had.
          </p>
          <div className="row">
            <button type="submit" className="btn primary" disabled={busy}>
              <ShieldCheck size={14} aria-hidden="true" /> {busy ? "Recording…" : "Confirm sign-off"}
            </button>
            <button type="button" className="btn ghost" onClick={reset} disabled={busy}>
              Cancel
            </button>
          </div>
        </form>
      )}

      {mode === "withdraw" && signOff && (
        <div className="notice warn" role="group" aria-label={`Withdraw the sign-off on ${name}`}>
          <div className="notice-text stack" style={{ gap: 8 }}>
            <span>
              Withdraw the sign-off by {signOff.confirmed_by}? Each case&apos;s next run will show {rule.id} awaiting confirmation again. Runs made before keep
              the sign-off they recorded, and the service keeps the record of it.
            </span>
            <span className="row">
              <button type="button" className="btn danger sm" onClick={withdraw} disabled={busy}>
                {busy ? "Withdrawing…" : "Withdraw sign-off"}
              </button>
              <button type="button" className="btn ghost sm" onClick={reset} disabled={busy}>
                Keep it
              </button>
            </span>
          </div>
        </div>
      )}

      {mode === "idle" && (
        <div className="row">
          {signOff ? (
            <button type="button" className="btn sm" onClick={() => setMode("withdraw")}>
              <Undo2 size={14} aria-hidden="true" /> Withdraw
            </button>
          ) : (
            <button type="button" className="btn sm" onClick={open}>
              <ShieldCheck size={14} aria-hidden="true" /> Sign off
            </button>
          )}
        </div>
      )}
    </article>
  );
}
