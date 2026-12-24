"use client";

import { Download, Loader2 } from "lucide-react";
import Link from "next/link";
import { useState, type ChangeEvent } from "react";
import { api, problemText, type RestorePlan } from "@/lib/api";
import { backupWords, restoreLabel, restoreWords } from "@/lib/backups";
import { useShell } from "../shell/AppShell";
import { Loading, Notice } from "../common/ui";

type Step =
  | { step: "idle" }
  | { step: "checking" }
  | { step: "checked"; plan: RestorePlan }
  | { step: "restoring"; plan: RestorePlan }
  | { step: "restored"; plan: RestorePlan }
  | { step: "failed"; message: string; plan?: RestorePlan };

// Backups of the data folder (GET /backup), and restoring one (POST /restore/check, then /restore): the backup is
// checked whole and what restoring it would do is shown before anything is written.
export default function BackupPanel() {
  const { toast } = useShell();
  const [file, setFile] = useState<File | null>(null);
  const [state, setState] = useState<Step>({ step: "idle" });

  async function choose(event: ChangeEvent<HTMLInputElement>) {
    const chosen = event.target.files?.[0] ?? null;
    setFile(chosen);
    if (!chosen) {
      setState({ step: "idle" });
      return;
    }
    setState({ step: "checking" });
    try {
      setState({ step: "checked", plan: await api.checkRestore(chosen) });
    } catch (problem) {
      setState({ step: "failed", message: problemText(problem, "The backup could not be checked.") });
    }
  }

  async function restore() {
    if (!file || state.step !== "checked") return;
    const plan = state.plan;
    setState({ step: "restoring", plan });
    try {
      const done = await api.restore(file);
      setState({ step: "restored", plan: done });
      toast("good", restoreWords(done)[0]);
    } catch (problem) {
      setState({ step: "failed", message: problemText(problem, "The backup was not restored."), plan });
    }
  }

  const plan = state.step === "checked" || state.step === "restoring" || state.step === "restored" ? state.plan : state.step === "failed" ? state.plan : undefined;

  return (
    <section className="section settings-section" aria-labelledby="settings-backups">
      <div className="section-head">
        <div>
          <h2 id="settings-backups">Backups</h2>
          <p>A copy of the data folder to keep elsewhere, or to move ArthTrace to a new computer.</p>
        </div>
      </div>
      <div className="section-body backup-row">
        <div className="backup-text">
          <h3>Back up</h3>
          <p>
            One zip of every case, its files and runs, and every sign-off and map in the data folder, with each file&apos;s SHA-256 so a restore can check it. It holds your clients&apos; files: keep it
            as safely as the files themselves.
          </p>
        </div>
        <a className="btn" href={api.backupUrl()} download>
          <Download size={14} aria-hidden="true" /> Download a backup
        </a>
      </div>
      <div className="section-body stack" id="restore">
        <div className="backup-text">
          <h3>Restore</h3>
          <p>
            Adds what a backup holds and this data folder lacks. A file already here is never changed: if a case is here and in the backup with other contents, nothing is restored.
          </p>
        </div>
        <div className="field">
          <label htmlFor="restore-file">Backup to restore</label>
          <input id="restore-file" type="file" accept=".zip,application/zip" onChange={choose} aria-describedby="restore-hint" className="file-input" />
          <span id="restore-hint" className="hint">
            A zip made by Download a backup. Every file in it is checked before anything is restored.
          </span>
        </div>
        <div aria-live="polite" className="stack">
          {state.step === "checking" ? <Loading text="Checking every file in the backup…" /> : null}
          {plan ? <RestoreResult plan={plan} /> : null}
          {state.step === "failed" ? <Notice tone="bad">{state.message}</Notice> : null}
          {state.step === "restored" ? (
            <Notice tone="good">
              The backup is restored. <Link href="/cases/">Open the Cases page</Link>
            </Notice>
          ) : null}
        </div>
        {plan && (state.step === "checked" || state.step === "restoring") && plan.can_restore && plan.add.files > 0 ? (
          <div className="row">
            <button type="button" className="btn primary" onClick={restore} disabled={state.step === "restoring"}>
              {state.step === "restoring" ? <Loader2 size={14} className="spin" aria-hidden="true" /> : null}
              {state.step === "restoring" ? "Restoring…" : restoreLabel(plan)}
            </button>
          </div>
        ) : null}
      </div>
    </section>
  );
}

function RestoreResult({ plan }: { plan: RestorePlan }) {
  const lines = restoreWords(plan);
  return (
    <div className="restore-plan">
      <p className="small muted">{backupWords(plan)}</p>
      {plan.clashes.length > 0 ? (
        <Notice tone="bad">
          {lines[0]} To restore it, rename this computer&apos;s data folder (above), start ArthTrace again so it makes a new one, and restore there.
        </Notice>
      ) : (
        <ul>
          {lines.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
