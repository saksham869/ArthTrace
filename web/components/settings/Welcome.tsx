"use client";

import { FolderLock, Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useRef, useState, type FormEvent } from "react";
import { api, FNO, problemText, type Settings } from "@/lib/api";
import { runPath } from "@/lib/navigation";
import { firmRefProblem, SAMPLE_FIRM } from "@/lib/settings";
import { rememberCase } from "@/lib/storage";
import { usePageContext, useShell } from "../shell/AppShell";
import { Notice, PageHeader } from "../common/ui";
import FilingLabel from "./FilingLabel";
import FirmRefField from "./FirmRefField";

// First start: the firm's reference, given once and kept in the data folder, or the sample case to look at
// first. Shown on the new case page until a reference is saved.
export default function Welcome({ settings, onSaved }: { settings: Settings; onSaved: (saved: Settings) => void }) {
  const router = useRouter();
  const { toast } = useShell();
  const field = useRef<HTMLInputElement>(null);
  const [firmRef, setFirmRef] = useState("");
  const [tried, setTried] = useState(false); // the reason shows once a save is tried, then as they type
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [opening, setOpening] = useState(false);
  const [sampleError, setSampleError] = useState("");
  usePageContext("Set up", null);

  async function save(event: FormEvent) {
    event.preventDefault();
    if (saving) return;
    setTried(true);
    if (firmRefProblem(firmRef)) {
      field.current?.focus(); // the field says what is wrong with it
      return;
    }
    setSaving(true);
    setSaveError("");
    try {
      const saved = await api.saveSettings(firmRef);
      toast("good", `${saved.firm_ref} is saved as your firm's reference. New cases start with it.`);
      onSaved(saved);
    } catch (problem) {
      setSaveError(problemText(problem, "The service did not answer."));
      setSaving(false);
    }
  }

  async function openSample() {
    if (opening) return;
    setOpening(true);
    setSampleError("");
    try {
      const sample = await api.makeSample(FNO);
      const { id, firm_ref, case_ref, tax_year, workflow } = sample.case;
      rememberCase({ case_id: id, firm_ref, case_ref, tax_year, workflow, last_run_id: sample.run_id });
      router.push(runPath(sample.run_id));
    } catch (problem) {
      setSampleError(problemText(problem, "The service did not answer."));
      setOpening(false);
    }
  }

  const problem = tried ? firmRefProblem(firmRef) : "";

  return (
    <div className="first-start">
      <PageHeader
        title="Set up ArthTrace for your firm"
        description="Give your firm's reference once. Every case you start is filed under it, and it is printed on every working paper."
      />
      <div className="section">
        <form className="section-body stack" onSubmit={save} noValidate aria-label="Your firm's reference">
          <FirmRefField ref={field} id="first-firm-ref" value={firmRef} problem={problem} onChange={setFirmRef} />
          <FilingLabel firm={firmRef} />
          {saveError ? <Notice tone="bad">Your firm&apos;s reference was not saved. {saveError}</Notice> : null}
          <div className="row">
            <button type="submit" className="btn primary" disabled={saving}>
              {saving ? <Loader2 size={14} className="spin" aria-hidden="true" /> : null}
              {saving ? "Saving…" : "Save and start a case"}
            </button>
          </div>
        </form>
        <section className="section-body first-sample" aria-labelledby="sample-title">
          <h2 id="sample-title">See a finished run first</h2>
          <p>
            The sample case runs two made-up F&amp;O tradebooks for FY 2025-26, so you can see the figures, what the
            engine raised and the line in a file behind each figure. It is filed under {SAMPLE_FIRM}, apart from your
            firm&apos;s cases.
          </p>
          {sampleError ? <Notice tone="bad">The sample case did not open. {sampleError}</Notice> : null}
          <div className="row">
            <button type="button" className="btn" onClick={openSample} disabled={opening}>
              {opening ? <Loader2 size={14} className="spin" aria-hidden="true" /> : null}
              {opening ? "Opening the sample case…" : "Open the sample case"}
            </button>
          </div>
        </section>
        <p className="section-body data-folder">
          <FolderLock size={16} aria-hidden="true" />
          <span>
            Cases stay on this computer, in <code>{settings.data_dir}</code>
          </span>
        </p>
      </div>
    </div>
  );
}
