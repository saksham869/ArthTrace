"use client";

import { Loader2, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { api, problemText, type CaseRecord, type ConsentRecord } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { CONSENT, purposeOf, realConsent, syntheticConsent } from "@/lib/workflow";
import { Badge, Notice } from "../common/ui";

// Consent comes before any file: the service refuses a run without it, and a real client's files should
// not be uploaded before it is recorded.
export default function ConsentStep({ kase, onRecorded }: { kase: CaseRecord; onRecorded: (kase: CaseRecord) => void }) {
  const synthetic = kase.origin === "synthetic";
  const covers = CONSENT[kase.workflow]?.words ?? "statements";
  const [notice, setNotice] = useState("");
  const [channel, setChannel] = useState("");
  const [agreed, setAgreed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const recorded = kase.consent as ConsentRecord | null | undefined;
  if (recorded) {
    return (
      <div className="stack">
        <Notice tone="good">
          Consent is recorded for this case{recorded.channel === "synthetic test data" || recorded.notice_version.startsWith("synthetic") ? " (synthetic test consent)" : ""}.
        </Notice>
        <dl className="meta-grid">
          <div>
            <dt>Notice version</dt>
            <dd className="mono">{recorded.notice_version}</dd>
          </div>
          <div>
            <dt>Given</dt>
            <dd>{formatDateTime(recorded.given_at)}</dd>
          </div>
          <div>
            <dt>Channel</dt>
            <dd>{recorded.channel}</dd>
          </div>
          <div>
            <dt>Purpose and data</dt>
            <dd className="mono tiny">
              {recorded.purposes.join(", ")} · {recorded.data_categories.join(", ")}
            </dd>
          </div>
        </dl>
      </div>
    );
  }

  const ready = synthetic ? agreed : agreed && notice.trim() && channel.trim();

  async function record() {
    if (!ready || busy) return;
    setBusy(true);
    setError("");
    const body = synthetic ? syntheticConsent(kase.workflow) : realConsent(kase.workflow, notice, channel);
    try {
      const result = await api.recordConsent(kase.id, body);
      onRecorded({ ...kase, consent: result.consent });
    } catch (problem) {
      setError(problemText(problem, "Consent was not recorded."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <p className="muted">
        ArthTrace processes the files for one purpose: {purposeOf(kase.workflow).words} (<code>{purposeOf(kase.workflow).purpose}</code>). The consent covers
        the client&apos;s {covers}.
      </p>
      {synthetic ? (
        <>
          <Notice tone="info">
            This case holds synthetic test data, so it records the test consent the service&apos;s own examples use. It is never shown as a real
            client&apos;s consent.
          </Notice>
          <dl className="meta-grid">
            <div>
              <dt>Notice version</dt>
              <dd className="mono">synthetic-v1</dd>
            </div>
            <div>
              <dt>Channel</dt>
              <dd>synthetic test data</dd>
            </div>
            <div>
              <dt>Data categories</dt>
              <dd className="mono tiny">{(CONSENT[kase.workflow]?.categories ?? []).join(", ")}</dd>
            </div>
          </dl>
          <label className="check" htmlFor="consent-synthetic">
            <input id="consent-synthetic" type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
            <span>Record synthetic test consent for these made-up files.</span>
          </label>
        </>
      ) : (
        <>
          <div className="fields">
            <div className="field">
              <label htmlFor="consent-notice">Consent notice version</label>
              <input id="consent-notice" type="text" value={notice} onChange={(e) => setNotice(e.target.value)} placeholder="For example v1" autoComplete="off" />
              <span className="hint">The version of the notice the client agreed to.</span>
            </div>
            <div className="field">
              <label htmlFor="consent-channel">How consent was given</label>
              <input id="consent-channel" type="text" value={channel} onChange={(e) => setChannel(e.target.value)} placeholder="For example signed form" autoComplete="off" />
            </div>
          </div>
          <label className="check" htmlFor="consent-real">
            <input id="consent-real" type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
            <span>
              The client has consented to ArthTrace processing their {covers} to prepare a tax working paper, and that consent is on record.
            </span>
          </label>
        </>
      )}
      {error && <Notice tone="bad">{error}</Notice>}
      <div className="row">
        <button type="button" className="btn primary" onClick={record} disabled={!ready || busy}>
          {busy ? <Loader2 size={14} className="spin" aria-hidden="true" /> : <ShieldCheck size={14} aria-hidden="true" />}
          {busy ? "Recording consent…" : "Record consent"}
        </button>
        {!ready && <Badge>Tick the box{synthetic ? "" : " and fill in both fields"} to record consent</Badge>}
      </div>
    </div>
  );
}
