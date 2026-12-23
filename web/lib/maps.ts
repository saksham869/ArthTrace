// Statement maps on the screens. A CA writes down, once, how a bank's own download is laid out, and the
// engine reads every file in that layout from then on (engine/arth_engine/kernel/maps.py). This file only
// builds the map from the CA's choices and says what is still missing. The engine checks every part, tries
// the map on the file and refuses what it cannot read. Nothing here guesses: the CA picks each column and
// each format.

import type { MapPreview, PreviewRow, StatementMapJson, StoredMap, Workflow } from "./api";

export const BANK_KIND = "bank.statement";

export type FieldSpec = { field: string; label: string; help: string };

// What a map of a bank statement names (packs/banking/adapters/bank_map.py).
export const BANK_FIELDS: { required: FieldSpec[]; optional: FieldSpec[]; two: FieldSpec[]; one: FieldSpec[] } = {
  required: [
    { field: "date", label: "Date", help: "The day the bank posted the line." },
    { field: "narration", label: "Narration", help: "The bank's words for the line." },
    { field: "balance", label: "Balance", help: "The balance after the line." },
  ],
  optional: [
    { field: "value_date", label: "Value date", help: "Only if the bank prints one." },
    { field: "reference", label: "Reference", help: "A cheque or reference number, if printed." },
  ],
  two: [
    { field: "debit", label: "Debit", help: "Money out of the account." },
    { field: "credit", label: "Credit", help: "Money into the account." },
  ],
  one: [
    { field: "amount", label: "Amount", help: "Each line's amount, in one column." },
    { field: "side", label: "Debit or credit", help: "The column that says which way the amount went." },
  ],
};

export const MAP_ID = /^[a-z0-9][a-z0-9._-]{0,62}$/;
export const CA_REFERENCE = /^[A-Za-z0-9._-]{1,32}$/; // the engine's rule: no spaces, so never a name
export const CURRENCY = /^[A-Z]{3}$/;
const MAX_TITLES = 100;
const MAX_TITLE = 200;
export const MAX_SIDES = 6;

export type Side = "" | "debit" | "credit";

export type MapDraft = {
  headerRow: number | null; // the file's row number of the header, as a person finds it
  columns: Record<string, string>; // field → the header title of its column; "" or absent = none
  amounts: "two" | "one"; // debit and credit columns, or one amount column and a side column
  sides: Record<string, Side>; // each marker the side column prints → what it means
  dates: string;
  numbers: string;
  order: string;
  end: string; // the text that starts the first row after the lines, or ""
  marks: boolean; // balances are printed with Cr or Dr after them
  title: string;
  id: string; // "" = made from the title
  currency: string;
};

export function emptyDraft(): MapDraft {
  return { headerRow: null, columns: {}, amounts: "two", sides: {}, dates: "", numbers: "", order: "", end: "", marks: false, title: "", id: "", currency: "INR" };
}

// A row's cells as a map compares a header: each title trimmed, empty cells at the end dropped.
export function titlesOf(cells: string[]): string[] {
  const titles = cells.map((cell) => cell.trim());
  while (titles.length && !titles[titles.length - 1]) titles.pop();
  return titles;
}

// A column title as the engine compares it: spaces and capitals aside.
export function titleKey(text: string): string {
  return text.replace(/\s+/g, "").toLowerCase();
}

// How a person finds a column: Excel's letters in a workbook (A, B, … Z, AA), a number in a CSV file.
export function columnName(index: number, form: "csv" | "xlsx"): string {
  if (form === "csv") return String(index + 1);
  let name = "";
  for (let n = index + 1; n > 0; n = Math.floor((n - 1) / 26)) name = String.fromCharCode(65 + ((n - 1) % 26)) + name;
  return name;
}

// Why the row at this place in the preview cannot be a map's header, or "" when it can. The engine checks
// the same when the map is tried, and more.
export function headerProblem(preview: MapPreview, index: number): string {
  const row = preview.rows[index];
  if (!row) return "That row is not in the preview.";
  if (index >= preview.max_preamble) {
    return `Row ${row.row} is not among the file's first ${preview.max_preamble} rows with text, where a map looks for its header.`;
  }
  if (row.cut) return `Row ${row.row} has a cell longer than a column title can be.`;
  const titles = titlesOf(row.cells);
  if (titles.length > MAX_TITLES) return `Row ${row.row} has more than ${MAX_TITLES} columns; a map's header has at most ${MAX_TITLES}.`;
  const blank = titles.findIndex((title) => !title);
  if (blank >= 0) {
    return `Column ${columnName(blank, preview.form)} of row ${row.row} has no title, and a map needs a title on every column up to the last.`;
  }
  if (titles.some((title) => title.length > MAX_TITLE)) return `A title in row ${row.row} is longer than ${MAX_TITLE} characters.`;
  const keys = titles.map(titleKey);
  const again = keys.findIndex((key, at) => keys.indexOf(key) !== at);
  if (again >= 0) return `Row ${row.row} has two columns titled ${titles[keys.indexOf(keys[again])]}, which a map cannot tell apart.`;
  return "";
}

// A map id from its title: lower-case letters and digits, joined by dashes.
export function mapIdFrom(title: string): string {
  return title
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+/, "")
    .slice(0, 63)
    .replace(/-+$/, "");
}

export function idOf(draft: MapDraft): string {
  return draft.id.trim() || mapIdFrom(draft.title);
}

// The fields the form asks for, in its order, for the chosen way of writing amounts.
export function fieldsFor(draft: Pick<MapDraft, "amounts">): FieldSpec[] {
  return [...BANK_FIELDS.required, ...BANK_FIELDS.optional, ...(draft.amounts === "two" ? BANK_FIELDS.two : BANK_FIELDS.one)];
}

// The map the CA's choices make, in the engine's format. Only fields given a column are named, and only for
// the chosen way of writing amounts; markers a CA left unset are not sent.
export function buildMap(draft: MapDraft, header: string[], version: number, format: string): StatementMapJson {
  const columns: Record<string, string> = {};
  for (const spec of fieldsFor(draft)) {
    const title = draft.columns[spec.field] ?? "";
    if (title) columns[spec.field] = title;
  }
  const map: StatementMapJson = {
    format,
    id: idOf(draft),
    version,
    kind: BANK_KIND,
    title: draft.title.trim(),
    currency: draft.currency.trim().toUpperCase(),
    header,
    columns,
    dates: draft.dates,
    numbers: draft.numbers,
    order: draft.order,
  };
  const end = draft.end.trim();
  if (end) map.end = [end];
  if (draft.marks) map.balance_marks = { Cr: "plus", Dr: "minus" };
  if (draft.amounts === "one") {
    map.sides = Object.fromEntries(Object.entries(draft.sides).filter(([, side]) => side !== ""));
  }
  return map;
}

// What the form still needs before the map can be tried, in plain words; empty when nothing is missing.
export function stillNeeded(draft: MapDraft): string[] {
  const needed: string[] = [];
  if (draft.headerRow === null) return ["the header row"];
  for (const spec of fieldsFor(draft).filter((item) => !BANK_FIELDS.optional.includes(item))) {
    if (!draft.columns[spec.field]) needed.push(`a column for ${spec.label}`);
  }
  const chosen = fieldsFor(draft)
    .map((spec) => draft.columns[spec.field] ?? "")
    .filter(Boolean);
  const twice = chosen.find((title, at) => chosen.indexOf(title) !== at);
  if (twice) needed.push(`one field for ${twice}: it is chosen for two`);
  if (draft.amounts === "one" && draft.columns.side) {
    const meant = new Set(Object.values(draft.sides));
    if (!meant.has("debit") || !meant.has("credit")) needed.push("which markers mean debit and which credit");
  }
  if (!draft.dates) needed.push("the date format");
  if (!draft.numbers) needed.push("the number style");
  if (!draft.order) needed.push("the order of the lines");
  if (!draft.title.trim()) needed.push("a title for the map");
  else if (!MAP_ID.test(idOf(draft))) needed.push("a map id of lower-case letters, digits, dots, dashes and underscores");
  if (!CURRENCY.test(draft.currency.trim().toUpperCase())) needed.push("the account's three-letter currency");
  return needed;
}

// The rows under the header that a map reads as lines: a repeat of the header is passed over, and the table
// ends at a row whose first cell starts with the end text, as the engine reads it.
function linesUnder(preview: MapPreview, headerIndex: number, end: string): PreviewRow[] {
  const header = preview.rows[headerIndex];
  if (!header) return [];
  const wanted = titlesOf(header.cells).map(titleKey).join("\u0000");
  const marker = titleKey(end);
  const lines: PreviewRow[] = [];
  for (const row of preview.rows.slice(headerIndex + 1)) {
    if (titlesOf(row.cells).map(titleKey).join("\u0000") === wanted) continue;
    const first = titleKey(row.cells.find((cell) => cell.trim()) ?? "");
    if (marker && first.startsWith(marker)) break;
    lines.push(row);
  }
  return lines;
}

// The first few values in a column under the header, to show beside the field it is chosen for.
export function samplesUnder(preview: MapPreview, headerIndex: number, column: number, end = "", count = 3): string[] {
  if (column < 0) return [];
  const found: string[] = [];
  for (const row of linesUnder(preview, headerIndex, end)) {
    const value = (row.cells[column] ?? "").trim();
    if (value) found.push(value);
    if (found.length === count) break;
  }
  return found;
}

// The markers a side column prints, each once (the engine compares them with capitals aside), and whether
// there are more than a map can name.
export function markersUnder(preview: MapPreview, headerIndex: number, column: number, end = ""): { markers: string[]; more: boolean } {
  const markers: string[] = [];
  const seen = new Set<string>();
  if (column < 0) return { markers, more: false };
  for (const row of linesUnder(preview, headerIndex, end)) {
    const value = (row.cells[column] ?? "").trim();
    if (!value || seen.has(value.toLowerCase())) continue;
    seen.add(value.toLowerCase());
    if (markers.length === MAX_SIDES) return { markers, more: true };
    markers.push(value);
  }
  return { markers, more: false };
}

// The text a row starts with, for "the table ends here".
export function firstText(row: PreviewRow): string {
  return (row.cells.find((cell) => cell.trim()) ?? "").trim();
}

// The newest recorded version of a map, withdrawn or not, and the version the next one must be.
export function newestVersion(history: StoredMap[], id: string): StoredMap | undefined {
  return history.filter((item) => item.id === id).sort((a, b) => b.version - a.version)[0];
}

export function nextVersion(history: StoredMap[], id: string): number {
  return (newestVersion(history, id)?.version ?? 0) + 1;
}

// Whether a refused upload is one a CA could map: a CSV file or a workbook in a workflow that reads maps,
// refused because no reader knows its layout. The service's refusals carry words only (API_GAPS.md, 5).
export function canTeach(workflow: Pick<Workflow, "maps">, filename: string, status: number, message: string): boolean {
  return Boolean(workflow.maps?.includes(BANK_KIND)) && /\.(csv|xlsx)$/i.test(filename) && status === 422 && /is not a file ArthTrace reads/.test(message);
}

// Where a recorded version stands: the firm reads with the newest version of each map unless it was withdrawn.
export type VersionState = { state: "in use" } | { state: "withdrawn"; at: string } | { state: "replaced"; by: number };

export function versionState(history: StoredMap[], item: StoredMap): VersionState {
  if (item.withdrawn_at) return { state: "withdrawn", at: item.withdrawn_at };
  const newest = newestVersion(history, item.id);
  return newest && newest.version > item.version ? { state: "replaced", by: newest.version } : { state: "in use" };
}

// A map in plain words, part by part, for a CA reviewing it.
export function describeMap(map: StatementMapJson): [string, string][] {
  const labels = new Map([...BANK_FIELDS.required, ...BANK_FIELDS.optional, ...BANK_FIELDS.two, ...BANK_FIELDS.one].map((spec) => [spec.field, spec.label]));
  const fields = [...labels.keys()].filter((field) => map.columns[field]).map((field): [string, string] => [labels.get(field) ?? field, map.columns[field]]);
  const marks = Object.entries(map.balance_marks ?? {}).map(([mark, sign]) => `${mark} ${sign}`);
  const sides = Object.entries(map.sides ?? {}).map(([marker, side]) => `${marker} ${side}`);
  return [
    ...fields,
    ["Dates", map.dates],
    ["Numbers", map.numbers],
    ["Order", map.order],
    ["Table ends at", map.end?.length ? `a row starting ${map.end.join(" or ")}` : "the file's end"],
    ...(marks.length ? [["Balance marks", marks.join(", ")] as [string, string]] : []),
    ...(sides.length ? [["Side marks", sides.join(", ")] as [string, string]] : []),
    ["Currency", map.currency],
    ["Header", map.header.join(" · ")],
  ];
}
