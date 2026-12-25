import { describe, expect, it } from "vitest";
import { classify, dividendLines, level, OWN_ROW } from "@/lib/evidence";

const value = { id: "r~x", field: "x", label: "x", amount: "1.00" };
const rule = { id: "R", version: "0.1.0", params_sha256: "", ca_confirmed: false };

describe("evidence shapes", () => {
  it("names each answer the evidence endpoint gives", () => {
    const shapes: [Record<string, unknown>, string][] = [
      [{ value, rule, matches: [], next: [] }, "figure"],
      [{ value, rule, match: {}, trades: [] }, "match"],
      [{ value, rules: [rule], conversions: [], next: [] }, "dividends"],
      [{ value, rule, conversion: {}, dividend: {}, rate: {} }, "conversion"],
      [{ value, rules: [rule], figures: {}, waiting_for: [], lines: [], next: [] }, "credit"],
      [{ value, rule, conversion: {}, dividend: {}, rate: {}, treaty: {} }, "tax"],
      [{ value, rule, entries: [], next: [] }, "ledger"],
      [{ value, rule, entry: {}, balance: {} }, "entry"],
      [{ value, rule, lines: [], next: [] }, "recon"],
      [{ value, rule, status: "matched", said: "", link: null, ledger: [], bank: [] }, "line"],
    ];
    for (const [body, kind] of shapes) expect(classify(body).kind).toBe(kind);
  });

  it("shows nothing it does not understand", () => {
    expect(classify({ something: "else" }).kind).toBe("unknown");
    expect(classify(null).kind).toBe("unknown");
  });

  it("knows a figure from a record", () => {
    expect(level("credit")).toBe("figure");
    expect(level("tax")).toBe("record");
    expect(level("unknown")).toBe("unknown");
  });
});

describe("a dividend's lines in its file", () => {
  const dividend = { file: "activity.csv", page: null, row: 7, cells: { Type: "Dividend", Amount: "40.00" } };
  const tax = { file: "activity.csv", page: null, row: 8, cells: { Type: "Withholding Tax", Amount: "-10.00" } };

  it("shows the row that gave the tax after the dividend's, where the tax is on a row of its own", () => {
    const lines = dividendLines({ source: dividend, tax_source: tax }, "The dividend and its tax as the statement has them");
    expect(lines.map((line) => [line.title, line.source.row])).toEqual([
      ["The dividend as the statement has it", 7],
      ["The tax withheld on it, on a row of its own", 8],
    ]);
    expect(OWN_ROW).toContain("pay date, ISIN and currency");
  });

  it("shows the dividend's row alone where the statement prints the tax beside it", () => {
    expect(dividendLines({ source: dividend }, "The dividend and its tax as the statement has them")).toEqual([
      { title: "The dividend and its tax as the statement has them", source: dividend },
    ]);
  });
});

describe("a settlement's evidence", () => {
  it("reads as a pairing when it names the report's side and the bank's", () => {
    const body = { value, rule, status: "credited short", said: "", link: null, sides: { left: "Report", right: "Bank" }, report: [], bank: [] };
    expect(classify(body).kind).toBe("line");
    expect(classify({ value, rule, status: "matched", said: "", link: null, bank: [] }).kind).toBe("unknown");
  });
});

describe("an approved payment's evidence", () => {
  it("reads as a pairing of the approved list's side and the bank report's, with how they paired", () => {
    const body = {
      value,
      rule,
      status: "paid more than once",
      said: "the bank paid it 2 times for one approval (exception E28)",
      link: { id: "l1", kind: "payment_id", left_total: "48500.00", right_total: "97000.00", difference: "48500.00" },
      paired_by: "payment id",
      sides: { left: "Approved", right: "Bank report" },
      report: [],
      bank: [],
    };
    expect(classify(body).kind).toBe("line");
    expect(classify({ value, rule, lines: [], next: [] }).kind).toBe("recon");
  });
});
