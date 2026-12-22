import { describe, expect, it } from "vitest";
import { classify, level } from "@/lib/evidence";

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
