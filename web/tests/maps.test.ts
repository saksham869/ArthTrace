import { afterEach, describe, expect, it, vi } from "vitest";
import { api, type MapPreview, type StoredMap } from "@/lib/api";
import {
  AIS_KIND,
  APPROVED_KIND,
  TDS_KIND,
  BANK_KIND,
  buildMap,
  columnName,
  describeMap,
  DIVIDEND_KIND,
  emptyDraft,
  fieldsFor,
  KINDS,
  firstText,
  headerProblem,
  idOf,
  mapIdFrom,
  markersUnder,
  newestVersion,
  nextVersion,
  onlyIn,
  passedOver,
  place,
  REPORT_KIND,
  samplesUnder,
  SETTLEMENT_KIND,
  stillNeeded,
  teachableKinds,
  titleKey,
  titlesOf,
  versionState,
  where,
  type MapDraft,
} from "@/lib/maps";

afterEach(() => {
  vi.unstubAllGlobals();
});

const FORMAT = "arthtrace.statement_map/v1";
const HEADER = ["Txn Date", "Value Date", "Description", "Ref No./Cheque No.", "Debit", "Credit", "Balance"];

// Made-up rows in the layout of Example Bank, a bank invented for the test pack (testpack/bank_samples.py).
const preview: MapPreview = {
  form: "csv",
  sheet: "",
  total_rows: 9,
  omitted: 0,
  gap_after: null,
  max_preamble: 30,
  rows: [
    { row: 1, cells: ["Example Bank (made up)"] },
    { row: 2, cells: ["Account holder", "Sample Client (made up)"] },
    { row: 4, cells: [...HEADER] },
    { row: 5, cells: ["01/04/2025", "01/04/2025", "Opening credit", "", "", "5,000.00", "2,05,000.00 Cr"] },
    { row: 6, cells: ["03/04/2025", "03/04/2025", "Card purchase", "", "2,350.40", "", "2,02,649.60 Cr"] },
    { row: 7, cells: [...HEADER] },
    { row: 8, cells: ["05/04/2025", "05/04/2025", "NEFT in", "N123", "", "1,000.00", "2,03,649.60 Cr"] },
    { row: 10, cells: ["Statement Summary"] },
    { row: 11, cells: ["Closing balance", "", "", "", "", "", "2,03,649.60 Cr"] },
  ],
};

function filled(changes: Partial<MapDraft> = {}): MapDraft {
  return {
    ...emptyDraft(),
    headerRow: 4,
    columns: { date: "Txn Date", value_date: "Value Date", narration: "Description", reference: "", debit: "Debit", credit: "Credit", balance: "Balance" },
    dates: "DD/MM/YYYY",
    numbers: "1,23,456.78",
    order: "oldest first",
    end: "Statement Summary",
    marks: true,
    title: "Example Bank (made up): savings account download",
    ...changes,
  };
}

function stored(id: string, version: number, withdrawn = false): StoredMap {
  const map = buildMap(filled({ id }), HEADER, version, FORMAT);
  return { id, version, kind: BANK_KIND, title: map.title, sha256: "0".repeat(64), map, recorded_at: "2026-12-23T00:00:00+00:00", withdrawn_at: withdrawn ? "2026-12-24T00:00:00+00:00" : null };
}

describe("a header row as a map compares it", () => {
  it("trims each title and drops the empty cells at the row's end", () => {
    expect(titlesOf([" Txn Date ", "Debit", "", "  "])).toEqual(["Txn Date", "Debit"]);
    expect(titleKey("Txn  Date")).toBe(titleKey("txndate"));
  });

  it("names a column as a person finds it", () => {
    expect([0, 25, 26, 701, 702].map((index) => columnName(index, "xlsx"))).toEqual(["A", "Z", "AA", "ZZ", "AAA"]);
    expect(columnName(0, "csv")).toBe("1");
    expect(columnName(27, "xls")).toBe("AB");
    expect(columnName(2, "html")).toBe("C"); // a web page saved as .xls: lettered as Excel shows it
  });

  it("accepts a row of distinct titles near the top", () => {
    expect(headerProblem(preview, 2)).toBe("");
  });

  it("says why a row cannot be the header", () => {
    const rows = (cells: string[], extra = {}): MapPreview => ({ ...preview, rows: [{ row: 3, cells, ...extra }] });
    expect(headerProblem(rows(["Date", "", "Amount"]), 0)).toBe("Column 2 of row 3 has no title, and a map needs a title on every column up to the last.");
    expect(headerProblem({ ...rows(["Date", "", "Amount"]), form: "xlsx" }, 0)).toContain("Column B of row 3");
    expect(headerProblem(rows(["Amount", "Date", "amount "]), 0)).toBe("Row 3 has two columns titled Amount, which a map cannot tell apart.");
    expect(headerProblem(rows(["Date", "x".repeat(201)]), 0)).toBe("A title in row 3 is longer than 200 characters.");
    expect(headerProblem(rows(["Date", "x"], { cut: true }), 0)).toBe("Row 3 has a cell longer than a column title can be.");
    expect(headerProblem({ ...preview, max_preamble: 2 }, 2)).toBe("Row 4 is not among the file's first 2 rows with text, where a map looks for its header.");
    expect(headerProblem(preview, 99)).toBe("That row is not in the preview.");
  });
});

describe("a map id", () => {
  it("is made from the title in lower-case letters and digits joined by dashes", () => {
    expect(mapIdFrom("Example Bank (made up): savings account download")).toBe("example-bank-made-up-savings-account-download");
    expect(mapIdFrom("Société Générale – Compte")).toBe("societe-generale-compte");
    expect(mapIdFrom("  --Sample Bank 2026")).toBe("sample-bank-2026");
    expect(mapIdFrom("")).toBe("");
  });

  it("stays within the engine's 63 characters and never ends in a dash", () => {
    const id = mapIdFrom(`${"a".repeat(62)} b`);
    expect(id.length).toBeLessThanOrEqual(63);
    expect(id.endsWith("-")).toBe(false);
  });

  it("can be written by the CA instead", () => {
    expect(idOf(filled({ id: " example-savings " }))).toBe("example-savings");
    expect(idOf(filled())).toBe("example-bank-made-up-savings-account-download");
  });
});

describe("what the form still needs", () => {
  it("asks for the header row first, then each part", () => {
    expect(stillNeeded(emptyDraft())).toEqual(["the header row"]);
    expect(stillNeeded({ ...emptyDraft(), headerRow: 4 })).toEqual([
      "a column for Date",
      "a column for Narration",
      "a column for Balance",
      "a column for Debit",
      "a column for Credit",
      "the date format",
      "the number style",
      "the order of the lines",
      "a title for the map",
    ]);
  });

  it("needs nothing more once each part is given, and value date and reference are optional", () => {
    expect(stillNeeded(filled())).toEqual([]);
    expect(stillNeeded(filled({ columns: { date: "Txn Date", narration: "Description", debit: "Debit", credit: "Credit", balance: "Balance" } }))).toEqual([]);
  });

  it("refuses one column chosen for two fields", () => {
    const twice = filled({ columns: { date: "Txn Date", value_date: "Txn Date", narration: "Description", debit: "Debit", credit: "Credit", balance: "Balance" } });
    expect(stillNeeded(twice)).toEqual(["one field for Txn Date: it is chosen for two"]);
  });

  it("asks which markers mean debit and credit for a side column", () => {
    const one = filled({ amounts: "one", columns: { date: "Txn Date", narration: "Description", amount: "Debit", side: "Credit", balance: "Balance" } });
    expect(stillNeeded(one)).toEqual(["which markers mean debit and which credit"]);
    expect(stillNeeded({ ...one, sides: { DR: "debit", CR: "" } })).toEqual(["which markers mean debit and which credit"]);
    expect(stillNeeded({ ...one, sides: { DR: "debit", CR: "credit" } })).toEqual([]);
  });

  it("checks the map id and the currency as the engine does", () => {
    expect(stillNeeded(filled({ id: "Example Bank" }))).toEqual(["a map id of lower-case letters, digits, dots, dashes and underscores"]);
    expect(stillNeeded(filled({ currency: "rupees" }))).toEqual(["the account's three-letter currency"]);
    expect(stillNeeded(filled({ currency: "usd" }))).toEqual([]);
  });
});

describe("the map the form builds", () => {
  it("names only the fields given a column, with the end text and the Cr and Dr marks", () => {
    expect(buildMap(filled(), HEADER, 1, FORMAT)).toEqual({
      format: FORMAT,
      id: "example-bank-made-up-savings-account-download",
      version: 1,
      kind: "bank.statement",
      title: "Example Bank (made up): savings account download",
      currency: "INR",
      header: HEADER,
      columns: { date: "Txn Date", value_date: "Value Date", narration: "Description", debit: "Debit", credit: "Credit", balance: "Balance" },
      dates: "DD/MM/YYYY",
      numbers: "1,23,456.78",
      order: "oldest first",
      end: ["Statement Summary"],
      balance_marks: { Cr: "plus", Dr: "minus" },
    });
  });

  it("leaves out the end and the marks when the file has none", () => {
    const map = buildMap(filled({ end: "  ", marks: false }), HEADER, 2, FORMAT);
    expect(map.version).toBe(2);
    expect("end" in map || "balance_marks" in map || "sides" in map).toBe(false);
  });

  it("sends an amount and a side column with the markers the CA set, and no debit or credit column", () => {
    const one = filled({
      amounts: "one",
      columns: { date: "Txn Date", narration: "Description", debit: "Debit", credit: "Credit", amount: "Debit", side: "Credit", balance: "Balance" },
      sides: { DR: "debit", CR: "credit", REV: "" },
    });
    const map = buildMap(one, HEADER, 1, FORMAT);
    expect(map.columns).toEqual({ date: "Txn Date", narration: "Description", balance: "Balance", amount: "Debit", side: "Credit" });
    expect(map.sides).toEqual({ DR: "debit", CR: "credit" });
  });
});

describe("values under a column", () => {
  it("are the first lines' values, passing over a repeated header and stopping at the end text", () => {
    expect(samplesUnder(preview, 2, 4)).toEqual(["2,350.40"]);
    expect(samplesUnder(preview, 2, 6, "", 5)).toEqual(["2,05,000.00 Cr", "2,02,649.60 Cr", "2,03,649.60 Cr", "2,03,649.60 Cr"]);
    expect(samplesUnder(preview, 2, 6, "statement summary", 5)).toEqual(["2,05,000.00 Cr", "2,02,649.60 Cr", "2,03,649.60 Cr"]);
    expect(samplesUnder(preview, 2, -1)).toEqual([]);
  });

  it("give a side column's markers once each, with capitals aside, and say when there are too many", () => {
    const sided = (values: string[]): MapPreview => ({
      ...preview,
      rows: [{ row: 1, cells: ["Date", "Amount", "Type"] }, ...values.map((value, at) => ({ row: at + 2, cells: ["01/04/2025", "1.00", value] }))],
    });
    expect(markersUnder(sided(["DR", "CR", "dr", " Cr ", ""]), 0, 2)).toEqual({ markers: ["DR", "CR"], more: false });
    expect(markersUnder(sided(["A", "B", "C", "D", "E", "F", "G"]), 0, 2)).toEqual({ markers: ["A", "B", "C", "D", "E", "F"], more: true });
  });

  it("start a row with its first text, for the end of the table", () => {
    expect(firstText({ row: 10, cells: ["", " Statement Summary ", "x"] })).toBe("Statement Summary");
    expect(firstText({ row: 10, cells: [] })).toBe("");
  });
});

describe("versions", () => {
  it("are one more than the newest recorded, a withdrawn one included", () => {
    const history = [stored("example-savings", 1), stored("other", 1), stored("example-savings", 2, true)];
    expect(nextVersion(history, "example-savings")).toBe(3);
    expect(newestVersion(history, "example-savings")?.version).toBe(2);
    expect(nextVersion(history, "new-bank")).toBe(1);
    expect(newestVersion(history, "new-bank")).toBeUndefined();
  });
});

describe("when a refused upload can be mapped", () => {
  const recon = { maps: ["bank.statement"] };
  const unknown = "bank.csv is not a file ArthTrace reads for this case yet (a funds ledger and a bank statement), so nothing was added.";

  it("offers the workflow's kind for a CSV file, a workbook or a PDF no reader knows", () => {
    expect(teachableKinds(recon, "bank.csv", 422, unknown)).toEqual(["bank.statement"]);
    expect(teachableKinds(recon, "Bank.XLSX", 422, unknown)).toEqual(["bank.statement"]);
    expect(teachableKinds(recon, "statement.xls", 422, unknown)).toEqual(["bank.statement"]);
    expect(teachableKinds(recon, "Statement.PDF", 422, unknown)).toEqual(["bank.statement"]);
    expect(teachableKinds({ maps: ["foreign.dividends"] }, "report.csv", 422, unknown)).toEqual(["foreign.dividends"]);
  });

  it("offers both kinds a payments case reads, in the workflow's order, for the CA to say which the file is", () => {
    const payments = { maps: ["company.approved_payments", "bank.payment_report"] };
    expect(teachableKinds(payments, "erp-export.xlsx", 422, unknown)).toEqual(["company.approved_payments", "bank.payment_report"]);
    const settlements = { maps: ["gateway.settlement_report", "bank.statement"] };
    expect(teachableKinds(settlements, "gateway-export.csv", 422, unknown)).toEqual(["gateway.settlement_report", "bank.statement"]);
    expect(teachableKinds({ maps: ["ais.sale_of_securities"] }, "ais-download.csv", 422, unknown)).toEqual(["ais.sale_of_securities"]);
  });

  it("does not for another form, another refusal, a kind the screen cannot build, or a workflow that reads no maps", () => {
    expect(teachableKinds(recon, "bank.ods", 422, unknown)).toEqual([]);
    expect(teachableKinds(recon, "bank.csv", 409, "bank.csv is already in this case")).toEqual([]);
    expect(teachableKinds(recon, "bank.csv", 422, "bank.csv is a bank.statement file, which this workflow does not read")).toEqual([]);
    expect(teachableKinds({ maps: ["broker.contract_notes"] }, "bank.csv", 422, unknown)).toEqual([]);
    expect(teachableKinds({ maps: [] }, "bank.csv", 422, unknown)).toEqual([]);
    expect(teachableKinds({}, "bank.csv", 422, unknown)).toEqual([]);
  });
});

describe("the map calls", () => {
  function capture() {
    const seen: { url: string; init?: RequestInit }[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        seen.push({ url, init });
        return new Response(JSON.stringify({ fits: true }), { status: 200 });
      }),
    );
    return seen;
  }

  it("send the file, and the map as JSON, to the firm's address", async () => {
    const seen = capture();
    const file = new File(["Txn Date,Debit\n"], "example-bank.csv", { type: "text/csv" });
    const map = buildMap(filled(), HEADER, 1, FORMAT);
    await api.checkMap(" FIRM DEMO ", file, map);
    await api.previewMap("FIRM-DEMO", file);
    expect(seen[0].url).toMatch(/\/firms\/FIRM%20DEMO\/maps\/check$/);
    const body = seen[0].init?.body as FormData;
    expect(JSON.parse(body.get("map") as string)).toEqual(map);
    expect((body.get("file") as File).name).toBe("example-bank.csv");
    expect(seen[1].url).toMatch(/\/firms\/FIRM-DEMO\/maps\/preview$/);
    expect(seen[1].init?.method).toBe("POST");
  });

  it("send a PDF's password and its header line only when there is one", async () => {
    const seen = capture();
    const file = new File(["%PDF-1.4"], "example-bank.pdf", { type: "application/pdf" });
    await api.previewMap("FIRM-DEMO", file, { password: "made-up", header: { page: 1, line: 6, below: true } });
    await api.previewMap("FIRM-DEMO", file);
    await api.checkMap("FIRM-DEMO", file, buildMap(filled(), HEADER, 1, FORMAT), "made-up");
    const [split, plain, tried] = seen.map((item) => item.init?.body as FormData);
    expect([split.get("password"), split.get("header_page"), split.get("header_line"), split.get("header_below")]).toEqual(["made-up", "1", "6", "true"]);
    expect([plain.get("password"), plain.get("header_page")]).toEqual([null, null]);
    expect(tried.get("password")).toBe("made-up");
  });

  it("record a map as JSON and withdraw one by its id", async () => {
    const seen = capture();
    const map = buildMap(filled(), HEADER, 1, FORMAT);
    await api.recordMap("FIRM-DEMO", { map, confirmed_by: "CA-01", note: "" });
    await api.withdrawMap("FIRM-DEMO", "example-bank.savings");
    expect(seen[0].init?.method).toBe("POST");
    expect(JSON.parse(seen[0].init?.body as string)).toEqual({ map, confirmed_by: "CA-01", note: "" });
    expect(seen[1].url).toMatch(/\/firms\/FIRM-DEMO\/maps\/example-bank\.savings$/);
    expect(seen[1].init?.method).toBe("DELETE");
  });
});

describe("a firm's recorded maps", () => {
  it("say which version is read, which was replaced and which withdrawn", () => {
    const history = [stored("example-savings", 1), stored("example-savings", 2), stored("other", 1, true)];
    expect(versionState(history, history[0])).toEqual({ state: "replaced", by: 2 });
    expect(versionState(history, history[1])).toEqual({ state: "in use" });
    expect(versionState(history, history[2])).toEqual({ state: "withdrawn", at: "2026-12-24T00:00:00+00:00" });
  });

  it("describe a map part by part in plain words", () => {
    expect(describeMap(buildMap(filled(), HEADER, 1, FORMAT))).toEqual([
      ["Date", "Txn Date"],
      ["Narration", "Description"],
      ["Balance", "Balance"],
      ["Value date", "Value Date"],
      ["Debit", "Debit"],
      ["Credit", "Credit"],
      ["Dates", "DD/MM/YYYY"],
      ["Numbers", "1,23,456.78"],
      ["Order", "oldest first"],
      ["Table ends at", "a row starting Statement Summary"],
      ["Balance marks", "Cr plus, Dr minus"],
      ["Currency", "INR"],
      ["Header", HEADER.join(" · ")],
    ]);
    const plain = describeMap(buildMap(filled({ end: "", marks: false }), HEADER, 1, FORMAT));
    expect(plain.find(([part]) => part === "Table ends at")?.[1]).toBe("the file's end");
    expect(plain.some(([part]) => part === "Balance marks")).toBe(false);
  });
});

describe("a map of a dividend list", () => {
  const DIVIDENDS = KINDS[DIVIDEND_KIND];
  const HEADER_D = ["Payment Date", "Security", "ISIN", "Country", "Currency", "Gross Amount", "Tax Withheld", "Net Amount"];
  const columns = { pay_date: "Payment Date", payer: "Security", isin: "ISIN", country: "Country", gross: "Gross Amount", tax_withheld: "Tax Withheld" };
  const dividend = (changes: Partial<MapDraft> = {}): MapDraft => ({
    ...emptyDraft(DIVIDENDS),
    headerRow: 6,
    columns: { ...columns, currency: "Currency" },
    dates: "DD-MMM-YYYY",
    numbers: "123,456.78",
    end: "End of report",
    title: "Example Broker (made up): dividend report",
    ...changes,
  });

  it("asks for the dividend's fields and no order, with no currency assumed", () => {
    expect(fieldsFor(emptyDraft(DIVIDENDS), DIVIDENDS).map((field) => field.field)).toEqual(["pay_date", "payer", "isin", "country", "currency", "gross", "tax_withheld"]);
    expect(emptyDraft(DIVIDENDS).currency).toBe("");
    expect(stillNeeded(dividend(), DIVIDENDS)).toEqual([]);
  });

  it("builds a map of a report with the tax on rows of its own: its types, and how a tax row prints the tax", () => {
    const HEADER_A = ["Date", "Type", "Security", "ISIN", "Country", "Currency", "Amount"];
    const owned = { pay_date: "Date", type: "Type", payer: "Security", isin: "ISIN", country: "Country", currency: "Currency", amount: "Amount" };
    const types = { Dividend: "dividend", "Withholding Tax": "tax", Interest: "other" } as const;
    const draft = dividend({ amounts: "one", columns: owned, dates: "YYYY-MM-DD", sides: { ...types } });
    expect(stillNeeded(draft, DIVIDENDS)).toEqual(["how a tax row prints the tax"]);
    expect(stillNeeded({ ...draft, sides: { Dividend: "dividend" }, taxSign: "minus" }, DIVIDENDS)).toEqual(["which markers mean a dividend and which its tax"]);
    const map = buildMap({ ...draft, taxSign: "minus" }, HEADER_A, 1, FORMAT, DIVIDENDS);
    expect([map.types, map.tax_sign, map.sides, map.columns.amount, map.columns.gross]).toEqual([types, "minus", undefined, "Amount", undefined]);
    expect(describeMap(map)).toEqual(
      expect.arrayContaining([
        ["Types", "Dividend dividend, Withholding Tax tax, Interest other"],
        ["Tax rows print the tax as", "a negative amount"],
      ]),
    );
  });

  it("takes each dividend's currency from its column, or one currency for them all, never rupees", () => {
    const noColumn = dividend({ columns });
    expect(stillNeeded(noColumn, DIVIDENDS)).toEqual(["a currency column, or the three-letter currency every dividend is paid in"]);
    expect(stillNeeded({ ...noColumn, currency: "inr" }, DIVIDENDS)).toEqual(["a currency other than INR: a dividend paid in rupees is not foreign income"]);
    expect(stillNeeded({ ...noColumn, currency: "usd" }, DIVIDENDS)).toEqual([]);
  });

  it("builds a map with no order, marks or sides, and a currency only when the file prints none", () => {
    const map = buildMap(dividend({ marks: true, order: "oldest first" }), HEADER_D, 1, FORMAT, DIVIDENDS);
    expect(map).toEqual({
      format: FORMAT,
      id: "example-broker-made-up-dividend-report",
      version: 1,
      kind: "foreign.dividends",
      title: "Example Broker (made up): dividend report",
      header: HEADER_D,
      columns: { ...columns, currency: "Currency" },
      dates: "DD-MMM-YYYY",
      numbers: "123,456.78",
      end: ["End of report"],
    });
    expect(buildMap(dividend({ columns, currency: "usd" }), HEADER_D, 1, FORMAT, DIVIDENDS).currency).toBe("USD");
  });

  it("is described part by part, with the one currency its file has not", () => {
    const described = describeMap(buildMap(dividend({ columns, currency: "USD" }), HEADER_D, 1, FORMAT, DIVIDENDS));
    expect(described.slice(0, 6)).toEqual([
      ["Payment date", "Payment Date"],
      ["Payer", "Security"],
      ["ISIN", "ISIN"],
      ["Country", "Country"],
      ["Gross amount", "Gross Amount"],
      ["Tax withheld", "Tax Withheld"],
    ]);
    expect(described.some(([part]) => part === "Order")).toBe(false);
    expect(described.find(([part]) => part === "Currency of every dividend")?.[1]).toBe("USD");
  });
});

// Made-up lines in the layout of Example Bank's PDF statement (testpack/bank_samples.py): first as the service
// shows a PDF's lines, split where their columns are, then split under the header the CA picked.
const pdfLines: MapPreview = {
  form: "pdf",
  sheet: "",
  pages: 2,
  titles: [],
  total_rows: 3,
  omitted: 0,
  gap_after: null,
  gap_after_page: null,
  max_preamble: 1,
  rows: [
    { page: 1, row: 1, cells: ["Example Bank (made up)"] },
    { page: 1, row: 6, cells: ["Txn Date", "Value Date", "Description", "Ref No./", "Debit", "Credit", "Balance"], below: [...HEADER] },
    { page: 1, row: 7, cells: ["Cheque No."] },
  ],
};
const pdfSplit: MapPreview = {
  ...pdfLines,
  titles: [...HEADER],
  total_rows: 7,
  rows: [
    { page: 1, row: 5, cells: ["Period: 01/04/2025 to 31/03/2026"] },
    { page: 1, row: 6, cells: [...HEADER], header: true },
    { page: 1, row: 8, cells: ["", "", "Opening Balance", "", "", "", "1,20,000.00 Cr"] },
    { page: 1, row: 9, cells: ["01/04/2025", "01/04/2025", "Salary, Example Employer (made up)", "", "", "85,000.00", "2,05,000.00 Cr"] },
    { page: 1, row: 10, cells: ["03/04/2025", "03/04/2025", "Card purchase, Sample Grocers", "", "2,350.40", "", "2,02,649.60 Cr"] },
    { page: 1, row: 11, cells: ["", "", "(made up)", "", "", "", ""] },
    { page: 2, row: 19, cells: ["Statement Summary", "", "", "", "", "", ""] },
  ],
};

describe("a map of a PDF", () => {
  const bank = KINDS[BANK_KIND];

  it("names a line by its page", () => {
    expect([where({ row: 6, page: 1 }), where({ row: 7 })]).toEqual(["Line 6 of page 1", "Row 7"]);
    expect([place(2, 14), place(undefined, 7), place(null, 7)]).toEqual(["page 2, line 14", "row 7", "row 7"]);
    expect(columnName(27, "pdf")).toBe("28");
  });

  it("takes its header from any line, or from a line and the one below it", () => {
    expect(headerProblem(pdfLines, 1)).toBe(""); // past max_preamble: a PDF's header may be on any page
    expect(headerProblem(pdfLines, 1, pdfLines.rows[1].below)).toBe("");
    expect(headerProblem(pdfLines, 1, ["Date", "date"])).toBe("Line 6 of page 1 has two columns titled Date, which a map cannot tell apart.");
    expect(stillNeeded(emptyDraft(bank), bank, "pdf")).toEqual(["the header line"]);
  });

  it("says it reads a PDF, names the columns that wrap, and lists the lines it passes over", () => {
    const draft = filled({ headerPage: 1, wraps: ["narration", "debit", "reference"], skip: [" Opening Balance ", "", "Balance carried forward"] });
    const map = buildMap(draft, HEADER, 1, FORMAT, bank, "pdf");
    expect([map.form, map.wraps, map.skip]).toEqual(["pdf", ["Description"], ["Opening Balance", "Balance carried forward"]]);
    const csv = buildMap(draft, HEADER, 1, FORMAT, bank);
    expect([csv.form, csv.wraps, csv.skip]).toEqual([undefined, undefined, ["Opening Balance", "Balance carried forward"]]);
    expect(describeMap(map)).toEqual(
      expect.arrayContaining([
        ["Form", "A PDF, read line by line"],
        ["May wrap onto the next line", "Description"],
        ["Passed over", "lines starting Opening Balance or Balance carried forward"],
      ]),
    );
  });

  it("passes over the lines the map skips, as the engine does, spaces and capitals aside", () => {
    expect(samplesUnder(pdfSplit, 1, 2, "Statement Summary")).toEqual(["Opening Balance", "Salary, Example Employer (made up)", "Card purchase, Sample Grocers"]);
    expect(samplesUnder(pdfSplit, 1, 2, "Statement Summary", 3, ["opening  balance"])).toEqual(["Salary, Example Employer (made up)", "Card purchase, Sample Grocers", "(made up)"]);
    expect([passedOver(pdfSplit.rows[2], ["OPENING BALANCE"]), passedOver(pdfSplit.rows[3], ["Opening Balance"]), passedOver(pdfSplit.rows[3], [" "])]).toEqual([true, false, false]);
    expect(markersUnder(pdfSplit, 1, 6, "Statement Summary", ["Opening Balance"]).markers).toEqual(["2,05,000.00 Cr", "2,02,649.60 Cr"]);
  });

  it("counts the lines with text in one column alone, as a description wrapped onto the line below", () => {
    expect(onlyIn(pdfSplit, 1, 2, "Statement Summary")).toBe(1);
    expect(onlyIn(pdfSplit, 1, 0, "Statement Summary")).toBe(0);
    expect(onlyIn(pdfSplit, 1, -1)).toBe(0);
  });
});

describe("a map of a company's approved payments", () => {
  const APPROVED = KINDS[APPROVED_KIND];
  // Made-up columns in the layout of Example ERP, invented for the test pack (testpack/payment_samples.py).
  const HEADER_E = ["Voucher No", "Batch", "Vendor", "Vendor A/c No", "IFSC", "Pay From A/c", "Amount (INR)", "Value Date", "Pay By", "Prepared By", "Approved By", "Approved On"];
  const columns = {
    payment_id: "Voucher No",
    beneficiary: "Vendor",
    beneficiary_account: "Vendor A/c No",
    beneficiary_bank_code: "IFSC",
    amount: "Amount (INR)",
    pay_from: "Value Date",
    approved_by: "Approved By",
    approved_on: "Approved On",
  };
  const payment = (changes: Partial<MapDraft> = {}): MapDraft => ({
    ...emptyDraft(APPROVED),
    headerRow: 4,
    columns,
    dates: "DD/MM/YYYY",
    numbers: "1,23,456.78",
    end: "Total",
    title: "Example ERP (made up): approved payment runs",
    ...changes,
  });

  it("asks for each payment's fields and no order, in rupees until the CA says otherwise", () => {
    expect(fieldsFor(emptyDraft(APPROVED), APPROVED).map((field) => field.field)).toEqual([
      "payment_id", "beneficiary", "beneficiary_account", "beneficiary_bank_code", "amount", "pay_from", "approved_by", "approved_on",
      "pay_until", "prepared_by", "source_account", "batch_id", "currency",
    ]);
    expect(emptyDraft(APPROVED).currency).toBe("INR");
    expect(stillNeeded(payment(), APPROVED)).toEqual([]);
    expect(stillNeeded(payment({ columns: { ...columns, approved_on: "" } }), APPROVED)).toEqual(["a column for Approved on"]);
    expect(stillNeeded(payment({ currency: "" }), APPROVED)).toEqual(["a currency column, or the three-letter currency every payment is in"]);
  });

  it("builds a map with the optional columns the file prints, no order, marks, sides or types", () => {
    const all = { ...columns, pay_until: "Pay By", prepared_by: "Prepared By", source_account: "Pay From A/c", batch_id: "Batch" };
    const map = buildMap(payment({ columns: all, marks: true, order: "oldest first" }), HEADER_E, 1, FORMAT, APPROVED);
    expect(map).toEqual({
      format: FORMAT,
      id: "example-erp-made-up-approved-payment-runs",
      version: 1,
      kind: "company.approved_payments",
      title: "Example ERP (made up): approved payment runs",
      currency: "INR",
      header: HEADER_E,
      columns: all,
      dates: "DD/MM/YYYY",
      numbers: "1,23,456.78",
      end: ["Total"],
    });
    expect(describeMap(map)).toEqual(expect.arrayContaining([["Currency of every payment", "INR"], ["Prepared by", "Prepared By"]]));
  });
});

describe("a map of a bank's payment report", () => {
  const REPORT = KINDS[REPORT_KIND];
  const HEADER_B = ["Sr No", "Customer Ref", "UTR No", "Debit Account", "Beneficiary Name", "Beneficiary A/c", "IFSC", "Amount", "Txn Date", "Status", "Remarks"];
  const columns = { beneficiary_account: "Beneficiary A/c", beneficiary_bank_code: "IFSC", amount: "Amount", executed_on: "Txn Date" };
  const report = (changes: Partial<MapDraft> = {}): MapDraft => ({
    ...emptyDraft(REPORT),
    headerRow: 4,
    columns,
    dates: "DD-MMM-YYYY",
    numbers: "123456.78",
    end: "End of report",
    title: "Example Bank (made up): bulk payment status report",
    ...changes,
  });

  it("reads every line as paid when the file prints no status column, and sends no types", () => {
    expect(stillNeeded(report(), REPORT)).toEqual([]);
    const map = buildMap(report({ sides: { SUCCESS: "paid" } }), HEADER_B, 1, FORMAT, REPORT);
    expect([map.types, map.sides, map.columns.status]).toEqual([undefined, undefined, undefined]);
  });

  it("asks what each status means once a status column is chosen, needing one that means paid", () => {
    const withStatus = report({ columns: { ...columns, status: "Status", payment_id: "Customer Ref" } });
    expect(stillNeeded(withStatus, REPORT)).toEqual(["which status means paid, and what each other status means"]);
    expect(stillNeeded({ ...withStatus, sides: { FAILED: "rejected" } }, REPORT)).toEqual(["which status means paid, and what each other status means"]);
    const marked = { ...withStatus, sides: { SUCCESS: "paid", FAILED: "rejected", RETURNED: "returned", PENDING: "" } } as MapDraft;
    expect(stillNeeded(marked, REPORT)).toEqual([]);
    const map = buildMap(marked, HEADER_B, 1, FORMAT, REPORT);
    expect([map.types, map.sides, map.tax_sign]).toEqual([{ SUCCESS: "paid", FAILED: "rejected", RETURNED: "returned" }, undefined, undefined]);
    expect(describeMap(map)).toEqual(expect.arrayContaining([["Status marks", "SUCCESS paid, FAILED rejected, RETURNED returned"]]));
  });
});

describe("a map of a gateway's settlement report", () => {
  const SETTLE = KINDS[SETTLEMENT_KIND];
  const HEADER_G = ["Txn Id", "Txn Type", "Order Ref", "Txn Date", "Amount", "Gateway Fee", "GST on Fee", "Net Amount", "Settlement Id", "Settlement UTR", "Settlement Date"];
  const columns = { entity_id: "Txn Id", created_on: "Txn Date", amount: "Amount", fee: "Gateway Fee", settlement_id: "Settlement Id", settled_on: "Settlement Date" };
  const report = (changes: Partial<MapDraft> = {}): MapDraft => ({
    ...emptyDraft(SETTLE),
    headerRow: 4,
    columns,
    dates: "DD-MM-YYYY",
    numbers: "1,23,456.78",
    end: "Total",
    title: "Example Gateway (made up): settlement report",
    ...changes,
  });

  it("needs a debit and a credit column, or one net column, for what each line gave or took", () => {
    expect(stillNeeded(report(), SETTLE)).toEqual(["a column for Debit", "a column for Credit"]);
    expect(stillNeeded(report({ amounts: "one" }), SETTLE)).toEqual(["a column for Net"]);
    const net = report({ amounts: "one", columns: { ...columns, net: "Net Amount", tax: "GST on Fee" } });
    expect(stillNeeded(net, SETTLE)).toEqual([]);
    const map = buildMap(net, HEADER_G, 1, FORMAT, SETTLE);
    expect([map.columns.net, map.columns.debit, map.columns.tax, map.currency, map.order, map.types]).toEqual(["Net Amount", undefined, "GST on Fee", "INR", undefined, undefined]);
  });

  it("reads every line as a payment without a type column, and asks what each type means once one is chosen", () => {
    const typed = report({ amounts: "one", columns: { ...columns, net: "Net Amount", type: "Txn Type" } });
    expect(stillNeeded(typed, SETTLE)).toEqual(["which type means a payment, and what each other type means"]);
    expect(stillNeeded({ ...typed, sides: { Refund: "refund" } }, SETTLE)).toEqual(["which type means a payment, and what each other type means"]);
    const marked = { ...typed, sides: { Sale: "payment", Refund: "refund", Dispute: "chargeback", Adjustment: "adjustment" } } as MapDraft;
    expect(stillNeeded(marked, SETTLE)).toEqual([]);
    const map = buildMap(marked, HEADER_G, 1, FORMAT, SETTLE);
    expect([map.types, map.sides]).toEqual([{ Sale: "payment", Refund: "refund", Dispute: "chargeback", Adjustment: "adjustment" }, undefined]);
    expect(describeMap(map)).toEqual(expect.arrayContaining([["Types", "Sale payment, Refund refund, Dispute chargeback, Adjustment adjustment"]]));
    const untyped = buildMap(report({ amounts: "one", columns: { ...columns, net: "Net Amount" }, sides: { Sale: "payment" } }), HEADER_G, 1, FORMAT, SETTLE);
    expect(untyped.types).toBeUndefined();
  });

  it("words its guidance for a settlement report's own rows", () => {
    expect([SETTLE.rowNoun, SETTLE.endExample, SETTLE.skipExample, SETTLE.skipPlaceholder]).toEqual(["report line", "Total", "a settlement's subtotal", "Settlement total"]);
  });
});

describe("a map of the AIS's download of sales of securities", () => {
  const SALES = KINDS[AIS_KIND];
  const HEADER_A = ["Sr. No.", "Date of Sale/Transfer", "Security Code (ISIN)", "Security Name", "Security Class", "Quantity", "Sale Consideration", "Cost of Acquisition", "Information Code", "Information Source"];
  const columns = { sold_on: "Date of Sale/Transfer", isin: "Security Code (ISIN)", quantity: "Quantity", sale_consideration: "Sale Consideration" };
  const download = (changes: Partial<MapDraft> = {}): MapDraft => ({
    ...emptyDraft(SALES),
    headerRow: 4,
    columns,
    dates: "DD/MM/YYYY",
    numbers: "1,23,456.78",
    title: "AIS-style download of sales of securities (made-up example)",
    ...changes,
  });

  it("needs the date, the ISIN, the quantity and the value, and gives rupees without asking", () => {
    expect(emptyDraft(SALES).currency).toBe("INR");
    expect(stillNeeded(download({ columns: { sold_on: "Date of Sale/Transfer" } }), SALES)).toEqual([
      "a column for ISIN",
      "a column for Quantity",
      "a column for Sale value",
    ]);
    expect(stillNeeded(download(), SALES)).toEqual([]);
    const named = download({ columns: { ...columns, security: "Security Name", cost_of_acquisition: "Cost of Acquisition", reported_by: "Information Source" } });
    const map = buildMap(named, HEADER_A, 1, FORMAT, SALES);
    expect(map.kind).toBe("ais.sale_of_securities");
    expect([map.columns.isin, map.columns.cost_of_acquisition, map.currency, map.order, map.types, map.sides]).toEqual(["Security Code (ISIN)", "Cost of Acquisition", "INR", undefined, undefined, undefined]);
  });

  it("words its guidance for the AIS's own rows", () => {
    expect([SALES.document, SALES.noun, SALES.rowNoun, SALES.rupeesOnly, SALES.wrapping]).toEqual(["AIS download of sales of securities", ["sale", "sales"], "sale", true, ["security", "reported_by"]]);
  });
});

describe("a map of a Form 26AS download of tax deducted", () => {
  const TDS_LINES = KINDS[TDS_KIND];
  const HEADER_T = ["Sr. No.", "Name of Deductor", "TAN of Deductor", "Section", "Transaction Date", "Status of Booking", "Date of Booking", "Remarks", "Amount Paid / Credited", "Tax Deducted", "TDS Deposited"];
  const columns = {
    deductor: "Name of Deductor",
    tan: "TAN of Deductor",
    section: "Section",
    transaction_date: "Transaction Date",
    amount_paid: "Amount Paid / Credited",
    tax_deducted: "Tax Deducted",
  };
  const download = (changes: Partial<MapDraft> = {}): MapDraft => ({
    ...emptyDraft(TDS_LINES),
    headerRow: 4,
    columns,
    dates: "DD-MMM-YYYY",
    numbers: "1,23,456.78",
    title: "Form 26AS-style download of tax deducted (made-up example)",
    ...changes,
  });

  it("needs the deductor, its TAN, the section, the date and both amounts, and gives rupees without asking", () => {
    expect(emptyDraft(TDS_LINES).currency).toBe("INR");
    expect(stillNeeded(download({ columns: { deductor: "Name of Deductor", tan: "TAN of Deductor" } }), TDS_LINES)).toEqual([
      "a column for Section",
      "a column for Date of payment or credit",
      "a column for Amount paid or credited",
      "a column for Tax deducted",
    ]);
    expect(stillNeeded(download(), TDS_LINES)).toEqual([]);
    const named = download({ columns: { ...columns, booking_status: "Status of Booking", tds_deposited: "TDS Deposited" } });
    const map = buildMap(named, HEADER_T, 1, FORMAT, TDS_LINES);
    expect(map.kind).toBe("tax.tds_lines");
    expect([map.columns.booking_status, map.columns.tds_deposited, map.currency, map.order, map.types, map.sides]).toEqual(["Status of Booking", "TDS Deposited", "INR", undefined, undefined, undefined]);
  });

  it("words its guidance for Form 26AS's own rows", () => {
    expect([TDS_LINES.document, TDS_LINES.noun, TDS_LINES.rowNoun, TDS_LINES.rupeesOnly, TDS_LINES.rupeesSource, TDS_LINES.wrapping]).toEqual([
      "Form 26AS download of tax deducted",
      ["line", "lines"],
      "line",
      true,
      "Form 26AS",
      ["deductor", "remarks"],
    ]);
  });
});
