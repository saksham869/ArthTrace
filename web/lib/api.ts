// The service API (service/README.md). Every call goes to the local service; nothing leaves the laptop.
export const API = process.env.NEXT_PUBLIC_ARTH_API ?? "http://127.0.0.1:8000";

export type Figure = {
  id: string;
  field: string;
  label: string;
  amount: string;
  rule: string;
  awaiting_ca_confirmation: boolean;
};

export type Run = {
  id: string;
  status: string;
  case_id: string;
  origin: "real" | "synthetic";
  created_at: string;
  engine: string;
  manifest_sha256: string;
  counts: Record<string, number>;
  exceptions_by_code: Record<string, number>;
  figures: Figure[];
  formula_check: { status: string; checked: number; problems: string[] };
  decisions: { exception_id: string; decision: string; note: string; reviewer_ref: string }[];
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

export type TradeEvidence = {
  trade: Record<string, string | number | null> & { id: string; side: string; trade_id: string };
  source: { file: string; page: number | null; row: number; cells: Record<string, string> };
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

export type Exception = {
  id: string;
  code: string;
  severity: string;
  detail: Record<string, unknown> & { what?: string };
  record_ids: string[];
  status: string;
};

export type CaseRecord = {
  id: string;
  firm_ref: string;
  case_ref: string;
  tax_year: string;
  origin: "real" | "synthetic";
  documents: { name: string; sha256: string; size: number }[];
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

export function shortId(id: string): string {
  return id.slice(0, 12);
}
