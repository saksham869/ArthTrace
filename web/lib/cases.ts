// Every case in the data folder (GET /cases), as the Cases page lists it: each case's next step, and the
// filters a CA narrows the list with, kept in the page's address so Back returns to the same list.
import type { CaseBrief } from "./api";

export type Step = "consent" | "files" | "run" | "decide" | "done";
export type CaseStatus = { step: Step; label: string; tone: "good" | "warn" | "neutral" };

// What the case needs next, in the order a case is made: consent, its files, a run, then the CA's decisions.
export function caseStatus(brief: CaseBrief): CaseStatus {
  if (!brief.consent) return { step: "consent", label: "Needs consent", tone: "neutral" };
  if (brief.documents === 0) return { step: "files", label: "Needs source files", tone: "neutral" };
  if (!brief.latest_run) return { step: "run", label: "Not run yet", tone: "neutral" };
  const open = brief.open_exceptions ?? 0;
  if (open > 0) return { step: "decide", label: `${open} ${open === 1 ? "exception" : "exceptions"} to decide`, tone: "warn" };
  return { step: "done", label: brief.exceptions ? "Every exception decided" : "No exceptions", tone: "good" };
}

export type CaseFilters = { q: string; firm: string; workflow: string; year: string; status: string; origin: string };

export const NO_FILTERS: CaseFilters = { q: "", firm: "", workflow: "", year: "", status: "", origin: "" };

// The Status filter's choices: a value, the steps it keeps, and its words.
export const STATUS_CHOICES: { value: string; steps: Step[]; label: string }[] = [
  { value: "decide", steps: ["decide"], label: "Exceptions to decide" },
  { value: "run", steps: ["run"], label: "Not run yet" },
  { value: "setup", steps: ["consent", "files"], label: "Needs consent or files" },
  { value: "done", steps: ["done"], label: "Nothing open" },
];

const KEYS = Object.keys(NO_FILTERS) as (keyof CaseFilters)[];

export function readFilters(params: URLSearchParams): CaseFilters {
  return Object.fromEntries(KEYS.map((key) => [key, params.get(key)?.trim() ?? ""])) as CaseFilters;
}

// "?q=SYN&year=2025-26", or "" when nothing narrows the list.
export function filterQuery(filters: CaseFilters): string {
  const params = new URLSearchParams();
  for (const key of KEYS) if (filters[key].trim()) params.set(key, filters[key].trim());
  const query = params.toString();
  return query ? `?${query}` : "";
}

export function filtering(filters: CaseFilters): boolean {
  return KEYS.some((key) => filters[key].trim() !== "");
}

export function matches(brief: CaseBrief, filters: CaseFilters): boolean {
  const q = filters.q.trim().toLowerCase();
  if (q && !brief.case_ref.toLowerCase().includes(q) && !brief.id.startsWith(q)) return false;
  if (filters.firm && brief.firm_ref !== filters.firm) return false;
  if (filters.workflow && brief.workflow !== filters.workflow) return false;
  if (filters.year && brief.tax_year !== filters.year) return false;
  if (filters.origin && brief.origin !== filters.origin) return false;
  const status = STATUS_CHOICES.find((choice) => choice.value === filters.status);
  return !status || status.steps.includes(caseStatus(brief).step);
}

// The values each filter can take, from the cases themselves: firms and years sorted, newest year first.
export function choices(cases: CaseBrief[]): { firms: string[]; workflows: string[]; years: string[]; origins: string[] } {
  // A new array each time, sorted in place: older browsers on firms' computers lack toSorted.
  const distinct = (pick: (brief: CaseBrief) => string) => [...new Set(cases.map(pick))].sort((a, b) => a.localeCompare(b));
  return {
    firms: distinct((brief) => brief.firm_ref),
    workflows: distinct((brief) => brief.workflow),
    years: distinct((brief) => brief.tax_year).reverse(),
    origins: distinct((brief) => brief.origin),
  };
}
