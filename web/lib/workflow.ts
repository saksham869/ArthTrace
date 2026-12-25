// What the screens need to know about workflows beyond what GET /workflows says. Nothing here computes a
// figure: it words things for people, decides what a case still lacks, and groups the service's figures.
import { AIS, DIVIDENDS, FNO, LEDGER, PAYMENTS, RECON, SETTLEMENTS, TDS, type CaInputSpec, type CaseRecord, type Figure, type Workflow } from "./api";

// What a workflow's consent covers, in the client's words, and the data category the service records.
export const CONSENT: Record<string, { words: string; categories: string[] }> = {
  [FNO]: { words: "broker statements (tradebooks)", categories: ["broker_statements"] },
  [DIVIDENDS]: { words: "statements of dividends received from abroad", categories: ["foreign_income_statements"] },
  [LEDGER]: { words: "funds ledger, their broker's record of their money", categories: ["broker_statements"] },
  [RECON]: { words: "funds ledger and bank statement", categories: ["broker_statements", "bank_statements"] },
  [AIS]: { words: "broker statements (tradebooks) and Annual Information Statement (AIS)", categories: ["broker_statements", "tax_statements"] },
  [TDS]: { words: "tax credit statement (Form 26AS) and bank statement", categories: ["tax_statements", "bank_statements"] },
  [SETTLEMENTS]: { words: "payment gateway's settlement report and bank statement", categories: ["gateway_settlements", "bank_statements"] },
  [PAYMENTS]: { words: "approved payments and their bank's payment report", categories: ["approved_payments", "bank_payment_reports"] },
};

// The purpose a workflow's consent must cover, as the engine's packs declare it (GET /workflows gives it too).
export const PURPOSE = "tax_working_paper";
export const PURPOSES: Record<string, { purpose: string; words: string }> = {
  [SETTLEMENTS]: { purpose: "payment_reconciliation", words: "reconciling the client's payments" },
  [PAYMENTS]: { purpose: "payment_assurance", words: "checking the client's payments against their approvals" },
};

export function purposeOf(workflow: string): { purpose: string; words: string } {
  return PURPOSES[workflow] ?? { purpose: PURPOSE, words: "a tax working paper" };
}

export type ConsentBody = {
  notice_version: string;
  purposes: string[];
  data_categories: string[];
  given_at: string;
  channel: string;
};

// The consent the service's own examples record for synthetic test data (service/README.md).
export function syntheticConsent(workflow: string, now = new Date()): ConsentBody {
  return {
    notice_version: "synthetic-v1",
    purposes: [purposeOf(workflow).purpose],
    data_categories: CONSENT[workflow]?.categories ?? ["client_statements"],
    given_at: now.toISOString(),
    channel: "synthetic test data",
  };
}

export function realConsent(workflow: string, noticeVersion: string, channel: string, now = new Date()): ConsentBody {
  return {
    notice_version: noticeVersion.trim(),
    purposes: [purposeOf(workflow).purpose],
    data_categories: CONSENT[workflow]?.categories ?? ["client_statements"],
    given_at: now.toISOString(),
    channel: channel.trim(),
  };
}

export const REFERENCES: Record<string, { title: string; use: string; file: string }> = {
  "sbi.tt_buying_rates": {
    title: "SBI TT buying rates",
    use: "SBI's telegraphic transfer buying rates, which convert each dividend and the tax withheld on it into rupees on the date the rule names.",
    file: "CSV with columns date, currency, rate",
  },
};

export function referenceTitle(kind: string): string {
  return REFERENCES[kind]?.title ?? kind;
}

// F&O first: it is the main workflow; the others keep the service's order.
export function orderWorkflows(workflows: Workflow[]): Workflow[] {
  return [...workflows].sort((a, b) => Number(b.id === FNO) - Number(a.id === FNO));
}

export type Readiness = {
  consent: boolean;
  documents: boolean;
  references: Record<string, boolean>;
  ready: boolean;
  missing: string[];
};

// Whether a case can run: consent recorded, at least one document, every reference file its workflow needs.
export function readiness(kase: CaseRecord | null, workflow: Workflow | undefined): Readiness {
  const consent = Boolean(kase?.consent);
  const documents = (kase?.documents.length ?? 0) > 0;
  const references = Object.fromEntries((workflow?.references ?? []).map((kind) => [kind, Boolean(kase?.references?.[kind])]));
  const missing = [
    ...(kase ? [] : ["the case"]),
    ...(consent ? [] : ["consent"]),
    ...(documents ? [] : ["a source document"]),
    ...Object.entries(references)
      .filter(([, given]) => !given)
      .map(([kind]) => referenceTitle(kind)),
  ];
  return { consent, documents, references, ready: missing.length === 0, missing };
}

// A CA input named once ("indian_tax_rate"), or a family named per country ("treaty_rate.<country>").
export function isFamily(spec: CaInputSpec): boolean {
  return spec.name.includes("<");
}

export function familyPrefix(spec: CaInputSpec): string {
  return spec.name.slice(0, spec.name.indexOf("<"));
}

export function matchesSpec(spec: CaInputSpec, name: string): boolean {
  try {
    return new RegExp(`^(?:${spec.pattern})$`).test(name);
  } catch {
    return false;
  }
}

export type InputProblem = { name: string; problem: string };

// What can be checked before the service sees the inputs: the names the workflow takes, and a value in
// each. The service checks every value as a run does and its answer is the one that counts.
export function checkCaInputs(specs: CaInputSpec[], given: Record<string, string>): InputProblem[] {
  const problems: InputProblem[] = [];
  for (const [name, value] of Object.entries(given)) {
    if (!specs.some((spec) => matchesSpec(spec, name))) {
      problems.push({ name, problem: `${name} is not an input this workflow takes` });
    } else if (!value.trim()) {
      problems.push({ name, problem: "give a value, or remove this input" });
    } else if (/\s/.test(value.trim())) {
      problems.push({ name, problem: "a value has no spaces" });
    }
  }
  return problems;
}

// Inputs with a value, trimmed: an empty field means "not given", never zero.
export function givenInputs(values: Record<string, string>): Record<string, string> {
  return Object.fromEntries(
    Object.entries(values)
      .map(([name, value]) => [name.trim(), value.trim()] as const)
      .filter(([name, value]) => name && value),
  );
}

// Plain words for the exception codes the engine raises today; any other code shows the service's own words.
export const CODES: Record<string, string> = {
  E3: "A balance does not follow from the line before it",
  E4: "The same record appears twice and is counted once",
  E13: "A position is still open at the year's end",
  E14: "Foreign tax is above the treaty rate, or a CA input is missing",
  E15: "One statement has a line the other does not",
  E16: "A line could be matched in more than one way",
  E17: "The files name different holders",
  E18: "The files may name one holder, which a CA confirms",
  E19: "Figures read from a scan by OCR, for a CA to check",
  E20: "A line's credit or debit does not follow from its amount, fee and tax",
  E21: "A settlement's lines disagree on its UTR or date",
  E22: "The bank credited a settlement short or over",
  E23: "A payment is not settled long after it was taken",
  E24: "A payment was approved by the person who prepared it",
  E25: "The bank made a payment no approval covers",
  E26: "The bank paid a different account than the one approved",
  E27: "The bank paid a different amount than the one approved",
  E28: "The bank paid one approved payment more than once",
  E29: "An approved payment was not paid by the end of its window",
  E30: "A payment was made outside the days its approval covers",
  E31: "A payment was made before it was approved",
  E32: "A payment was made from another of the company's accounts",
  E33: "The AIS records a sale that no file in the case shows",
  E34: "A delivery sale in the tradebooks that the AIS does not list",
  E35: "Tax deducted that Form 26AS does not mark final",
  E36: "Interest or a dividend with no bank credit of its net",
};

export const DECISIONS = {
  accepted: { label: "Accept", meaning: "Keep the engine's treatment." },
  rejected: { label: "Reject", meaning: "Reverse the engine's treatment, where this exception allows it." },
  noted: { label: "Note", meaning: "Record the review; the figures stay as they are." },
} as const;

export type DecisionKind = keyof typeof DECISIONS;

// A reviewer reference such as CA-01: letters, digits and . _ - only, so a person's full name does not fit.
export function reviewerProblem(value: string): string {
  const text = value.trim();
  if (!text) return "Give a reviewer reference, for example CA-01.";
  if (!/^[A-Za-z0-9._-]{1,32}$/.test(text)) return "Use a reference such as CA-01: letters, digits, dot, dash or underscore, no spaces.";
  return "";
}

export function formulaCheckText(check: { status: string; checked: number; problems: string[] } | undefined): {
  tone: "good" | "bad" | "warn";
  text: string;
} {
  if (!check) return { tone: "warn", text: "Formula check not reported for this run" };
  if (check.status === "passed") return { tone: "good", text: `Working paper formulas checked: ${check.checked} of ${check.checked} match` };
  if (check.status === "skipped") return { tone: "warn", text: "Formula check skipped: LibreOffice was not available to recalculate the working paper" };
  const total = check.checked + check.problems.length;
  return { tone: "bad", text: `Working paper formulas checked: ${check.checked} of ${total} match` };
}

// The service's own list of files in an evidence pack (service/main.py, export).
export const PACK_FILES: Record<string, string[]> = {
  [FNO]: ["pnl.json"],
  [DIVIDENDS]: ["dividends.json", "references.json"],
  [LEDGER]: ["ledger.json"],
  [RECON]: ["recon.json"],
  [SETTLEMENTS]: ["settlements.json"],
  [PAYMENTS]: ["payments.json"],
  [AIS]: ["ais.json"],
  [TDS]: ["tds.json"],
};

export function packFiles(workflow: string): string[] {
  return ["working_paper.xlsx", "manifest.json", "manifest.sha256", "findings.json", "documents.json", ...(PACK_FILES[workflow] ?? [])];
}

export type FigureGroup = { title: string; figures: Figure[] };

const GROUPS: Record<string, [string, string][]> = {
  [FNO]: [
    ["fo.", "Schedule BP: F&O (non-speculative business)"],
    ["equity_intraday.", "Schedule BP: same-day equity (speculative)"],
    ["equity_delivery.", "Schedule CG: equity delivery"],
  ],
  [DIVIDENDS]: [
    ["dividends.", "Schedule FSI: dividends from abroad"],
    ["foreign_tax.", "Foreign tax credit"],
  ],
  [RECON]: [
    ["recon.deposit", "Deposits"],
    ["recon.withdrawal", "Withdrawals"],
    ["recon.bank", "Bank lines"],
  ],
  [SETTLEMENTS]: [
    ["settlements.flow.", "How the money flowed"],
    ["settlements.settlement.", "Settlements"],
    ["settlements.bank.", "Bank lines"],
  ],
  [PAYMENTS]: [
    ["payments.flow.", "From approved to paid"],
    ["payments.payment.", "Approved payments"],
    ["payments.line.", "Bank lines that paid nothing"],
  ],
  [AIS]: [
    ["ais.flow.", "What the AIS records"],
    ["ais.trades.", "Delivery sales in the tradebooks"],
    ["ais.found.", "The sales found on both sides"],
  ],
  [TDS]: [
    ["tds.tax.", "Tax deducted, as Form 26AS gives it"],
    ["tds.income.", "Income with tax deducted"],
    ["tds.bank.", "Interest and dividends in the bank"],
  ],
};

// The service's figures, in its order, under the headings of the schedule or statement they belong to.
export function groupFigures(workflow: string, figures: Figure[]): FigureGroup[] {
  const rules = GROUPS[workflow];
  if (!rules) return [{ title: workflow === LEDGER ? "Funds ledger" : "Figures", figures }];
  const groups: FigureGroup[] = rules.map(([, title]) => ({ title, figures: [] }));
  const other: Figure[] = [];
  for (const figure of figures) {
    const at = rules.findIndex(([prefix]) => figure.field.startsWith(prefix));
    (at >= 0 ? groups[at].figures : other).push(figure);
  }
  return [...groups, { title: "Other figures", figures: other }].filter((group) => group.figures.length > 0);
}

// The run the case's inputs gave last. Withdrawing a decision or a sign-off can give an earlier run again, so
// this is not always the last one made; a service from before latest_run existed gives the last one made.
export function latestRun(kase: Pick<CaseRecord, "runs" | "latest_run">): string | null {
  return kase.latest_run ?? kase.runs?.at(-1) ?? null;
}

export function workflowShort(id: string): string {
  return (
    {
      [FNO]: "F&O trades (ITR-3)",
      [DIVIDENDS]: "Dividends from abroad",
      [LEDGER]: "Funds ledger",
      [RECON]: "Ledger against the bank",
      [SETTLEMENTS]: "Settlements against the bank",
      [PAYMENTS]: "Payments against approvals",
      [AIS]: "AIS against the trades",
      [TDS]: "Tax deducted against the bank",
    }[id] ?? id
  );
}
