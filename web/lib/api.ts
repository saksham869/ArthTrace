// The service API (service/README.md). Every call goes to the local service; nothing leaves the laptop.
export const API = process.env.NEXT_PUBLIC_ARTH_API ?? "http://127.0.0.1:8000";

export const FNO = "itr3_fno";
export const DIVIDENDS = "fsi_dividends";
export const LEDGER = "funds_ledger";
export const RECON = "ledger_bank";

// A figure only the CA can give a workflow, such as the rate of Indian tax for the foreign tax credit.
export type CaInputSpec = { name: string; pattern: string; label: string; help: string; unit: string };

export type Workflow = {
  id: string;
  version: string;
  title: string;
  reads: string;
  inputs: string[];
  references: string[];
  ca_inputs?: CaInputSpec[];
};

export type Figure = {
  id: string;
  field: string;
  label: string;
  amount: string; // a foreign tax credit that waits for the CA's inputs has none (null)
  entries?: number | null; // a funds ledger figure: how many entries it adds up, where it adds any
  rule: string;
  awaiting_ca_confirmation: boolean;
};

// What a funds ledger run says about its statement.
export type Statement = {
  currency: string;
  period: { from: string; to: string };
  dates: { first: string; last: string };
  other_codes: string[];
};

export type Run = {
  id: string;
  status: string;
  case_id: string;
  origin: "real" | "synthetic";
  workflow: { id: string; version: string };
  created_at: string;
  engine: string;
  manifest_sha256: string;
  counts: Record<string, number>;
  exceptions_by_code: Record<string, number>;
  figures: Figure[];
  references: { kind: string; sha256: string }[];
  formula_check: { status: string; checked: number; problems: string[] };
  decisions: { exception_id: string; decision: string; note: string; reviewer_ref: string }[];
  statement?: Statement; // funds ledger runs only
  ca_inputs?: Record<string, string>; // the CA's inputs this run recorded
  foreign_tax?: ForeignTax; // dividend runs: the credit for tax withheld abroad
};

// The foreign tax credit for one country, or for all of them: null where it waits for a CA input.
export type CountryCredit = {
  dividends: number;
  income_inr: string;
  foreign_tax_inr: string;
  treaty_rate?: string | null;
  creditable_inr: string | null;
  above_treaty_inr: string | null;
  indian_tax_inr: string | null;
  credit_inr: string | null;
};

export type CreditStatement = {
  form: string;
  law: string;
  due: string;
  accountant_threshold: string | null;
  accountant_needed_for_these: boolean | null;
};

export type ForeignTax = CountryCredit & {
  indian_tax_rate: string | null;
  by_country: Record<string, CountryCredit>;
  waiting_for: string[];
  rates_from_an_earlier_date: number;
  statement: CreditStatement;
};

export type Leg = { trade: string; date: string; price: string };

export type Match = {
  id: string;
  bucket: string;
  group: string;
  instrument_key: string;
  quantity: number;
  buy: Leg;
  sell: Leg;
  opened_by: string;
  closing_trade: string;
  pnl: string;
  holding_days: number | null;
  term: string | null;
};

export type Rule = { id: string; version: string; params_sha256: string; ca_confirmed: boolean };

// Where a value sits in its file: a CSV's row, or a PDF's page and line (row is then the line).
export type Source = { file: string; page: number | null; row: number; cells: Record<string, string> };

export type TradeEvidence = {
  trade: Record<string, string | number | null> & { id: string; side: string; trade_id: string };
  source: Source;
};

export type FigureEvidence = {
  value: { id: string; field: string; label: string; amount: string };
  rule: Rule;
  awaiting_ca_confirmation: boolean;
  matches: Match[];
  next: string[];
};

export type MatchEvidence = {
  value: { id: string; field: string; label: string; amount: string };
  rule: Rule;
  awaiting_ca_confirmation: boolean;
  match: Match;
  trades: TradeEvidence[];
};

export type Amount = { amount: string; currency: string };

export type Conversion = {
  id: string;
  original: Amount;
  converted: Amount;
  rate: { base: string; quote: string; on: string; value: string };
  specified_date: string;
  rate_date: string;
  note: string;
  rupees: string;
  dividend: { pay_date: string; payer: string; isin: string; country: string; gross: Amount; tax_withheld: Amount };
};

export type DividendsEvidence = {
  value: { id: string; field: string; label: string; amount: string };
  rules: Rule[];
  awaiting_ca_confirmation: boolean;
  conversions: Conversion[];
  next: string[];
};

export type ConversionEvidence = {
  value: { id: string; field: string; label: string; amount: string };
  rule: Rule;
  awaiting_ca_confirmation: boolean;
  conversion: Conversion;
  dividend: { record: Record<string, unknown>; source: Source };
  rate: { file: string; row: number; date: string; value: string };
};

// One dividend's tax as a credit's evidence lists it: converted under FTC, and capped at the treaty rate.
export type CreditLine = {
  country: string;
  pay_date: string;
  currency: string;
  gross: string;
  withheld: string;
  treaty_rate: string | null;
  allowed: string | null;
  creditable: string | null;
  income_rupees: string;
  rupees: string;
  creditable_rupees: string | null;
  conversion: Omit<Conversion, "rupees" | "dividend">;
  dividend: Conversion["dividend"];
};

export type CreditEvidence = {
  value: { id: string; field: string; label: string; amount: string | null };
  rules: Rule[];
  awaiting_ca_confirmation: boolean;
  figures: CountryCredit;
  indian_tax_rate: string | null;
  waiting_for: string[];
  statement: CreditStatement;
  lines: CreditLine[];
  next: string[];
};

export type TaxEvidence = ConversionEvidence & {
  treaty: { treaty_rate: string | null; allowed: string | null; creditable: string | null; creditable_rupees: string | null };
};

// One funds ledger entry as a figure's evidence lists it: the balance printed after it, and the balance
// its entries give (the balance before it, plus its credit, less its debit).
export type LedgerLine = {
  id: string;
  sequence: number;
  traded: string;
  settled: string;
  kind: string;
  code: string;
  entry_type: string;
  reference: string;
  voucher: string;
  credit: string;
  debit: string;
  balance: string;
  expected_balance: string;
  page: number;
  line: number;
};

export type LedgerEvidence = {
  value: { id: string; field: string; label: string; amount: string };
  rule: Rule;
  awaiting_ca_confirmation: boolean;
  entries: LedgerLine[];
  next: string[];
};

export type LedgerEntryEvidence = {
  value: { id: string; field: string; label: string; amount: string };
  rule: Rule;
  awaiting_ca_confirmation: boolean;
  entry: { record: Record<string, unknown>; source: Source };
  balance: { before: string; before_is: string; credit: string; debit: string; expected: string; printed: string; difference: string };
};

// A line of the funds ledger (a deposit or withdrawal) or of the bank statement, with its status in the
// reconciliation and its place in its own statement.
export type ReconItem = {
  id: string;
  sequence: number;
  status: string; // matched, missing from the bank, ambiguous, or (a bank line) not matched
  link: string | null;
  place: Source;
  entry?: string; // a ledger entry
  kind?: string;
  traded?: string;
  amount?: string;
  line?: string; // a bank line
  posted?: string;
  narration?: string;
  debit?: string;
  credit?: string;
};

export type ReconEvidence = {
  value: { id: string; field: string; label: string; amount: string };
  rule: Rule;
  awaiting_ca_confirmation: boolean;
  lines: ReconItem[];
  next: string[];
};

export type ReconLineEvidence = {
  value: { id: string; field: string; label: string; amount: string };
  rule: Rule;
  awaiting_ca_confirmation: boolean;
  status: string;
  said: string;
  link: { id: string; kind: string; left_total: string; right_total: string; difference: string } | null;
  ledger: ReconItem[];
  bank: ReconItem[];
};

// A copy of a duplicate dividend, as exception E4 lists it.
export type Copy = { record: string; document_sha256: string; page: number | null; row: number };

// A line an exception points at, such as the two lines of a balance that breaks (E3).
export type Place = Copy & { role: string };

export type Exception = {
  id: string;
  code: string;
  severity: string;
  detail: Record<string, unknown> & {
    what?: string;
    copies?: Copy[];
    lines?: Place[];
    excluded?: string[]; // set aside while the exception is open, accepted or noted
    excluded_if_rejected?: string[]; // set aside instead if the CA rejects it (none: every copy counts)
  };
  record_ids: string[];
  status: string;
  set_aside?: string[]; // what this run sets aside for it, after the CA's decision
};

export type StoredFile = {
  name: string;
  sha256: string;
  size: number;
  unlocked_from?: { sha256: string; size: number }; // a locked PDF, kept as its unlocked copy
};

export type CaseRecord = {
  id: string;
  firm_ref: string;
  case_ref: string;
  tax_year: string;
  origin: "real" | "synthetic";
  workflow: string;
  documents: StoredFile[];
  references: Record<string, StoredFile>;
  ca_inputs?: Record<string, string>; // what the CA has given; the next run records it
};

export async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, init);
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      if (body?.detail) detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      // not JSON; keep the status line
    }
    throw new ApiError(response.status, detail);
  }
  return (await response.json()) as T;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export function post<T>(path: string, body?: unknown): Promise<T> {
  return call<T>(path, {
    method: "POST",
    headers: body === undefined ? undefined : { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 2 });

// For people only: the API keeps exact decimals as strings.
export function inr(amount: string | number): string {
  return rupees.format(Number(amount));
}

// An amount in the currency it was paid in, as the file wrote it: "USD 123.45".
export function money(value: Amount): string {
  return `${value.currency} ${value.amount}`;
}

export function place(source: { page: number | null; row: number }): string {
  return source.page === null ? `row ${source.row}` : `page ${source.page}, line ${source.row}`;
}

export function shortId(id: string): string {
  return id.slice(0, 12);
}
