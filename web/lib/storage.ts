// Cases opened in this browser, kept here only: the Rules and Maps pages take the most recent one's firm when no
// firm reference is saved. The Cases page lists every case from the service (GET /cases).
// Only references are kept: the case id, the firm and client references, the tax year, the workflow
// and the last run id. Never documents, figures, names, PANs, passwords or consent records.

export type RecentCase = {
  case_id: string;
  firm_ref: string;
  case_ref: string;
  tax_year: string;
  workflow: string;
  last_run_id: string | null;
};

type KeyValue = Pick<Storage, "getItem" | "setItem" | "removeItem">;

export const RECENT_KEY = "arthtrace.recent-cases.v1";
export const THEME_KEY = "arthtrace.theme";
const LIMIT = 20;

function browserStorage(): KeyValue | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null; // storage switched off: the app works without it
  }
}

const ID = /^[0-9a-f]{16}$/;

function valid(item: unknown): item is RecentCase {
  if (!item || typeof item !== "object") return false;
  const entry = item as Record<string, unknown>;
  return (
    typeof entry.case_id === "string" &&
    ID.test(entry.case_id) &&
    ["firm_ref", "case_ref", "tax_year", "workflow"].every((key) => typeof entry[key] === "string") &&
    (entry.last_run_id === null || (typeof entry.last_run_id === "string" && ID.test(entry.last_run_id)))
  );
}

function only(entry: RecentCase): RecentCase {
  const { case_id, firm_ref, case_ref, tax_year, workflow, last_run_id } = entry;
  return { case_id, firm_ref, case_ref, tax_year, workflow, last_run_id };
}

export function readRecent(storage: KeyValue | null = browserStorage()): RecentCase[] {
  if (!storage) return [];
  try {
    const parsed: unknown = JSON.parse(storage.getItem(RECENT_KEY) ?? "[]");
    return Array.isArray(parsed) ? parsed.filter(valid).map(only).slice(0, LIMIT) : [];
  } catch {
    return [];
  }
}

function write(entries: RecentCase[], storage: KeyValue | null): boolean {
  if (!storage) return false;
  try {
    storage.setItem(RECENT_KEY, JSON.stringify(entries.slice(0, LIMIT).map(only)));
    return true;
  } catch {
    return false; // full or refused: the list is a convenience, never a failure
  }
}

// Puts the case first; a run id given here becomes its last run, otherwise the last one known is kept.
export function rememberCase(
  entry: Omit<RecentCase, "last_run_id"> & { last_run_id?: string | null },
  storage: KeyValue | null = browserStorage(),
): RecentCase[] {
  const existing = readRecent(storage);
  const before = existing.find((item) => item.case_id === entry.case_id);
  const next: RecentCase = only({ ...entry, last_run_id: entry.last_run_id ?? before?.last_run_id ?? null });
  if (!valid(next)) return existing;
  const entries = [next, ...existing.filter((item) => item.case_id !== entry.case_id)];
  write(entries, storage);
  return entries.slice(0, LIMIT);
}

export function forgetCase(caseId: string, storage: KeyValue | null = browserStorage()): RecentCase[] {
  const entries = readRecent(storage).filter((item) => item.case_id !== caseId);
  write(entries, storage);
  return entries;
}

export type Theme = "light" | "dark";

export function readTheme(storage: KeyValue | null = browserStorage()): Theme | null {
  try {
    const value = storage?.getItem(THEME_KEY);
    return value === "light" || value === "dark" ? value : null;
  } catch {
    return null;
  }
}

export function writeTheme(theme: Theme, storage: KeyValue | null = browserStorage()): void {
  try {
    storage?.setItem(THEME_KEY, theme);
  } catch {
    // the theme still applies for this visit
  }
}
