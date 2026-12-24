"use client";

import { Loader2 } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { api, problemText, type Settings } from "@/lib/api";
import { firmRefProblem } from "@/lib/settings";
import { usePageContext, useShell } from "../shell/AppShell";
import { ErrorState, Loading, Notice, PageHeader } from "../common/ui";
import BackupPanel from "./BackupPanel";
import FilingLabel from "./FilingLabel";
import FirmRefField from "./FirmRefField";
import ThisComputer from "./ThisComputer";

type Load = { state: "loading" } | { state: "ok"; value: Settings } | { state: "failed"; message: string };

// What this copy keeps for the firm that uses it (GET and PUT /settings): the firm's own reference, which new
// cases start with, and the data folder where cases, runs, sign-offs and maps are kept.
export default function SettingsPage() {
  const { toast } = useShell();
  const field = useRef<HTMLInputElement>(null);
  const [load, setLoad] = useState<Load>({ state: "loading" });
  const [draft, setDraft] = useState("");
  const [tried, setTried] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  usePageContext("Settings", load.state === "ok" ? load.value.firm_ref : null);

  const read = useCallback(() => {
    setLoad({ state: "loading" });
    api.settings().then(
      (value) => {
        setLoad({ state: "ok", value });
        setDraft(value.firm_ref ?? "");
      },
      (problem) => setLoad({ state: "failed", message: problemText(problem, "The settings could not be read.") }),
    );
  }, []);

  useEffect(() => {
    read();
  }, [read]);

  // A link to /settings/#restore, as from the first start, lands on Restore once the page is drawn.
  useEffect(() => {
    if (load.state === "ok" && window.location.hash === "#restore") document.getElementById("restore")?.scrollIntoView({ block: "start" });
  }, [load.state]);

  async function save(event: FormEvent) {
    event.preventDefault();
    if (saving) return;
    setTried(true);
    if (firmRefProblem(draft)) {
      field.current?.focus();
      return;
    }
    setSaving(true);
    setError("");
    try {
      const value = await api.saveSettings(draft);
      setLoad({ state: "ok", value });
      setDraft(value.firm_ref ?? "");
      setTried(false);
      toast("good", `${value.firm_ref} is saved as your firm's reference. New cases start with it.`);
    } catch (problem) {
      setError(problemText(problem, "The service did not answer."));
    } finally {
      setSaving(false);
    }
  }

  if (load.state === "loading") return <Loading text="Loading the settings…" />;
  if (load.state === "failed") return <ErrorState title="The service did not answer" message={load.message} onRetry={read} />;

  const saved = load.value.firm_ref;
  const next = draft.trim();
  const changed = next !== (saved ?? "");
  const problem = tried ? firmRefProblem(draft) : "";

  return (
    <>
      <PageHeader title="Settings" description="What this copy of ArthTrace keeps for your firm, on this computer." />
      <section className="section settings-section" aria-labelledby="settings-firm">
        <div className="section-head">
          <div>
            <h2 id="settings-firm">Your firm</h2>
            <p>New cases start with your firm&apos;s reference. A case made before keeps the reference it was made with.</p>
          </div>
        </div>
        <form className="section-body stack" onSubmit={save} noValidate>
          <FirmRefField ref={field} id="settings-firm-ref" value={draft} problem={problem} onChange={setDraft} />
          <FilingLabel firm={draft} />
          {saved && changed && next ? (
            <Notice tone="warn">
              Rule sign-offs and maps are kept under a firm&apos;s reference. Under {next}, the Rules and Maps pages start
              with none of {saved}&apos;s.
            </Notice>
          ) : null}
          {error ? <Notice tone="bad">Your firm&apos;s reference was not saved. {error}</Notice> : null}
          <div className="row">
            <button type="submit" className="btn primary" disabled={saving || !changed}>
              {saving ? <Loader2 size={14} className="spin" aria-hidden="true" /> : null}
              {saving ? "Saving…" : "Save the firm reference"}
            </button>
          </div>
        </form>
      </section>
      <section className="section settings-section" aria-labelledby="settings-data">
        <div className="section-head">
          <div>
            <h2 id="settings-data">Data folder</h2>
            <p>Cases, their files and runs, sign-offs and maps are kept here, on this computer.</p>
          </div>
        </div>
        <div className="section-body">
          <code className="data-path">{load.value.data_dir}</code>
        </div>
      </section>
      <BackupPanel />
      <ThisComputer />
    </>
  );
}
