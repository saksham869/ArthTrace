"use client";

import { RefreshCw } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api, type CaseRecord, type FirmRules, type Run } from "@/lib/api";
import { plural } from "@/lib/format";
import { awaitingRules, changedSince, changeText, rulesHref } from "@/lib/rules";
import { Notice } from "../common/ui";

// What the run says about its rules, and what has changed at the firm since. The run itself never changes:
// a sign-off recorded after it shows on the case's next run, which this offers to make.
export default function RulesNotice({ run, kase, newest, onRunAgain }: { run: Run; kase: CaseRecord | null; newest: boolean; onRunAgain: () => Promise<void> }) {
  const [firm, setFirm] = useState<FirmRules | null>(null);
  const [busy, setBusy] = useState(false);
  const firmRef = kase?.firm_ref ?? null;

  useEffect(() => {
    if (!firmRef) return;
    const controller = new AbortController();
    api.firmRules(firmRef, controller.signal).then(setFirm, () => setFirm(null)); // the notice is a help, never a failure
    return () => controller.abort();
  }, [firmRef, run.id]);

  const changes = firm && newest ? changedSince(run.rules ?? [], firm) : [];
  const waiting = awaitingRules(run);

  async function again() {
    setBusy(true);
    try {
      await onRunAgain();
    } finally {
      setBusy(false);
    }
  }

  if (changes.length) {
    return (
      <Notice tone="warn">
        <span className="stack" style={{ gap: 8 }}>
          <span>
            <strong>The firm&apos;s sign-offs changed after this run.</strong> {changes.map(changeText).join("; ")}. Run the case again for a run that
            matches; this run stays as it was.
          </span>
          <span className="row">
            <button type="button" className="btn sm" onClick={again} disabled={busy}>
              <RefreshCw size={14} aria-hidden="true" /> {busy ? "Running…" : "Run again"}
            </button>
            <Link href={rulesHref(firmRef)} className="small">
              Rules for {firmRef}
            </Link>
          </span>
        </span>
      </Notice>
    );
  }
  if (!waiting.length) return null;
  return (
    <Notice tone="info">
      {plural(waiting.length, "rule")} this run applied {waiting.length === 1 ? "awaits" : "await"} a CA&apos;s sign-off:{" "}
      <span className="mono">{waiting.map((rule) => `${rule.id} ${rule.version}`).join(", ")}</span>.{" "}
      <Link href={rulesHref(firmRef, waiting[0])}>Review and confirm {waiting.length === 1 ? "it" : "them"}</Link>
      {firmRef ? ` for ${firmRef}` : ""}; each case&apos;s next run records the sign-off.
    </Notice>
  );
}
