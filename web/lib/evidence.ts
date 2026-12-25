// The evidence endpoint answers in a different shape for each kind of value. This names the shape, so
// the drawer shows each one with the view made for it; anything else shows as not understood, not guessed.
import type {
  ConversionEvidence,
  Source,
  CreditEvidence,
  DividendsEvidence,
  FigureEvidence,
  LedgerEntryEvidence,
  LedgerEvidence,
  MatchEvidence,
  ReconEvidence,
  ReconLineEvidence,
  TaxEvidence,
} from "./api";

export type Evidence =
  | { kind: "figure"; body: FigureEvidence }
  | { kind: "match"; body: MatchEvidence }
  | { kind: "dividends"; body: DividendsEvidence }
  | { kind: "conversion"; body: ConversionEvidence }
  | { kind: "credit"; body: CreditEvidence }
  | { kind: "tax"; body: TaxEvidence }
  | { kind: "ledger"; body: LedgerEvidence }
  | { kind: "entry"; body: LedgerEntryEvidence }
  | { kind: "recon"; body: ReconEvidence }
  | { kind: "line"; body: ReconLineEvidence }
  | { kind: "unknown"; body: unknown };

const has = (body: object, ...keys: string[]) => keys.every((key) => key in body);

export function classify(body: unknown): Evidence {
  if (!body || typeof body !== "object") return { kind: "unknown", body };
  if (has(body, "matches", "next")) return { kind: "figure", body: body as FigureEvidence };
  if (has(body, "match", "trades")) return { kind: "match", body: body as MatchEvidence };
  if (has(body, "conversions", "next")) return { kind: "dividends", body: body as DividendsEvidence };
  if (has(body, "figures", "waiting_for", "lines")) return { kind: "credit", body: body as CreditEvidence };
  if (has(body, "conversion", "dividend", "rate", "treaty")) return { kind: "tax", body: body as TaxEvidence };
  if (has(body, "conversion", "dividend", "rate")) return { kind: "conversion", body: body as ConversionEvidence };
  if (has(body, "entries", "next")) return { kind: "ledger", body: body as LedgerEvidence };
  if (has(body, "entry", "balance")) return { kind: "entry", body: body as LedgerEntryEvidence };
  if (has(body, "said", "bank") && ("ledger" in body || "report" in body)) return { kind: "line", body: body as ReconLineEvidence };
  if (has(body, "lines", "next")) return { kind: "recon", body: body as ReconEvidence };
  return { kind: "unknown", body };
}

// Is a figure the first level (it lists records) or a record (it shows one, with its source)?
export function level(kind: Evidence["kind"]): "figure" | "record" | "unknown" {
  if (kind === "figure" || kind === "dividends" || kind === "credit" || kind === "ledger" || kind === "recon") return "figure";
  if (kind === "unknown") return "unknown";
  return "record";
}

// A dividend's lines in its file, as the source panel shows them. Where the statement lists the tax on a row of
// its own, the row that gave the tax follows the dividend's, with how the two were paired.
export const OWN_ROW = "The statement lists the tax on a row of its own, paired with the dividend by its pay date, ISIN and currency.";

export function dividendLines(dividend: { source: Source; tax_source?: Source }, title: string): { title: string; source: Source }[] {
  if (!dividend.tax_source) return [{ title, source: dividend.source }];
  return [
    { title: "The dividend as the statement has it", source: dividend.source },
    { title: "The tax withheld on it, on a row of its own", source: dividend.tax_source },
  ];
}
