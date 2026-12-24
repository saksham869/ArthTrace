"use client";

import { Loader2, Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useRef, useState, type FormEvent } from "react";
import { api, problemText, type CaseRecord } from "@/lib/api";
import { deleteConfirmed, deletedWords, deleteNotice, notDeletedWords } from "@/lib/cases";
import { forgetCase } from "@/lib/storage";
import { useShell } from "../shell/AppShell";
import { Notice } from "../common/ui";

// Deleting a case from its page (DELETE /cases/{id}): its files and every run made of it go from this computer
// once the CA types the case's client reference, so a slip of the mouse deletes nothing. The button opens and
// closes the form; Keep the case closes it and puts focus back on the button.
export default function DeleteCase({ kase }: { kase: CaseRecord }) {
  const { toast } = useShell();
  const router = useRouter();
  const opener = useRef<HTMLButtonElement>(null);
  const [asking, setAsking] = useState(false);
  const [typed, setTyped] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [problem, setProblem] = useState("");
  const confirmed = deleteConfirmed(typed, kase.case_ref);

  function keep() {
    setAsking(false);
    setTyped("");
    setProblem("");
    opener.current?.focus();
  }

  async function remove(event: FormEvent) {
    event.preventDefault();
    if (deleting || !confirmed) return;
    setDeleting(true);
    setProblem("");
    try {
      const result = await api.deleteCase(kase.id, typed.trim());
      forgetCase(kase.id);
      toast("good", deletedWords(result));
      router.push("/cases");
    } catch (failure) {
      setProblem(problemText(failure, "The service did not answer."));
      setDeleting(false);
    }
  }

  return (
    <section className="section" aria-labelledby="case-delete">
      <div className="section-head">
        <h2 id="case-delete" style={{ fontSize: 16 }}>
          Delete this case
        </h2>
      </div>
      <div className="section-body stack">
        <p className="delete-notice">{deleteNotice(kase.documents.length, (kase.runs ?? []).length)}</p>
        <div className="row">
          <button
            ref={opener}
            type="button"
            className="btn danger"
            aria-expanded={asking}
            aria-controls="delete-case-form"
            onClick={() => (asking ? keep() : setAsking(true))}
          >
            <Trash2 size={14} aria-hidden="true" />
            Delete this case
          </button>
        </div>
        {asking ? (
          <form id="delete-case-form" className="stack delete-confirm" onSubmit={remove} noValidate>
            <div className="field">
              <label htmlFor="delete-case-ref">
                To delete it, type its client reference, <span className="mono">{kase.case_ref}</span>
              </label>
              <input
                id="delete-case-ref"
                type="text"
                autoFocus
                autoComplete="off"
                spellCheck={false}
                value={typed}
                onChange={(event) => setTyped(event.target.value)}
              />
            </div>
            {problem ? <Notice tone="bad">{notDeletedWords(kase.case_ref, problem)}</Notice> : null}
            <div className="row">
              <button type="submit" className="btn danger" disabled={!confirmed || deleting}>
                {deleting ? <Loader2 size={14} className="spin" aria-hidden="true" /> : null}
                {deleting ? "Deleting…" : `Delete case ${kase.case_ref}`}
              </button>
              <button type="button" className="btn" onClick={keep} disabled={deleting}>
                Keep the case
              </button>
            </div>
          </form>
        ) : null}
      </div>
    </section>
  );
}
