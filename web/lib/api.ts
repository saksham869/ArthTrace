// The service API (service/README.md). Every call goes to the local service; nothing leaves the laptop.
// Typed calls for every endpoint the screens use are at the end of this file.
import { formatInr } from "./format";

export const API = process.env.NEXT_PUBLIC_ARTH_API ?? "http://127.0.0.1:8000";

export const FNO = "itr3_fno";
export const DIVIDENDS = "fsi_dividends";
export const LEDGER = "funds_ledger";
export const RECON = "ledger_bank";
export const SETTLEMENTS = "settlement_bank";
export const PAYMENTS = "payment_execution";
export const AIS = "ais_trades";
export const TDS = "tds_bank";

// A figure only the CA can give a workflow, such as the rate of Indian tax for the foreign tax credit.
export type CaInputSpec = { name: string; pattern: string; label: string; help: string; unit: string };

export type Workflow = {
  id: string;
  version: string;
  title: string;
  purpose?: string; // the purpose the client's consent must cover, such as tax_working_paper
  reads: string;
  inputs: string[];
  references: string[];
  maps?: string[]; // the kinds of file a CA can map for this workflow, such as bank.statement
  ca_inputs?: CaInputSpec[];
};

export type Figure = {
  id: string;
  field: string;
  label: string;
  amount: string | null; // null: a foreign tax credit that waits for the CA's inputs, never zero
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
  rules?: Rule[]; // each rule the run applied, and who confirmed it, as the run recorded
  holders?: HolderCheck | null; // whether the files that name their holder name one person; null before the check
};

// The holder check (HOLDER-MATCH): where each file prints its holder (a PAN, a name, an account), by page and
// line only, never the value, and whether the files make one holder. The engine keeps no value; the CA reads
// it in the file, at the place given.
export type HolderMarkPlace = {
  id: string;
  kind: "tax_id" | "name" | "account";
  issuer: string;
  label: string; // what the file calls it, such as "PAN" or "Client Name"
  page: number | null; // null for a CSV or a workbook
  row: number;
  masked: boolean;
};

export type HolderCheck = {
  check: { id: string; version: string };
  verdict: "none" | "single" | "same" | "different" | "unsure";
  linked_by: ("tax_id" | "name" | "account")[];
  raised: string[]; // E17, E18
  documents: { document_sha256: string; holder: string | null; marks: HolderMarkPlace[] }[];
  holders: { id: string; documents: string[] }[];
  comparisons: { kind: string; issuer: string; documents: string[]; marks: string[]; outcome: string; how: string }[];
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

export type Rule = {
  id: string;
  version: string;
  params_sha256: string;
  ca_confirmed: boolean;
  confirmed_by?: string; // the CA's reference, never a name, when a sign-off covers this version
  confirmed_on?: string; // the day of that sign-off, YYYY-MM-DD
  basis?: string; // the law it follows, such as "rule 128, Income-tax Rules 1962"
  applies_from?: string;
  applies_to?: string;
  jurisdiction?: string;
};

// A rule version as a CA reviews it before signing it off (GET /rules). One version of a rule can hold
// different parameters for different years, so a version is known by its id, version and parameter hash.
export type RuleVersion = {
  id: string;
  version: string;
  basis: string;
  params: Record<string, unknown>;
  params_sha256: string;
  jurisdiction: string | null; // null: arithmetic that is the same everywhere
  applies_from: string | null;
  applies_to: string | null;
  workflows: string[];
};

// A firm's sign-off on one rule version, as the service keeps it: a withdrawn one stays on record.
export type RuleSignOff = {
  rule_id: string;
  version: string;
  params_sha256: string;
  confirmed_by: string;
  confirmed_on: string;
  note: string;
  recorded_at: string;
  withdrawn_at: string | null;
  in_catalogue?: boolean; // false: the engine no longer applies that version
};

export type FirmRules = {
  firm_ref: string;
  rules: (RuleVersion & { confirmation: RuleSignOff | null })[];
  confirmations: RuleSignOff[]; // every sign-off the firm recorded, oldest first
};

export type RuleConfirmationBody = {
  rule_id: string;
  version: string;
  params_sha256: string;
  confirmed_by: string;
  note: string;
  reviewed: true;
};

// Where a value sits in its file: a CSV's or a workbook's row, or a PDF's page and line (row is then the line).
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
  // tax_source: the row that gave the tax, where the statement lists the tax on a row of its own
  dividend: { record: Record<string, unknown>; source: Source; tax_source?: Source };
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
  reference?: string;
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
  ledger?: ReconItem[]; // the funds ledger's side, in the ledger against the bank
  report?: ReconItem[]; // the settlement report's side, or the approved payments' side when payments meet the bank
  sides?: { left: string; right: string }; // what the two sides are called; the ledger and the bank where not given
  paired_by?: string; // how an approved payment and the bank's lines paired: payment id, or account and amount
  bank: ReconItem[];
};

// A copy of a duplicate dividend, as exception E4 lists it.
export type Copy = { record: string; document_sha256: string; page: number | null; row: number };

// A line an exception points at, such as the two lines of a balance that breaks (E3).
export type Place = Copy & { role: string };

export type DecisionRecord = { exception_id: string; decision: string; note: string; reviewer_ref: string; at?: string };

export type Exception = {
  id: string;
  code: string;
  severity: string;
  check?: { id: string; version: string };
  decision?: DecisionRecord | null; // the CA's latest decision on it, if any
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
  consent?: Record<string, unknown> | null; // null until consent is recorded
  decisions?: DecisionRecord[];
  runs?: string[]; // the case's run ids, first made first
  latest_run?: string | null; // the run the case's inputs gave last: an earlier run again when inputs return to it
  readings?: Record<string, ReadingBrief>; // the readings the case keeps of scans, by the scan's SHA-256
  created_at?: string | null; // null for a case made before its times were kept
  updated_at?: string; // when the case last changed, such as by its latest run
};

// A case as the Cases page lists it (GET /cases): what it holds, and its latest run's exceptions, of which those
// with no decision in that run are open. exceptions and open_exceptions are null when it has no run.
// What deleting a case took from the data folder (DELETE /cases/{id}): its files and every run made of it.
export type DeletedCase = {
  deleted: string;
  firm_ref: string;
  case_ref: string;
  tax_year: string;
  documents: number;
  runs: number;
};

export type CaseBrief = {
  id: string;
  firm_ref: string;
  case_ref: string;
  tax_year: string;
  workflow: string;
  origin: "real" | "synthetic";
  created_at: string | null;
  updated_at: string;
  consent: boolean;
  documents: number;
  runs: number;
  latest_run: string | null;
  exceptions: number | null;
  open_exceptions: number | null;
};

// A scan, a PDF of pictures with no text, is read once by OCR and its reading kept with the case: what each
// kept reading holds, as the case lists it. low_lines counts the lines with a word OCR was unsure of.
export type ReadingBrief = { pages: number; words: number; corrections: number; low_lines: number; in_case: boolean };

// A reading as a CA checks it against the scan (GET /cases/{id}/readings/{sha}): each page's lines, top to
// bottom, of words left to right, corrections made. A box is in pixels at the reading's dots per inch, on a
// page width by height; a corrected word keeps what OCR read, and dropped words are not listed.
export type ReadingWord = {
  place: number; // the word's place on its page, from 0: a correction names its words by these
  text: string;
  box: [number, number, number, number]; // left, top, right, bottom
  confidence: number; // how sure OCR was, 0 to 100; a CA's correction is 100
  corrected?: boolean;
  read?: string; // what OCR read, where a CA corrected it
};
export type ReadingLine = { line: number; words: ReadingWord[] };
export type ReadingPage = { page: number; width: number; height: number; lines: ReadingLine[] };
// One correction: consecutive words of one page by their places, what they say ("" drops them) and the CA's reference.
export type Correction = { page: number; words: number[]; text: string; by: string };
export type Reading = {
  format: string;
  document: string;
  sha256: string;
  dpi: number;
  engine: Record<string, string>;
  words: number;
  low: number; // a word read with less confidence than this is one OCR was unsure of
  corrections: (Correction & { read: string })[];
  pages: ReadingPage[];
  names: string[]; // the case's files that are this scan
  pictures: boolean; // whether the case keeps the scan, so its pages can be shown
};

// A file's rows as a map reads them (POST /firms/{firm}/maps/preview): the rows a header may be in and the
// first lines under it, then the last rows. A row with no text is not listed; every row keeps its number. A
// PDF's lines come by page and line, each split where its columns are; once the CA names the header line, the
// lines under it come split into its columns, as a run reads them, and the header is marked.
export type PreviewRow = {
  row: number; // a PDF's line on its page
  cells: string[];
  cut?: boolean;
  page?: number; // a PDF's
  below?: string[]; // a PDF line's titles if the header takes it and the line below
  header?: boolean; // the header the PDF's lines are split under
};

export type MapPreview = {
  form: "csv" | "xlsx" | "xls" | "html" | "pdf"; // a CSV file, an Excel workbook, an Excel 97-2003 one, a web page saved under a spreadsheet's name, or a PDF
  sheet: string; // a workbook's sheet, "" for a CSV file or a web page
  pages?: number; // a PDF's
  titles?: string[]; // a PDF's header, once named
  gap_after_page?: number | null; // a PDF's page of gap_after
  total_rows: number;
  omitted: number; // rows between the first and the last ones shown
  gap_after: number | null; // the row number after which those rows are left out
  max_preamble: number; // a map looks for its header among this many first rows with text
  rows: PreviewRow[];
};

// What a map may declare, as the engine reads it: the screens offer these and nothing else.
export type MapFormats = { format: string; dates: string[]; numbers: string[]; orders: string[]; max_preamble: number };

export type MapKindInfo = { kind: string; fields: string; workflows: string[] };

// A statement map in the engine's format (engine/arth_engine/kernel/maps.py).
export type StatementMapJson = {
  format: string;
  id: string;
  version: number;
  kind: string;
  title: string;
  currency?: string; // a bank account's; a dividend list's when its file prints no currency column
  header: string[];
  columns: Record<string, string>;
  dates: string;
  numbers: string;
  order?: string; // a statement's: which line comes first; a dividend list has none
  end?: string[];
  balance_marks?: Record<string, "plus" | "minus">;
  sides?: Record<string, string>;
  form?: "pdf"; // a PDF's map; none reads a CSV file, a workbook or a web page saved as one
  skip?: string[]; // the texts that start the lines to pass over
  wraps?: string[]; // a PDF's columns whose values may wrap onto the lines below
  types?: Record<string, string>; // a dividend report's type markers: dividend, tax or other
  tax_sign?: string; // how such a report's tax rows print the tax: minus or plus
  confirmed_by?: string;
  confirmed_on?: string;
  note?: string;
};

// One recorded version of a firm's map; a withdrawn one stays on record.
export type StoredMap = {
  id: string;
  version: number;
  kind: string;
  title: string;
  sha256: string;
  map: StatementMapJson;
  recorded_at: string;
  withdrawn_at: string | null;
};

export type FirmMaps = { firm_ref: string; maps: StoredMap[]; history: StoredMap[]; kinds: MapKindInfo[]; formats: MapFormats };

export type CheckedLine = {
  page?: number | null; // a PDF's
  row: number;
  posted: string;
  narration: string;
  reference: string;
  debit: string;
  credit: string;
  balance: string;
  currency: string;
};

export type CheckedDividend = {
  page?: number | null; // a PDF's
  row: number;
  pay_date: string;
  payer: string;
  isin: string;
  country: string;
  currency: string;
  gross: string;
  tax_withheld: string;
};

// An approved payment as a tried map reads it from a company's own list (an ERP's export, say).
export type CheckedPayment = {
  page?: number | null; // a PDF's
  row: number;
  payment_id: string;
  beneficiary: string;
  account: string;
  bank_code: string;
  source_account: string; // "" where the file names none
  amount: string;
  currency: string;
  pay_from: string;
  pay_until: string;
  prepared_by: string; // "" where the file names none
  approved_by: string;
  approved_on: string;
};

// A line of a bank's payment report as a tried map reads it.
export type CheckedBankPayment = {
  page?: number | null; // a PDF's
  row: number;
  executed_on: string;
  status: "paid" | "rejected" | "returned";
  amount: string;
  currency: string;
  account: string;
  bank_code: string;
  debit_account: string; // "" where the report names none
  beneficiary: string;
  payment_id: string;
  bank_reference: string;
  reason: string;
};

// A line of a payment gateway's settlement report as a tried map reads it.
export type CheckedSettlementLine = {
  page?: number | null; // a PDF's
  row: number;
  type: "payment" | "refund" | "chargeback" | "adjustment";
  entity_id: string;
  order_id: string; // "" where the report gives none
  created_on: string;
  amount: string;
  fee: string;
  tax: string;
  net: string; // what the line gave its settlement, below zero for what it took
  currency: string;
  settlement_id: string; // "" while the line is not settled
  settlement_utr: string; // "" where the report gives none
  settled_on: string; // "" while the line is not settled
};

// One sale of securities as a map reads it from the AIS's own download, before a CA confirms the map.
export type CheckedAisSale = {
  page?: number | null;
  row: number;
  sold_on: string;
  isin: string;
  security: string;
  security_class: string;
  quantity: string;
  sale_consideration: string;
  cost_of_acquisition: string;
  information_code: string;
  reported_by: string;
  fund_units: boolean;
};

// One line of tax deducted as a map reads it from a download of Form 26AS, before a CA confirms the map.
export type CheckedTdsLine = {
  page?: number | null;
  row: number;
  deductor: string;
  tan: string;
  section: string;
  kind: string; // interest, dividend, or "" for a section not compared with the bank
  transaction_date: string;
  booking_status: string; // F, U, P or O, or "" where the file gives none
  booking_date: string;
  amount_paid: string;
  tax_deducted: string;
  tds_deposited: string; // "" where the file gives none
  remarks: string;
};

export type StatusTotal = { count: number; amount: string };

export type CurrencyTotal = { currency: string; gross: string; tax_withheld: string; count: number };

// A map tried on a file, as a run would read it. fits false: said is why. Else refused is the first row the map
// refuses, in the engine's words, or the records it read (the first 50) and what its kind says of them all: a
// bank statement's balances, a dividend list's totals by currency, a payment file's or a settlement report's
// totals, with summary in a sentence.
export type MapCheck = {
  kind?: string;
  fits: boolean;
  said?: string;
  form?: string;
  header_row?: number;
  header_page?: number | null; // a PDF's, as are end_page and pages
  end_row?: number | null;
  end_page?: number | null;
  pages?: [number | null, number | null];
  skipped?: { page: number | null; row: number; text: string }[]; // the lines the map's skip texts passed over
  refused?: string;
  count?: number;
  balances_follow?: boolean;
  breaks?: number;
  lines?: (CheckedLine | CheckedDividend | CheckedPayment | CheckedBankPayment | CheckedSettlementLine | CheckedAisSale | CheckedTdsLine)[];
  rows?: [number, number];
  opening?: string;
  closing?: string;
  currency?: string;
  totals?: CurrencyTotal[];
  approved_total?: string; // an approved payment list's
  names_preparer?: boolean;
  names_source_account?: boolean;
  paid?: StatusTotal; // a bank payment report's, as are rejected, returned, with_payment_id and names_debit_account
  rejected?: StatusTotal;
  returned?: StatusTotal;
  with_payment_id?: number;
  names_debit_account?: boolean;
  settlements?: number; // a settlement report's, as are with_utr, settled_net, not_settled and each type's total
  with_utr?: number;
  settled_net?: string;
  not_settled?: StatusTotal;
  sales?: number; // the AIS's download's, as are securities, fund_units and consideration
  securities?: number;
  fund_units?: number;
  consideration?: string;
  deductors?: number; // a download of Form 26AS's, as are interest, dividends, others, not_final, amount_paid, tax_deducted
  interest?: number;
  dividends?: number;
  others?: number;
  not_final?: number;
  amount_paid?: string;
  tax_deducted?: string;
  payment?: StatusTotal;
  refund?: StatusTotal;
  chargeback?: StatusTotal;
  adjustment?: StatusTotal;
  summary?: string;
};

export type MapRecordBody = { map: StatementMapJson; confirmed_by: string; note: string };

export type ServiceInfo = { service: string; engine: string; see: string };

// What this copy keeps for the firm that uses it (GET /settings): the firm's own reference, null until first
// start saves one, and the folder its cases are kept in.
export type Settings = { firm_ref: string | null; data_dir: string };

// Whether scans can be read on this computer (GET /ocr): the Tesseract found and where, its languages, and when
// there is none, why (problem) and how to install it (install, and on Windows the installer's page).
export type OcrStatus = {
  available: boolean;
  tesseract: string | null;
  engine: string | null;
  language: string;
  languages: string[];
  problem: string | null;
  install: string;
  installer: string | null;
};

// Whether each working paper's formulas can be recalculated on this computer: the LibreOffice found and where,
// and when there is none, why and how to install it. LibreOffice is not started to ask.
export type FormulaCheckStatus = {
  available: boolean;
  program: string | null;
  problem: string | null;
  install: string;
  installer: string | null;
};

// This copy of ArthTrace (GET /about): its version from the BUILD.txt of the folder it was unzipped to (none when
// it runs from the code), the computer's system, how much the data folder holds, the tools found, and the support
// report made from them, which holds no client's name, reference or file and not the firm's reference.
export type About = {
  arthtrace: string | null;
  commit: string | null;
  build: string | null;
  engine: string;
  python: string;
  system: string;
  platform: string;
  machine: string;
  data_dir: string;
  counts: { cases: number; runs: number; firms: number };
  firm_ref_saved: boolean;
  workflows: string[];
  tools: { ocr: OcrStatus; formula_check: FormulaCheckStatus };
  report: string;
};

// A workflow's sample case (POST /samples/{workflow}): made and run the first time, the same case after.
export type SampleCase = { case: CaseRecord; run_id: string; made: boolean };

// A case or a firm's sign-offs or maps that are here and in a backup with other contents: it stops a restore.
export type RestoreClash = {
  kind: "case" | "firm";
  id: string;
  case_ref?: string | null;
  firm_ref?: string | null;
  tax_year?: string | null;
  files: string[];
};

// What restoring a backup here would do (POST /restore/check), or did (POST /restore, with restored: true).
// add counts what the data folder lacks; same, what is here already; kept, what is here with other contents and
// stays: this copy's settings, its sample cases and its runs.
export type RestorePlan = {
  format: string;
  made_at: string | null;
  engine: string | null;
  holds: { cases?: number; runs?: number; firms?: number };
  files: number;
  add: { files: number; cases: number; runs: number; firms: number; settings: boolean };
  same: number;
  kept: { files: number; settings: boolean; sample_cases: number; runs: number };
  clashes: RestoreClash[];
  can_restore: boolean;
  restored?: boolean;
};

export type NewCaseBody = { firm_ref: string; case_ref: string; tax_year: string; origin: "real" | "synthetic"; workflow: string };

export type ConsentRecord = {
  notice_version: string;
  purposes: string[];
  data_categories: string[];
  given_at: string;
  channel: string;
};

export type DecisionBody = { decision: "accepted" | "rejected" | "noted"; note: string; reviewer_ref: string };

// The service's words for a refusal: FastAPI sends {"detail": "..."}, or a list of field problems.
export function detailOf(body: unknown, fallback: string): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const parts = detail.map((item) => {
      const entry = item as { loc?: unknown[]; msg?: string };
      const where = Array.isArray(entry.loc) ? entry.loc.filter((part) => part !== "body").join(".") : "";
      return [where, entry.msg].filter(Boolean).join(": ");
    });
    if (parts.some(Boolean)) return parts.filter(Boolean).join("; ");
  }
  return fallback;
}

export const UNREACHABLE = `The ArthTrace service could not be reached at ${API}. Start it (./demo.sh, or uv run arth-service in service/), then try again.`;

export async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API}${path}`, init);
  } catch (problem) {
    if (problem instanceof DOMException && problem.name === "AbortError") throw problem;
    throw new ApiError(0, UNREACHABLE);
  }
  if (!response.ok) {
    let body: unknown = null;
    try {
      body = await response.json();
    } catch {
      // not JSON; the status line says what happened
    }
    throw new ApiError(response.status, detailOf(body, `${response.status} ${response.statusText}`.trim()));
  }
  return (await response.json()) as T;
}

// status 0: the service did not answer at all.
export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }

  get unreachable(): boolean {
    return this.status === 0;
  }
}

export function problemText(problem: unknown, fallback = "Something went wrong."): string {
  if (problem instanceof ApiError) return problem.message;
  if (problem instanceof Error && problem.message) return problem.message;
  return fallback;
}

export function post<T>(path: string, body?: unknown): Promise<T> {
  return call<T>(path, {
    method: "POST",
    headers: body === undefined ? undefined : { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

// For people only: the API keeps exact decimals as strings, and this rounds their digits, never a float.
export function inr(amount: string | number): string {
  return formatInr(amount);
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

function json(method: string, body: unknown): RequestInit {
  return { method, headers: { "content-type": "application/json" }, body: JSON.stringify(body) };
}

function path(part: string): string {
  return encodeURIComponent(part);
}

// The filename a download response names, or the fallback when the header is absent or not readable here.
export function filenameFrom(disposition: string | null, fallback: string): string {
  if (!disposition) return fallback;
  const star = /filename\*\s*=\s*(?:UTF-8'')?([^;]+)/i.exec(disposition);
  const safe = (name: string) => (name && !/[\\/]/.test(name) ? name : "");
  if (star) {
    try {
      const decoded = safe(decodeURIComponent(star[1].trim().replace(/^"|"$/g, "")));
      if (decoded) return decoded;
    } catch {
      // a malformed encoding: try the plain form
    }
  }
  const plain = /filename\s*=\s*"?([^";]+)"?/i.exec(disposition);
  return safe(plain?.[1]?.trim() ?? "") || fallback;
}

export type Upload = { case_id: string; added: StoredFile[] };

// One file to a case, with progress. fetch() cannot report upload progress, so this uses XMLHttpRequest;
// the password, if any, goes in the request once and is never kept here.
export function uploadDocument(
  caseId: string,
  file: File,
  options: { password?: string; onProgress?: (fraction: number) => void; signal?: AbortSignal } = {},
): Promise<Upload> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    const form = new FormData();
    form.append("files", file, file.name);
    if (options.password) form.append("password", options.password);
    request.open("POST", `${API}/cases/${path(caseId)}/documents`);
    request.responseType = "json";
    request.upload.onprogress = (event) => {
      if (event.lengthComputable) options.onProgress?.(event.loaded / event.total);
    };
    request.onload = () => {
      if (request.status >= 200 && request.status < 300) resolve(request.response as Upload);
      else reject(new ApiError(request.status, detailOf(request.response, `${request.status} ${request.statusText}`.trim())));
    };
    request.onerror = () => reject(new ApiError(0, UNREACHABLE));
    request.onabort = () => reject(new DOMException("The upload was cancelled.", "AbortError"));
    options.signal?.addEventListener("abort", () => request.abort(), { once: true });
    request.send(form);
  });
}

function backupForm(file: File): FormData {
  const form = new FormData();
  form.append("file", file, file.name);
  return form;
}

let workflowsOnce: Promise<Workflow[]> | null = null;
let settingsOnce: Promise<Settings> | null = null;

export const api = {
  service: () => call<ServiceInfo>("/"),
  // Fetched once per page load: every screen that needs the list shares this answer.
  workflows: (): Promise<Workflow[]> => {
    workflowsOnce ??= call<Workflow[]>("/workflows").catch((problem) => {
      workflowsOnce = null;
      throw problem;
    });
    return workflowsOnce;
  },
  // Fetched once per page load and kept up to date by saveSettings, so every screen shares one answer.
  settings: (): Promise<Settings> => {
    settingsOnce ??= call<Settings>("/settings").catch((problem) => {
      settingsOnce = null;
      throw problem;
    });
    return settingsOnce;
  },
  saveSettings: async (firmRef: string): Promise<Settings> => {
    const saved = await call<Settings>("/settings", json("PUT", { firm_ref: firmRef.trim() }));
    settingsOnce = Promise.resolve(saved);
    return saved;
  },
  makeSample: (workflow: string) => call<SampleCase>(`/samples/${path(workflow)}`, { method: "POST" }),
  ocr: () => call<OcrStatus>("/ocr"),
  // Asked each time, so Check again shows a tool installed since, with no restart.
  about: () => call<About>("/about"),
  // The backup downloads from this address as a file, so the browser writes it straight to disk.
  backupUrl: () => `${API}/backup`,
  checkRestore: (file: File) => call<RestorePlan>("/restore/check", { method: "POST", body: backupForm(file) }),
  restore: (file: File) => call<RestorePlan>("/restore", { method: "POST", body: backupForm(file) }),
  // Every case in the data folder, the one changed last first.
  listCases: async (signal?: AbortSignal): Promise<CaseBrief[]> => (await call<{ cases: CaseBrief[] }>("/cases", { signal })).cases,
  createCase: (body: NewCaseBody) => call<CaseRecord>("/cases", json("POST", body)),
  getCase: (caseId: string, signal?: AbortSignal) => call<CaseRecord>(`/cases/${path(caseId)}`, { signal }),
  recordConsent: (caseId: string, consent: ConsentRecord) =>
    call<{ case_id: string; consent: ConsentRecord }>(`/cases/${path(caseId)}/consent`, json("POST", consent)),
  uploadDocument,
  removeDocument: (caseId: string, name: string) =>
    call<CaseRecord>(`/cases/${path(caseId)}/documents/${path(name)}`, { method: "DELETE" }),
  // The service deletes only when confirm names the case's client reference, as the CA typed it.
  deleteCase: (caseId: string, caseRef: string) =>
    call<DeletedCase>(`/cases/${path(caseId)}?confirm=${encodeURIComponent(caseRef)}`, { method: "DELETE" }),
  // Answers with the stored file, not the case: read the case again to show it.
  putReference: (caseId: string, kind: string, file: File) => {
    const form = new FormData();
    form.append("file", file, file.name);
    return call<{ case_id: string; kind: string; reference: StoredFile }>(`/cases/${path(caseId)}/references/${path(kind)}`, {
      method: "PUT",
      body: form,
    });
  },
  removeReference: (caseId: string, kind: string) =>
    call<CaseRecord>(`/cases/${path(caseId)}/references/${path(kind)}`, { method: "DELETE" }),
  // A scan's reading, as the case keeps it, to check against the scan's pages.
  getReading: (caseId: string, sha: string, signal?: AbortSignal) => call<Reading>(`/cases/${path(caseId)}/readings/${path(sha)}`, { signal }),
  // All of the reading's corrections: the list given replaces the list kept. The words as OCR read them stay.
  putCorrections: (caseId: string, sha: string, corrections: Correction[]) =>
    call<Reading>(`/cases/${path(caseId)}/readings/${path(sha)}/corrections`, json("PUT", { corrections })),
  // A page of the scan as a picture, drawn at dpi dots per inch.
  readingPageUrl: (caseId: string, sha: string, page: number, dpi = 100) =>
    `${API}/cases/${path(caseId)}/readings/${path(sha)}/pages/${page}?dpi=${dpi}`,
  // A reading made with arth ocr on another computer, for a scan this one cannot read.
  putReading: (caseId: string, file: File) => {
    const form = new FormData();
    form.append("file", file, file.name);
    return call<Reading>(`/cases/${path(caseId)}/readings`, { method: "PUT", body: form });
  },
  removeReading: (caseId: string, sha: string) => call<CaseRecord>(`/cases/${path(caseId)}/readings/${path(sha)}`, { method: "DELETE" }),
  putCaInputs: (caseId: string, inputs: Record<string, string>) =>
    call<CaseRecord>(`/cases/${path(caseId)}/ca_inputs`, json("PUT", { ca_inputs: inputs })),
  startRun: (caseId: string) => call<Run>(`/cases/${path(caseId)}/runs`, { method: "POST" }),
  getRun: (runId: string, signal?: AbortSignal) => call<Run>(`/runs/${path(runId)}`, { signal }),
  exceptions: (runId: string, signal?: AbortSignal) =>
    call<{ run_id: string; exceptions: Exception[] }>(`/runs/${path(runId)}/exceptions`, { signal }),
  evidence: <T>(valueId: string, signal?: AbortSignal) => call<T>(`/values/${path(valueId)}/evidence`, { signal }),
  // A decision on an exception as one run shows it: the run says whose case it is, because the same files in
  // two cases give the same exception ids.
  decide: (runId: string, exceptionId: string, body: DecisionBody) =>
    call<{ decision: DecisionRecord; run: Run }>(
      `/runs/${path(runId)}/exceptions/${path(exceptionId)}/decisions`,
      json("POST", body),
    ),
  rules: () => call<RuleVersion[]>("/rules"),
  // The rules with the firm's sign-off on each: one sign-off covers every case of the firm from its next run.
  firmRules: (firm: string, signal?: AbortSignal) => call<FirmRules>(`/firms/${path(firm.trim())}/rules`, { signal }),
  confirmRule: (firm: string, body: RuleConfirmationBody) =>
    call<{ firm_ref: string; confirmation: RuleSignOff }>(`/firms/${path(firm.trim())}/rule_confirmations`, json("POST", body)),
  // Withdraws it; the service keeps the record, and runs made before keep the sign-off they had.
  withdrawRule: (firm: string, rule: { id: string; version: string; params_sha256: string }) =>
    call<FirmRules>(
      `/firms/${path(firm.trim())}/rule_confirmations/${path(rule.id)}/${path(rule.version)}/${path(rule.params_sha256)}`,
      { method: "DELETE" },
    ),
  // The firm's maps in use, every version it recorded, the kinds a map can read and what a map may declare.
  firmMaps: (firm: string, signal?: AbortSignal) => call<FirmMaps>(`/firms/${path(firm.trim())}/maps`, { signal }),
  // The file's rows as a map reads them; the service keeps nothing.
  // A password-protected PDF's password goes with each read and is kept nowhere; header names a PDF's header line.
  // With a case, a scan reads through the reading the case keeps of it.
  previewMap: (
    firm: string,
    file: File,
    options: { password?: string; caseId?: string; header?: { page: number; line: number; below: boolean } } = {},
  ) => {
    const form = new FormData();
    form.append("file", file, file.name);
    if (options.password) form.append("password", options.password);
    if (options.caseId) form.append("case_id", options.caseId);
    if (options.header) {
      form.append("header_page", String(options.header.page));
      form.append("header_line", String(options.header.line));
      form.append("header_below", String(options.header.below));
    }
    return call<MapPreview>(`/firms/${path(firm.trim())}/maps/preview`, { method: "POST", body: form });
  },
  // A map tried on the file before a CA confirms it; the service keeps neither.
  checkMap: (firm: string, file: File, map: StatementMapJson, password = "", caseId = "") => {
    const form = new FormData();
    form.append("file", file, file.name);
    form.append("map", JSON.stringify(map));
    if (password) form.append("password", password);
    if (caseId) form.append("case_id", caseId);
    return call<MapCheck>(`/firms/${path(firm.trim())}/maps/check`, { method: "POST", body: form });
  },
  // A CA of the firm confirms the map: the service records it with its day, and the firm's uploads and runs read
  // files in its layout from then on.
  recordMap: (firm: string, body: MapRecordBody) =>
    call<{ firm_ref: string; map: StoredMap }>(`/firms/${path(firm.trim())}/maps`, json("POST", body)),
  // Withdraws the map's newest version; runs made before keep it.
  withdrawMap: (firm: string, id: string) => call<FirmMaps>(`/firms/${path(firm.trim())}/maps/${path(id)}`, { method: "DELETE" }),
  // The evidence pack as the service builds it. The browser cannot read the response's filename header
  // (the service does not expose it to other origins), so the service's own naming is the fallback.
  exportPack: async (runId: string): Promise<{ blob: Blob; filename: string }> => {
    let response: Response;
    try {
      response = await fetch(`${API}/runs/${path(runId)}/export`, { method: "POST" });
    } catch {
      throw new ApiError(0, UNREACHABLE);
    }
    if (!response.ok) {
      let body: unknown = null;
      try {
        body = await response.json();
      } catch {
        // not JSON
      }
      throw new ApiError(response.status, detailOf(body, `The evidence pack could not be built (${response.status}).`));
    }
    const fallback = `arthtrace-evidence-${runId}.zip`;
    return { blob: await response.blob(), filename: filenameFrom(response.headers.get("content-disposition"), fallback) };
  },
};
