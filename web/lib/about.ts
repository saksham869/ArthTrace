// This copy of ArthTrace and the tools it uses on this computer (GET /about), in the words the Settings page shows.
import type { About, FormulaCheckStatus } from "./api";
import { plural } from "./format";

export type AboutLoad = { state: "loading" } | { state: "ok"; value: About } | { state: "failed"; message: string };

export function versionLine(about: About): string {
  if (about.arthtrace) return `ArthTrace ${about.arthtrace}`;
  if (about.commit) return "ArthTrace, built with no version named";
  return "ArthTrace, run from the code rather than a release";
}

// The commit a build was made from, cut to the seven characters GitHub shows; the report has all of it.
export function builtFrom(about: About): string | null {
  return about.commit ? `Built from commit ${about.commit.slice(0, 7)}` : null;
}

export function heldLine(about: About): string {
  return `${plural(about.counts.cases, "case")} and ${plural(about.counts.runs, "run")}`;
}

export function formulaLine(status: FormulaCheckStatus): string {
  if (status.available) return "Each working paper's formulas are recalculated by LibreOffice before it is handed over.";
  return `Working papers are made without the formula check on this computer: ${status.problem ?? "LibreOffice is not ready"}.`;
}

// The tools this computer is missing, by name, in the order the page lists them.
export function missingTools(about: About): string[] {
  const missing: string[] = [];
  if (!about.tools.ocr.available) missing.push("Tesseract");
  if (!about.tools.formula_check.available) missing.push("LibreOffice");
  return missing;
}

// The textarea shows the whole report with no scrolling at its usual width.
export function reportRows(report: string): number {
  return Math.max(4, report.trimEnd().split("\n").length + 1);
}
