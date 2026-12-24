"use client";

import { CheckCircle2, Loader2 } from "lucide-react";
import type { ReactNode } from "react";
import { formulaLine, missingTools, type AboutLoad } from "@/lib/about";
import type { About } from "@/lib/api";
import { ocrLine } from "@/lib/ocr";
import { Loading, Notice } from "../common/ui";

type Tool = { id: string; title: string; use: string; available: boolean; line: string; path: string | null; how: ReactNode };

// Tools on this computer: Tesseract, to read scans, and LibreOffice, to recalculate each working paper's formulas.
// Each is found where its installer puts it; Check again asks again, so an install shows at once, with no restart.
export default function ToolsPanel({ load, asking, onCheck }: { load: AboutLoad; asking: boolean; onCheck: () => void }) {
  return (
    <section className="section settings-section" aria-labelledby="settings-tools">
      <div className="section-head">
        <div>
          <h2 id="settings-tools">Tools on this computer</h2>
          <p>ArthTrace uses two free programs when this computer has them, and finds each where its installer puts it.</p>
        </div>
      </div>
      <div className="section-body stack" aria-live="polite">
        {load.state === "loading" ? <Loading text="Looking for Tesseract and LibreOffice…" /> : null}
        {load.state === "failed" ? <Notice tone="bad">{load.message}</Notice> : null}
        {load.state === "ok" ? (
          <ul className="tool-list">
            {tools(load.value).map((tool) => (
              <li key={tool.id} className="tool">
                <h3>{tool.title}</h3>
                <p className="tool-use">{tool.use}</p>
                {tool.available ? (
                  <div className="tool-ready">
                    <CheckCircle2 size={16} aria-hidden="true" />
                    <div>
                      <p>{tool.line}</p>
                      {tool.path ? <code className="data-path">{tool.path}</code> : null}
                    </div>
                  </div>
                ) : (
                  <>
                    <Notice tone="warn">{tool.line}</Notice>
                    <p className="tool-how">{tool.how}</p>
                  </>
                )}
              </li>
            ))}
          </ul>
        ) : null}
        {load.state === "failed" || (load.state === "ok" && missingTools(load.value).length > 0) ? (
          <div className="row">
            <button type="button" className="btn" onClick={onCheck} disabled={asking}>
              {asking ? <Loader2 size={14} className="spin" aria-hidden="true" /> : null}
              {asking ? "Checking…" : "Check again"}
            </button>
          </div>
        ) : null}
      </div>
    </section>
  );
}

function tools(about: About): Tool[] {
  const { ocr, formula_check: check } = about.tools;
  return [
    {
      id: "ocr",
      title: "Reading scans",
      use: "Tesseract reads a scanned PDF once, on this computer, and the reading is kept with the case for a CA to check.",
      available: ocr.available,
      line: ocrLine(ocr),
      path: ocr.tesseract,
      how: ocr.installer ? (
        <>
          Install Tesseract with the Windows installer from{" "}
          <a href={ocr.installer} target="_blank" rel="noreferrer">
            the page Tesseract&apos;s own documentation lists
          </a>
          , keeping English. ArthTrace finds it where the installer puts it, with no change to the PATH.
        </>
      ) : (
        <>To read them, {ocr.install}.</>
      ),
    },
    {
      id: "formulas",
      title: "Checking working papers",
      use: "LibreOffice recalculates each working paper's formulas before it is handed over, so a formula that disagrees with the engine's figure is caught.",
      available: check.available,
      line: formulaLine(check),
      path: check.program,
      how: check.installer ? (
        <>
          Install LibreOffice with the Windows installer from{" "}
          <a href={check.installer} target="_blank" rel="noreferrer">
            LibreOffice&apos;s download page
          </a>
          . ArthTrace finds it where the installer puts it, with no change to the PATH.
        </>
      ) : (
        <>To check them, {check.install}.</>
      ),
    },
  ];
}
