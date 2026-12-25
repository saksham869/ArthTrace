// Statement maps on the screens. A CA writes down, once, how a bank's own download is laid out, and the
// engine reads every file in that layout from then on (engine/arth_engine/kernel/maps.py). This file only
// builds the map from the CA's choices and says what is still missing. The engine checks every part, tries
// the map on the file and refuses what it cannot read. Nothing here guesses: the CA picks each column and
// each format.

import type { MapPreview, PreviewRow, StatementMapJson, StoredMap, Workflow } from "./api";

export const BANK_KIND = "bank.statement";
export const DIVIDEND_KIND = "foreign.dividends";
export const APPROVED_KIND = "company.approved_payments";
export const REPORT_KIND = "bank.payment_report";
export const SETTLEMENT_KIND = "gateway.settlement_report";
export const AIS_KIND = "ais.sale_of_securities";
export const TDS_KIND = "tax.tds_lines";

export type FieldSpec = { field: string; label: string; help: string };

// What a map of one kind of document names, and which of a map's parts it gives, as the engine's adapter
// for that kind reads it: packs/banking/adapters/bank_map.py, packs/foreign_income/adapters/dividend_map.py,
// packs/assurance/adapters/approved_map.py and report_map.py, packs/payments/adapters/settlement_map.py,
// packs/ais/adapters/sales_map.py and packs/tds/adapters/lines_map.py.
export type KindSpec = {
  kind: string;
  document: string; // what the file is, for people
  noun: [string, string]; // one record and several
  required: FieldSpec[];
  optional: FieldSpec[];
  amounts?: { two: FieldSpec[]; one: FieldSpec[] }; // two amount columns, or one amount column and a marker column
  amountsLabels?: [string, string]; // the two ways, for people
  markerField?: string; // the field whose markers say what each row is: in the one-column way, or always (markerAlone)
  markerAlone?: boolean; // the marker column is a field of its own, such as a payment report's status
  markerPart?: "sides" | "types"; // the part of the map that holds the markers' meanings
  markerOptions?: { value: Side; label: string }[];
  markerNeed?: Side[]; // the meanings a map must give a marker
  markerAsk?: string;
  markerWords?: string; // what the markers are, when a map is described
  taxSign?: boolean; // in the one-column way, a tax row prints the tax as a negative or a positive amount
  numberLabel: string; // the column whose values show the number style, for people
  rowNoun: string; // what each row under the header is, for people: "statement line", "payment"
  endExample: string; // a row a table of this kind ends at, such as a summary, for people
  skipExample: string; // a row under the header to pass over, such as an opening balance, for people
  skipPlaceholder: string; // the start of such a row as a file writes it, for the pass-over box
  currencyNeed?: string; // what the form needs when the file prints no currency column
  foreignOnly?: boolean; // the records are never in rupees, as foreign dividends are not
  rupeesOnly?: boolean; // the records are always in rupees, as the AIS's are: the map gives INR and asks nothing
  rupeesSource?: string; // who gives them in rupees, for people: "the AIS", "Form 26AS"
  order: boolean; // the map says which line comes first
  marks: boolean; // balances may carry Cr or Dr
  currencyColumn: boolean; // the file may print each record's currency; else the map gives one for them all
  dateField: string; // the field whose values show how the file writes dates
  numberField: string; // and numbers
  compared: string; // what a CA compares before confirming
  wrapping: string[]; // the fields whose values a PDF may wrap onto the lines below
};

export const KINDS: Record<string, KindSpec> = {
  [BANK_KIND]: {
    kind: BANK_KIND,
    document: "bank statement",
    noun: ["line", "lines"],
    required: [
      { field: "date", label: "Date", help: "The day the bank posted the line." },
      { field: "narration", label: "Narration", help: "The bank's words for the line." },
      { field: "balance", label: "Balance", help: "The balance after the line." },
    ],
    optional: [
      { field: "value_date", label: "Value date", help: "Only if the bank prints one." },
      { field: "reference", label: "Reference", help: "A cheque or reference number, if printed." },
    ],
    amounts: {
      two: [
        { field: "debit", label: "Debit", help: "Money out of the account." },
        { field: "credit", label: "Credit", help: "Money into the account." },
      ],
      one: [
        { field: "amount", label: "Amount", help: "Each line's amount, in one column." },
        { field: "side", label: "Debit or credit", help: "The column that says which way the amount went." },
      ],
    },
    amountsLabels: ["Debit and credit columns", "An amount and a side column"],
    markerField: "side",
    markerOptions: [
      { value: "debit", label: "Debit: money out" },
      { value: "credit", label: "Credit: money in" },
    ],
    markerNeed: ["debit", "credit"],
    markerAsk: "which markers mean debit and which credit",
    markerPart: "sides",
    markerWords: "Side marks",
    order: true,
    marks: true,
    currencyColumn: false,
    dateField: "date",
    numberField: "balance",
    numberLabel: "balance",
    rowNoun: "statement line",
    endExample: "Statement Summary",
    skipExample: "an opening balance",
    skipPlaceholder: "Opening Balance, or a page footer",
    compared: "with the statement as the bank printed it: their dates, amounts and balances",
    wrapping: ["narration", "reference"],
  },
  [DIVIDEND_KIND]: {
    kind: DIVIDEND_KIND,
    document: "dividend list",
    noun: ["dividend", "dividends"],
    required: [
      { field: "pay_date", label: "Payment date", help: "The day the dividend was paid." },
      { field: "payer", label: "Payer", help: "The company that paid it." },
      { field: "isin", label: "ISIN", help: "The security's ISIN." },
      { field: "country", label: "Country", help: "The source country, as a two-letter code such as US." },
    ],
    optional: [{ field: "currency", label: "Currency", help: "Only if the file prints each dividend's currency." }],
    amounts: {
      two: [
        { field: "gross", label: "Gross amount", help: "Before tax, in the dividend's currency." },
        { field: "tax_withheld", label: "Tax withheld", help: "In the same currency; the file shows 0 where none was withheld." },
      ],
      one: [
        { field: "amount", label: "Amount", help: "Each row's amount: a dividend's gross, or the tax withheld on its own row." },
        { field: "type", label: "Type", help: "The column that says whether a row is a dividend, its tax, or something else." },
      ],
    },
    amountsLabels: ["Gross and tax columns", "Tax on rows of its own"],
    markerField: "type",
    markerOptions: [
      { value: "dividend", label: "A dividend" },
      { value: "tax", label: "Tax withheld on a dividend" },
      { value: "other", label: "Something else: pass over" },
    ],
    markerNeed: ["dividend", "tax"],
    markerAsk: "which markers mean a dividend and which its tax",
    markerPart: "types",
    markerWords: "Types",
    taxSign: true,
    order: false,
    marks: false,
    currencyColumn: true,
    dateField: "pay_date",
    numberField: "gross",
    numberLabel: "gross",
    rowNoun: "dividend",
    endExample: "End of report",
    skipExample: "a subtotal",
    skipPlaceholder: "Subtotal",
    compared: "with the report as the broker or the firm wrote it: their dates, amounts, ISINs and countries",
    wrapping: ["payer"],
    currencyNeed: "a currency column, or the three-letter currency every dividend is paid in",
    foreignOnly: true,
  },
  [APPROVED_KIND]: {
    kind: APPROVED_KIND,
    document: "approved payment list",
    noun: ["payment", "payments"],
    required: [
      { field: "payment_id", label: "Payment id", help: "The company's own id for the payment, such as a voucher number." },
      { field: "beneficiary", label: "Beneficiary", help: "Whom the payment pays." },
      { field: "beneficiary_account", label: "Beneficiary account", help: "The account the payment was approved to, in full." },
      { field: "beneficiary_bank_code", label: "Bank code", help: "The beneficiary's bank and branch code, such as an IFSC." },
      { field: "amount", label: "Amount", help: "The approved amount." },
      { field: "pay_from", label: "Pay from", help: "The first day the payment may be made, or its one payment date." },
      { field: "approved_by", label: "Approved by", help: "The company's reference for the person who approved it." },
      { field: "approved_on", label: "Approved on", help: "The day it was approved." },
    ],
    optional: [
      { field: "pay_until", label: "Pay until", help: "The last day it may be made. Without it, the one day in Pay from." },
      { field: "prepared_by", label: "Prepared by", help: "Who prepared it. Without it, approval by the preparer is not checked." },
      { field: "source_account", label: "Paid from", help: "The company's account it is paid from. Without it, that is not checked." },
      { field: "batch_id", label: "Batch", help: "The payment run it was approved in." },
      { field: "currency", label: "Currency", help: "Only if the file prints each payment's currency." },
    ],
    order: false,
    marks: false,
    currencyColumn: true,
    dateField: "pay_from",
    numberField: "amount",
    numberLabel: "amount",
    rowNoun: "payment",
    endExample: "Total",
    skipExample: "a batch's subtotal",
    skipPlaceholder: "Batch subtotal",
    compared: "with the list as the company's system exported it: their payment ids, accounts, amounts and dates",
    wrapping: ["beneficiary"],
    currencyNeed: "a currency column, or the three-letter currency every payment is in",
  },
  [REPORT_KIND]: {
    kind: REPORT_KIND,
    document: "bank payment report",
    noun: ["line", "lines"],
    required: [
      { field: "beneficiary_account", label: "Beneficiary account", help: "The account the bank sent the money to, in full." },
      { field: "beneficiary_bank_code", label: "Bank code", help: "That account's bank and branch code, such as an IFSC." },
      { field: "amount", label: "Amount", help: "The payment's amount." },
      { field: "executed_on", label: "Date", help: "The day the bank paid, rejected or returned it." },
    ],
    optional: [
      { field: "payment_id", label: "Payment id", help: "The company's payment id, as the bank gives it back." },
      { field: "status", label: "Status", help: "Whether the bank paid, rejected or returned it. Without it, every line reads as paid." },
      { field: "bank_reference", label: "Bank reference", help: "The bank's own reference, such as a UTR." },
      { field: "debit_account", label: "Paid from", help: "The company's account the bank paid it from." },
      { field: "beneficiary", label: "Beneficiary", help: "The beneficiary's name as the bank shows it." },
      { field: "reason", label: "Reason", help: "Why the bank rejected or returned it." },
      { field: "currency", label: "Currency", help: "Only if the file prints each line's currency." },
    ],
    markerField: "status",
    markerAlone: true,
    markerPart: "types",
    markerOptions: [
      { value: "paid", label: "Paid: the money left" },
      { value: "rejected", label: "Rejected: no money left" },
      { value: "returned", label: "Returned: it left and came back" },
    ],
    markerNeed: ["paid"],
    markerAsk: "which status means paid, and what each other status means",
    markerWords: "Status marks",
    order: false,
    marks: false,
    currencyColumn: true,
    dateField: "executed_on",
    numberField: "amount",
    numberLabel: "amount",
    rowNoun: "payment line",
    endExample: "End of report",
    skipExample: "a subtotal",
    skipPlaceholder: "Subtotal",
    compared: "with the report as the bank gave it: their dates, statuses, accounts and amounts",
    wrapping: ["beneficiary", "reason"],
    currencyNeed: "a currency column, or the three-letter currency every line is in",
  },
  [SETTLEMENT_KIND]: {
    kind: SETTLEMENT_KIND,
    document: "settlement report",
    noun: ["line", "lines"],
    required: [
      { field: "entity_id", label: "Line id", help: "The gateway's own id for the payment, refund or other line." },
      { field: "created_on", label: "Date", help: "The day of the payment, refund or other line." },
      { field: "amount", label: "Amount", help: "What the line was for, before the gateway's fee." },
      { field: "fee", label: "Fee", help: "The gateway's fee for the line. If it includes its tax, leave Tax on the fee unset." },
      { field: "settlement_id", label: "Settlement", help: "The settlement the line was paid out in, empty while it is not settled." },
      { field: "settled_on", label: "Settled on", help: "The day that settlement was paid out." },
    ],
    optional: [
      { field: "type", label: "Type", help: "Whether a line is a payment, refund, chargeback or adjustment. Without it, every line reads as a payment." },
      { field: "tax", label: "Tax on the fee", help: "The tax on the gateway's fee, if the file prints it on its own." },
      { field: "settlement_utr", label: "UTR", help: "The settlement's bank transfer reference. Without it, settlements pair with the bank by amount and date." },
      { field: "order_id", label: "Order id", help: "The merchant's order the line belongs to." },
      { field: "currency", label: "Currency", help: "Only if the file prints each line's currency." },
    ],
    amounts: {
      two: [
        { field: "debit", label: "Debit", help: "What a refund or a chargeback took from its settlement." },
        { field: "credit", label: "Credit", help: "What a payment gave its settlement, after the fee and tax." },
      ],
      one: [{ field: "net", label: "Net", help: "What each line gave its settlement, written below zero for what it took." }],
    },
    amountsLabels: ["Debit and credit columns", "One net column"],
    markerField: "type",
    markerAlone: true,
    markerPart: "types",
    markerOptions: [
      { value: "payment", label: "A payment" },
      { value: "refund", label: "A refund" },
      { value: "chargeback", label: "A chargeback" },
      { value: "adjustment", label: "An adjustment" },
    ],
    markerNeed: ["payment"],
    markerAsk: "which type means a payment, and what each other type means",
    markerWords: "Types",
    order: false,
    marks: false,
    currencyColumn: true,
    dateField: "created_on",
    numberField: "amount",
    numberLabel: "amount",
    rowNoun: "report line",
    endExample: "Total",
    skipExample: "a settlement's subtotal",
    skipPlaceholder: "Settlement total",
    compared: "with the report as the gateway gave it: their dates, types, amounts and settlements",
    wrapping: [],
    currencyNeed: "a currency column, or the three-letter currency every line is in",
  },
  [AIS_KIND]: {
    kind: AIS_KIND,
    document: "AIS download of sales of securities",
    noun: ["sale", "sales"],
    required: [
      { field: "sold_on", label: "Date of sale", help: "The date of sale or transfer the AIS gives." },
      { field: "isin", label: "ISIN", help: "The security's ISIN, such as INE002A01018: the AIS's security code." },
      { field: "quantity", label: "Quantity", help: "The units sold." },
      { field: "sale_consideration", label: "Sale value", help: "The sale consideration the AIS gives, in rupees." },
    ],
    optional: [
      { field: "security", label: "Security name", help: "The security's name, as the AIS prints it." },
      { field: "security_class", label: "Class", help: "The AIS's class for the security, such as LES for a listed equity share." },
      { field: "cost_of_acquisition", label: "Cost", help: "The cost of acquisition the AIS estimates." },
      { field: "information_code", label: "Information code", help: "Such as SFT-017." },
      { field: "reported_by", label: "Reported by", help: "Who reported the sale, such as a depository." },
    ],
    rupeesOnly: true,
    rupeesSource: "the AIS",
    order: false,
    marks: false,
    currencyColumn: false,
    dateField: "sold_on",
    numberField: "sale_consideration",
    numberLabel: "sale value",
    rowNoun: "sale",
    endExample: "Total",
    skipExample: "a subtotal",
    skipPlaceholder: "Total",
    compared: "with the AIS as the portal shows it: the dates, ISINs, quantities and values of the sales",
    wrapping: ["security", "reported_by"],
  },
  [TDS_KIND]: {
    kind: TDS_KIND,
    document: "Form 26AS download of tax deducted",
    noun: ["line", "lines"],
    required: [
      { field: "deductor", label: "Deductor", help: "The deductor's name, printed on every line." },
      { field: "tan", label: "TAN", help: "The deductor's TAN: four letters, five digits and a letter." },
      { field: "section", label: "Section", help: "The section or section code the tax was deducted under, such as 194A or 1029." },
      { field: "transaction_date", label: "Date of payment or credit", help: "The transaction date Form 26AS gives." },
      { field: "amount_paid", label: "Amount paid or credited", help: "In rupees, before the tax." },
      { field: "tax_deducted", label: "Tax deducted", help: "In rupees." },
    ],
    optional: [
      { field: "booking_status", label: "Status of booking", help: "F, U, P or O, as Form 26AS prints it." },
      { field: "booking_date", label: "Date of booking", help: "The date Form 26AS booked the line." },
      { field: "tds_deposited", label: "TDS deposited", help: "In rupees." },
      { field: "remarks", label: "Remarks", help: "As printed." },
    ],
    rupeesOnly: true,
    rupeesSource: "Form 26AS",
    order: false,
    marks: false,
    currencyColumn: false,
    dateField: "transaction_date",
    numberField: "amount_paid",
    numberLabel: "amount paid",
    rowNoun: "line",
    endExample: "Total",
    skipExample: "a deductor's total",
    skipPlaceholder: "Total",
    compared: "with Form 26AS as TRACES shows it: the deductors, sections, dates and amounts of the lines",
    wrapping: ["deductor", "remarks"],
  },
};
const BANK = KINDS[BANK_KIND];

export const MAP_ID = /^[a-z0-9][a-z0-9._-]{0,62}$/;
export const CA_REFERENCE = /^[A-Za-z0-9._-]{1,32}$/; // the engine's rule: no spaces, so never a name
export const CURRENCY = /^[A-Z]{3}$/;
const MAX_TITLES = 100;
const MAX_TITLE = 200;
export const MAX_SIDES = 6;

export type Side =
  | ""
  | "debit"
  | "credit"
  | "dividend"
  | "tax"
  | "other"
  | "paid"
  | "rejected"
  | "returned"
  | "payment"
  | "refund"
  | "chargeback"
  | "adjustment";

export type MapDraft = {
  headerRow: number | null; // the file's row number of the header, as a person finds it; a PDF's line on its page
  headerPage: number | null; // a PDF's page of the header line
  headerBelow: boolean; // a PDF's header takes its line and the one below
  skip: string[]; // the texts that start the lines to pass over, such as Opening Balance
  wraps: string[]; // a PDF's fields whose values may wrap onto the lines below
  taxSign: "" | "minus" | "plus"; // a dividend report with tax on rows of its own: how a tax row prints the tax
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

export function emptyDraft(spec: KindSpec = BANK): MapDraft {
  const currency = spec.foreignOnly ? "" : "INR"; // in rupees until the CA says otherwise; foreign dividends never are
  return {
    headerRow: null,
    headerPage: null,
    headerBelow: false,
    skip: [],
    wraps: [],
    taxSign: "",
    columns: {},
    amounts: "two",
    sides: {},
    dates: "",
    numbers: "",
    order: "",
    end: "",
    marks: false,
    title: "",
    id: "",
    currency,
  };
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

// Where a row is, as a person finds it: "Row 7", or "Line 14 of page 2" in a PDF.
export function where(row: Pick<PreviewRow, "row" | "page">): string {
  return row.page ? `Line ${row.row} of page ${row.page}` : `Row ${row.row}`;
}

// The same in a sentence: "row 7", or "page 2, line 14".
export function place(page: number | null | undefined, row: number): string {
  return page ? `page ${page}, line ${row}` : `row ${row}`;
}

// How a person finds a column: Excel's letters in a workbook (A, B, … Z, AA), a number in a CSV file or a PDF.
export function columnName(index: number, form: MapPreview["form"]): string {
  if (form === "csv" || form === "pdf") return String(index + 1);
  let name = "";
  for (let n = index + 1; n > 0; n = Math.floor((n - 1) / 26)) name = String.fromCharCode(65 + ((n - 1) % 26)) + name;
  return name;
}

// Why the row at this place in the preview cannot be a map's header, or "" when it can: its own cells, or the
// titles a PDF's line gives with the line below. The engine checks the same when the map is tried, and more. A
// PDF's header may be on any page.
export function headerProblem(preview: MapPreview, index: number, named?: string[]): string {
  const row = preview.rows[index];
  if (!row) return "That row is not in the preview.";
  const at = where(row);
  if (preview.form !== "pdf" && index >= preview.max_preamble) {
    return `Row ${row.row} is not among the file's first ${preview.max_preamble} rows with text, where a map looks for its header.`;
  }
  if (row.cut) return `${at} has a cell longer than a column title can be.`;
  const titles = named ?? titlesOf(row.cells);
  if (titles.length > MAX_TITLES) return `${at} has more than ${MAX_TITLES} columns; a map's header has at most ${MAX_TITLES}.`;
  const blank = titles.findIndex((title) => !title);
  if (blank >= 0) {
    return `Column ${columnName(blank, preview.form)} of ${at.toLowerCase()} has no title, and a map needs a title on every column up to the last.`;
  }
  if (titles.some((title) => title.length > MAX_TITLE)) return `A title in ${at.toLowerCase()} is longer than ${MAX_TITLE} characters.`;
  const keys = titles.map(titleKey);
  const again = keys.findIndex((key, other) => keys.indexOf(key) !== other);
  if (again >= 0) return `${at} has two columns titled ${titles[keys.indexOf(keys[again])]}, which a map cannot tell apart.`;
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
export function fieldsFor(draft: Pick<MapDraft, "amounts">, spec: KindSpec = BANK): FieldSpec[] {
  const amounts = spec.amounts ? (draft.amounts === "two" ? spec.amounts.two : spec.amounts.one) : [];
  return [...spec.required, ...spec.optional, ...amounts];
}

// Whether the map gives one currency for every record: always for a bank statement, and for a dividend list or a
// payment file whose file prints no currency column.
export function mapCurrency(draft: Pick<MapDraft, "columns">, spec: KindSpec = BANK): boolean {
  return !(spec.currencyColumn && draft.columns.currency);
}

// Whether the map says what each marker in a column means: a side or type column in the one-column way of writing
// amounts, or a column of markers of its own, such as a payment report's status, once the CA picks it.
export function markersApply(draft: Pick<MapDraft, "amounts" | "columns">, spec: KindSpec = BANK): boolean {
  if (!spec.markerField || !draft.columns[spec.markerField]) return false;
  return Boolean(spec.markerAlone || (spec.amounts && draft.amounts === "one"));
}

// The map the CA's choices make, in the engine's format. Only fields given a column are named, and only the
// parts the kind reads are sent: no order, marks or sides where the kind has none, and markers a CA left unset
// are not sent. A PDF's map says so, and names the columns whose values may wrap.
export function buildMap(
  draft: MapDraft,
  header: string[],
  version: number,
  format: string,
  spec: KindSpec = BANK,
  form: MapPreview["form"] = "csv",
): StatementMapJson {
  const columns: Record<string, string> = {};
  for (const field of fieldsFor(draft, spec)) {
    const title = draft.columns[field.field] ?? "";
    if (title) columns[field.field] = title;
  }
  const map: StatementMapJson = {
    format,
    id: idOf(draft),
    version,
    kind: spec.kind,
    title: draft.title.trim(),
    ...(mapCurrency(draft, spec) ? { currency: draft.currency.trim().toUpperCase() } : {}),
    header,
    columns,
    dates: draft.dates,
    numbers: draft.numbers,
    ...(spec.order ? { order: draft.order } : {}),
  };
  const end = draft.end.trim();
  if (end) map.end = [end];
  if (spec.marks && draft.marks) map.balance_marks = { Cr: "plus", Dr: "minus" };
  if (markersApply(draft, spec)) {
    const marked = Object.fromEntries(Object.entries(draft.sides).filter(([, side]) => side !== ""));
    if (spec.markerPart === "types") map.types = marked;
    else map.sides = marked;
    if (spec.taxSign && draft.taxSign) map.tax_sign = draft.taxSign;
  }
  const skip = draft.skip.map((text) => text.trim()).filter(Boolean);
  if (skip.length) map.skip = skip;
  if (form === "pdf") {
    map.form = "pdf";
    const wraps = spec.wrapping.filter((field) => draft.wraps.includes(field) && columns[field]).map((field) => columns[field]);
    if (wraps.length) map.wraps = wraps;
  }
  return map;
}

// What the form still needs before the map can be tried, in plain words; empty when nothing is missing.
export function stillNeeded(draft: MapDraft, spec: KindSpec = BANK, form: MapPreview["form"] = "csv"): string[] {
  const needed: string[] = [];
  if (draft.headerRow === null) return [form === "pdf" ? "the header line" : "the header row"];
  for (const field of fieldsFor(draft, spec).filter((item) => !spec.optional.includes(item))) {
    if (!draft.columns[field.field]) needed.push(`a column for ${field.label}`);
  }
  const chosen = fieldsFor(draft, spec)
    .map((field) => draft.columns[field.field] ?? "")
    .filter(Boolean);
  const twice = chosen.find((title, at) => chosen.indexOf(title) !== at);
  if (twice) needed.push(`one field for ${twice}: it is chosen for two`);
  if (markersApply(draft, spec)) {
    const meant = new Set(Object.values(draft.sides));
    if (!(spec.markerNeed ?? []).every((side) => meant.has(side))) needed.push(spec.markerAsk ?? "what each marker means");
  }
  if (spec.taxSign && spec.amounts && draft.amounts === "one" && !draft.taxSign) needed.push("how a tax row prints the tax");
  if (!draft.dates) needed.push("the date format");
  if (!draft.numbers) needed.push("the number style");
  if (spec.order && !draft.order) needed.push("the order of the lines");
  if (!draft.title.trim()) needed.push("a title for the map");
  else if (!MAP_ID.test(idOf(draft))) needed.push("a map id of lower-case letters, digits, dots, dashes and underscores");
  const currency = draft.currency.trim().toUpperCase();
  if (!spec.currencyColumn && !CURRENCY.test(currency)) needed.push("the account's three-letter currency");
  if (spec.currencyColumn && mapCurrency(draft, spec)) {
    if (!CURRENCY.test(currency)) needed.push(spec.currencyNeed ?? "a currency column, or the one three-letter currency of the file");
    else if (spec.foreignOnly && currency === "INR") needed.push("a currency other than INR: a dividend paid in rupees is not foreign income");
  }
  return needed;
}

// Whether a row starts with one of the texts the map passes over, spaces and capitals aside, as the engine reads it.
export function passedOver(row: PreviewRow, skip: string[]): boolean {
  const first = titleKey(firstText(row));
  return skip.some((text) => titleKey(text) !== "" && first.startsWith(titleKey(text)));
}

// The rows under the header that a map reads as lines: a repeat of the header and a row starting with a skip text
// are passed over, and the table ends at a row whose first cell starts with the end text, as the engine reads it.
function linesUnder(preview: MapPreview, headerIndex: number, end: string, skip: string[] = []): PreviewRow[] {
  const header = preview.rows[headerIndex];
  if (!header) return [];
  const wanted = titlesOf(header.cells).map(titleKey).join("\u0000");
  const marker = titleKey(end);
  const lines: PreviewRow[] = [];
  for (const row of preview.rows.slice(headerIndex + 1)) {
    if (titlesOf(row.cells).map(titleKey).join("\u0000") === wanted) continue;
    if (passedOver(row, skip)) continue;
    const first = titleKey(row.cells.find((cell) => cell.trim()) ?? "");
    if (marker && first.startsWith(marker)) break;
    lines.push(row);
  }
  return lines;
}

// The first few values in a column under the header, to show beside the field it is chosen for.
export function samplesUnder(preview: MapPreview, headerIndex: number, column: number, end = "", count = 3, skip: string[] = []): string[] {
  if (column < 0) return [];
  const found: string[] = [];
  for (const row of linesUnder(preview, headerIndex, end, skip)) {
    const value = (row.cells[column] ?? "").trim();
    if (value) found.push(value);
    if (found.length === count) break;
  }
  return found;
}

// The markers a side column prints, each once (the engine compares them with capitals aside), and whether
// there are more than a map can name.
export function markersUnder(preview: MapPreview, headerIndex: number, column: number, end = "", skip: string[] = []): { markers: string[]; more: boolean } {
  const markers: string[] = [];
  const seen = new Set<string>();
  if (column < 0) return { markers, more: false };
  for (const row of linesUnder(preview, headerIndex, end, skip)) {
    const value = (row.cells[column] ?? "").trim();
    if (!value || seen.has(value.toLowerCase())) continue;
    seen.add(value.toLowerCase());
    if (markers.length === MAX_SIDES) return { markers, more: true };
    markers.push(value);
  }
  return { markers, more: false };
}

// The text a row starts with, for "the table ends here" and "pass over lines like this".
export function firstText(row: PreviewRow): string {
  return (row.cells.find((cell) => cell.trim()) ?? "").trim();
}

// How many lines under a PDF's header have text in this column alone: a long value wrapped onto the line below.
export function onlyIn(preview: MapPreview, headerIndex: number, column: number, end = "", skip: string[] = []): number {
  if (column < 0) return 0;
  return linesUnder(preview, headerIndex, end, skip).filter((row) => row.cells.every((cell, at) => (at === column) === Boolean(cell.trim()))).length;
}

// The newest recorded version of a map, withdrawn or not, and the version the next one must be.
export function newestVersion(history: StoredMap[], id: string): StoredMap | undefined {
  return history.filter((item) => item.id === id).sort((a, b) => b.version - a.version)[0];
}

export function nextVersion(history: StoredMap[], id: string): number {
  return (newestVersion(history, id)?.version ?? 0) + 1;
}

// The kinds of map a refused upload could be taught as, in the workflow's order, or none: a CSV file, a workbook
// (.xlsx or .xls, which may be a web page saved under that name) or a PDF in a workflow that reads a kind this screen
// can build, refused because no reader knows its layout. A workflow that reads two kinds, such as approved payments
// and a bank's payment report, offers both, and the CA says which the file is. The service's refusals carry words
// only (API_GAPS.md, 5).
export function teachableKinds(workflow: Pick<Workflow, "maps">, filename: string, status: number, message: string): string[] {
  if (status !== 422 || !/\.(csv|xlsx|xls|pdf)$/i.test(filename) || !/is not a file ArthTrace reads/.test(message)) return [];
  return (workflow.maps ?? []).filter((kind) => kind in KINDS);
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
  const spec = KINDS[map.kind] ?? BANK;
  const every = [...spec.required, ...spec.optional, ...(spec.amounts ? [...spec.amounts.two, ...spec.amounts.one] : [])];
  const labels = new Map(every.map((field) => [field.field, field.label]));
  const fields = [...labels.keys()].filter((field) => map.columns[field]).map((field): [string, string] => [labels.get(field) ?? field, map.columns[field]]);
  const marks = Object.entries(map.balance_marks ?? {}).map(([mark, sign]) => `${mark} ${sign}`);
  const sides = Object.entries(map.sides ?? {}).map(([marker, side]) => `${marker} ${side}`);
  const wraps = map.wraps ?? [];
  return [
    ...(map.form === "pdf" ? [["Form", "A PDF, read line by line"] as [string, string]] : []),
    ...fields,
    ...(wraps.length ? [["May wrap onto the next line", wraps.join(", ")] as [string, string]] : []),
    ["Dates", map.dates],
    ["Numbers", map.numbers],
    ...(map.order ? [["Order", map.order] as [string, string]] : []),
    ["Table ends at", map.end?.length ? `a row starting ${map.end.join(" or ")}` : "the file's end"],
    ...(map.skip?.length ? [["Passed over", `lines starting ${map.skip.join(" or ")}`] as [string, string]] : []),
    ...(marks.length ? [["Balance marks", marks.join(", ")] as [string, string]] : []),
    ...(sides.length ? [["Side marks", sides.join(", ")] as [string, string]] : []),
    ...(map.types ? [[spec.markerWords ?? "Types", Object.entries(map.types).map(([marker, meaning]) => `${marker} ${meaning}`).join(", ")] as [string, string]] : []),
    ...(map.tax_sign ? [["Tax rows print the tax as", map.tax_sign === "minus" ? "a negative amount" : "a positive amount"] as [string, string]] : []),
    ...(map.currency ? [[spec.currencyColumn ? `Currency of every ${spec.noun[0]}` : "Currency", map.currency] as [string, string]] : []),
    ["Header", map.header.join(" · ")],
  ];
}
