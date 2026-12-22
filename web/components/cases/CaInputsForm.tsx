"use client";

import { Loader2, Plus, Save, X } from "lucide-react";
import { useMemo, useState } from "react";
import { api, problemText, type CaInputSpec, type CaseRecord } from "@/lib/api";
import { checkCaInputs, familyPrefix, givenInputs, isFamily, matchesSpec } from "@/lib/workflow";
import { Badge, Notice } from "../common/ui";

// The figures only the CA can give a workflow, laid out from the specs GET /workflows lists. An empty
// field is "not given": the figure that needs it waits, and is never treated as zero.
export default function CaInputsForm({
  kase,
  specs,
  knownKeys = [],
  waitingFor = [],
  submitLabel = "Save inputs",
  onSaved,
}: {
  kase: CaseRecord;
  specs: CaInputSpec[];
  knownKeys?: string[]; // per-family keys already known, such as the countries of this run's dividends
  waitingFor?: string[]; // the inputs the last run's figures wait for
  submitLabel?: string;
  onSaved: (kase: CaseRecord) => Promise<void> | void;
}) {
  const saved = kase.ca_inputs ?? {};
  const [values, setValues] = useState<Record<string, string>>(() => ({ ...saved }));
  const [extra, setExtra] = useState<Record<string, string[]>>({});
  const [draftKey, setDraftKey] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [problems, setProblems] = useState<Record<string, string>>({});

  const single = specs.filter((spec) => !isFamily(spec));
  const families = specs.filter(isFamily);

  // For each family, the names to show: saved ones, the run's own keys, waiting ones, and any added here.
  const names = useMemo(() => {
    const out: Record<string, string[]> = {};
    for (const spec of families) {
      const prefix = familyPrefix(spec);
      const found = new Set<string>();
      for (const name of Object.keys(saved)) if (matchesSpec(spec, name)) found.add(name);
      for (const key of knownKeys) if (matchesSpec(spec, `${prefix}${key}`)) found.add(`${prefix}${key}`);
      for (const name of waitingFor) if (matchesSpec(spec, name)) found.add(name);
      for (const name of extra[spec.name] ?? []) found.add(name);
      out[spec.name] = [...found].sort();
    }
    return out;
  }, [families, saved, knownKeys, waitingFor, extra]);

  const dirty = JSON.stringify(givenInputs(values)) !== JSON.stringify(givenInputs(saved));

  function addKey(spec: CaInputSpec) {
    const key = (draftKey[spec.name] ?? "").trim().toUpperCase();
    const name = `${familyPrefix(spec)}${key}`;
    if (!matchesSpec(spec, name)) {
      setProblems((all) => ({ ...all, [`new:${spec.name}`]: "Use the country's two-letter code, such as US or GB." }));
      return;
    }
    setProblems(({ [`new:${spec.name}`]: _gone, ...rest }) => rest);
    setExtra((all) => ({ ...all, [spec.name]: [...new Set([...(all[spec.name] ?? []), name])] }));
    setDraftKey((all) => ({ ...all, [spec.name]: "" }));
  }

  function clear(name: string) {
    setValues(({ [name]: _gone, ...rest }) => rest);
    setExtra((all) => Object.fromEntries(Object.entries(all).map(([family, list]) => [family, list.filter((item) => item !== name)])));
  }

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (busy) return;
    const given = givenInputs(values);
    const found = checkCaInputs(specs, given);
    setProblems(Object.fromEntries(found.map((item) => [item.name, item.problem])));
    if (found.length) return;
    setBusy(true);
    setError("");
    try {
      const next = await api.putCaInputs(kase.id, given);
      await onSaved(next);
    } catch (problem) {
      setError(problemText(problem, "The inputs were not saved."));
    } finally {
      setBusy(false);
    }
  }

  function field(name: string, label: string, spec: CaInputSpec, removable: boolean) {
    const waiting = waitingFor.includes(name) && !(values[name] ?? "").trim();
    return (
      <div key={name} className="ca-row">
        <div className="field">
          <label htmlFor={`ca-${name}`}>
            {label}
            {spec.unit ? ` (${spec.unit})` : ""}
          </label>
          <div className="row" style={{ flexWrap: "nowrap" }}>
            <input
              id={`ca-${name}`}
              type="text"
              inputMode="decimal"
              autoComplete="off"
              value={values[name] ?? ""}
              onChange={(event) => setValues((all) => ({ ...all, [name]: event.target.value }))}
              aria-invalid={Boolean(problems[name])}
              aria-describedby={`ca-${name}-help`}
              style={{ maxWidth: 160 }}
            />
            {removable && (
              <button type="button" className="btn ghost icon sm" onClick={() => clear(name)} aria-label={`Remove ${name}`}>
                <X size={14} aria-hidden="true" />
              </button>
            )}
            {waiting && <Badge tone="warn">A figure waits for this</Badge>}
          </div>
          <code className="tiny faint">{name}</code>
          {problems[name] && <span className="field-error">{problems[name]}</span>}
        </div>
        <p id={`ca-${name}-help`} className="small muted">
          {spec.help}
        </p>
      </div>
    );
  }

  return (
    <form className="stack" onSubmit={save} noValidate>
      <p className="small muted">
        The engine computes; you decide these. They are stored in the case and recorded in the next run&apos;s manifest, so a change
        makes a new run and the old one stays as it was. Leave a field empty to give no value: the figure that needs it waits.
      </p>
      {single.map((spec) => field(spec.name, spec.label, spec, false))}
      {families.map((spec) => {
        const prefix = familyPrefix(spec);
        return (
          <div key={spec.name} className="stack" style={{ gap: 8 }}>
            {(names[spec.name] ?? []).map((name) => field(name, `${spec.label}: ${name.slice(prefix.length)}`, spec, !knownKeys.includes(name.slice(prefix.length))))}
            <div className="row">
              <label htmlFor={`ca-new-${spec.name}`} className="small">
                {(names[spec.name] ?? []).length ? "Add another country" : `${spec.label}: add a country`}
              </label>
              <input
                id={`ca-new-${spec.name}`}
                type="text"
                autoComplete="off"
                maxLength={2}
                placeholder="US"
                value={draftKey[spec.name] ?? ""}
                onChange={(event) => setDraftKey((all) => ({ ...all, [spec.name]: event.target.value }))}
                onKeyDown={(event) => {
                  if (event.key === "Enter") {
                    event.preventDefault();
                    addKey(spec);
                  }
                }}
                style={{ width: 72 }}
              />
              <button type="button" className="btn sm" onClick={() => addKey(spec)}>
                <Plus size={14} aria-hidden="true" /> Add
              </button>
              {problems[`new:${spec.name}`] && <span className="field-error">{problems[`new:${spec.name}`]}</span>}
            </div>
          </div>
        );
      })}
      {error && <Notice tone="bad">{error}</Notice>}
      <div className="row">
        <button type="submit" className="btn primary" disabled={busy || !dirty}>
          {busy ? <Loader2 size={14} className="spin" aria-hidden="true" /> : <Save size={14} aria-hidden="true" />}
          {busy ? "Saving…" : submitLabel}
        </button>
        {!dirty && <span className="small faint">No unsaved changes.</span>}
      </div>
    </form>
  );
}
