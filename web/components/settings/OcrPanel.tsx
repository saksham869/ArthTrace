"use client";

import { CheckCircle2, Loader2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api, problemText, type OcrStatus } from "@/lib/api";
import { ocrLine } from "@/lib/ocr";
import { Loading, Notice } from "../common/ui";

type Load = { state: "loading" } | { state: "ok"; value: OcrStatus } | { state: "failed"; message: string };

// Reading scans (GET /ocr): whether Tesseract reads scanned PDFs on this computer, and if not, how to install it.
// Asked each time, so Check again shows an install at once, with no restart.
export default function OcrPanel() {
  const [load, setLoad] = useState<Load>({ state: "loading" });
  const [asking, setAsking] = useState(false);

  const read = useCallback((again: boolean) => {
    if (again) setAsking(true);
    else setLoad({ state: "loading" });
    api.ocr().then(
      (value) => setLoad({ state: "ok", value }),
      (problem) => setLoad({ state: "failed", message: problemText(problem, "The service did not say.") }),
    ).finally(() => setAsking(false));
  }, []);

  useEffect(() => {
    read(false);
  }, [read]);

  return (
    <section className="section settings-section" aria-labelledby="settings-ocr">
      <div className="section-head">
        <div>
          <h2 id="settings-ocr">Reading scans</h2>
          <p>A scanned PDF has no text of its own: ArthTrace reads it once with Tesseract, on this computer, and keeps the reading with the case for a CA to check.</p>
        </div>
      </div>
      <div className="section-body stack" aria-live="polite">
        {load.state === "loading" ? <Loading text="Asking Tesseract…" /> : null}
        {load.state === "failed" ? <Notice tone="bad">{load.message}</Notice> : null}
        {load.state === "ok" && load.value.available ? (
          <div className="ocr-ready">
            <CheckCircle2 size={16} aria-hidden="true" />
            <div>
              <p>{ocrLine(load.value)}</p>
              {load.value.tesseract ? <code className="data-path">{load.value.tesseract}</code> : null}
            </div>
          </div>
        ) : null}
        {load.state === "ok" && !load.value.available ? (
          <>
            <Notice tone="warn">{ocrLine(load.value)}</Notice>
            {load.value.installer ? (
              <p className="ocr-how">
                Install Tesseract with the Windows installer from{" "}
                <a href={load.value.installer} target="_blank" rel="noreferrer">
                  the page Tesseract&apos;s own documentation lists
                </a>
                , keeping English. ArthTrace finds it where the installer puts it, with no change to the PATH.
              </p>
            ) : (
              <p className="ocr-how">To read them, {load.value.install}.</p>
            )}
            <div className="row">
              <button type="button" className="btn" onClick={() => read(true)} disabled={asking}>
                {asking ? <Loader2 size={14} className="spin" aria-hidden="true" /> : null}
                {asking ? "Checking…" : "Check again"}
              </button>
            </div>
          </>
        ) : null}
      </div>
    </section>
  );
}
