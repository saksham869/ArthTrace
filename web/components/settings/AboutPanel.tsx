"use client";

import { Copy } from "lucide-react";
import { useRef, useState } from "react";
import { builtFrom, heldLine, reportRows, versionLine, type AboutLoad } from "@/lib/about";
import { useShell } from "../shell/AppShell";
import { Loading, Notice } from "../common/ui";

// This copy: which ArthTrace runs and on what, and the support report a firm sends when something goes wrong. The
// report is shown whole, as it is copied, so a firm sees that no client's name, reference or file is in it.
export default function AboutPanel({ load }: { load: AboutLoad }) {
  const { toast } = useShell();
  const box = useRef<HTMLTextAreaElement>(null);
  const [copyFailed, setCopyFailed] = useState(false);

  async function copy(report: string) {
    try {
      await navigator.clipboard.writeText(report);
      setCopyFailed(false);
      toast("good", "The support report is copied. Paste it into your message about the problem.");
    } catch {
      // No clipboard here, or the browser said no: the report is selected for Ctrl+C instead.
      setCopyFailed(true);
      box.current?.focus();
      box.current?.select();
    }
  }

  return (
    <section className="section settings-section" aria-labelledby="settings-about">
      <div className="section-head">
        <div>
          <h2 id="settings-about">This copy</h2>
          <p>Which ArthTrace this is, and what it runs on.</p>
        </div>
      </div>
      {load.state === "loading" ? (
        <div className="section-body">
          <Loading text="Reading this copy's version…" />
        </div>
      ) : null}
      {load.state === "failed" ? (
        <div className="section-body">
          <Notice tone="bad">{load.message}</Notice>
        </div>
      ) : null}
      {load.state === "ok" ? (
        <>
          <div className="section-body">
            <dl className="meta-grid">
              <div>
                <dt>Version</dt>
                <dd>
                  {versionLine(load.value)}
                  {builtFrom(load.value) ? <span className="about-commit">{builtFrom(load.value)}</span> : null}
                </dd>
              </div>
              <div>
                <dt>Engine</dt>
                <dd>{load.value.engine}</dd>
              </div>
              <div>
                <dt>Python</dt>
                <dd>{load.value.python}</dd>
              </div>
              <div>
                <dt>System</dt>
                <dd>
                  {load.value.system} ({load.value.machine})
                </dd>
              </div>
              <div>
                <dt>Data folder holds</dt>
                <dd>{heldLine(load.value)}</dd>
              </div>
            </dl>
          </div>
          <div className="section-body stack">
            <div className="backup-text">
              <h3>Support report</h3>
              <p>
                When something goes wrong, copy this report into your message about it. It holds versions, this
                computer&apos;s system, the tools found and how many cases there are, and never a client&apos;s name,
                reference or file, your firm&apos;s reference or your user name.
              </p>
            </div>
            <div className="row">
              <button type="button" className="btn" onClick={() => copy(load.value.report)}>
                <Copy size={14} aria-hidden="true" />
                Copy the support report
              </button>
            </div>
            <div aria-live="polite">
              {copyFailed ? (
                <Notice tone="warn">
                  This browser did not let ArthTrace copy it. The report below is selected: press Ctrl+C, or Command+C on
                  a Mac, to copy it.
                </Notice>
              ) : null}
            </div>
            <div className="field">
              <label htmlFor="support-report">The report, as it is copied</label>
              <textarea
                id="support-report"
                ref={box}
                className="report-text"
                readOnly
                spellCheck={false}
                rows={reportRows(load.value.report)}
                value={load.value.report}
              />
            </div>
          </div>
        </>
      ) : null}
    </section>
  );
}
