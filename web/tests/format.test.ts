import { describe, expect, it } from "vitest";
import { exactTitle, formatDate, formatInr, isNegative, isPositive, plainNumber, roundDecimal, shortHash, taxYearLabel, WAITING } from "@/lib/format";

describe("formatInr", () => {
  it("groups in the Indian way: thousands, then lakhs and crores", () => {
    expect(formatInr("477541.750000")).toBe("₹4,77,541.75");
    expect(formatInr("1133592.75")).toBe("₹11,33,592.75");
    expect(formatInr("21681.18")).toBe("₹21,681.18");
    expect(formatInr("123456789.5")).toBe("₹12,34,56,789.50");
    expect(formatInr("999")).toBe("₹999.00");
    expect(formatInr("0")).toBe("₹0.00");
  });

  it("shows a negative amount with its sign before the rupee", () => {
    expect(formatInr("-4150.000000")).toBe("-₹4,150.00");
    expect(formatInr("-45.00")).toBe("-₹45.00");
  });

  it("rounds half away from zero on the digits, never through a float", () => {
    expect(formatInr("0.005")).toBe("₹0.01");
    expect(formatInr("2.675")).toBe("₹2.68"); // a float would give 2.67
    expect(formatInr("99999.995")).toBe("₹1,00,000.00");
    expect(formatInr("-0.004")).toBe("₹0.00"); // no negative zero
    expect(formatInr("123456789012345678.995")).toBe("₹1,23,45,67,89,01,23,45,679.00"); // beyond float precision
  });

  it("shows a figure that waits for the CA as waiting, never as ₹0", () => {
    expect(formatInr(null)).toBe(WAITING);
    expect(formatInr(undefined)).toBe(WAITING);
    expect(WAITING).toBe("Waiting for CA input");
  });

  it("shows anything that is not a decimal exactly as the service sent it", () => {
    expect(formatInr("n/a")).toBe("n/a");
  });
});

describe("decimal helpers", () => {
  it("rounds to the places asked", () => {
    expect(roundDecimal("3200.000000", 2)).toEqual({ negative: false, whole: "3200", fraction: "00" });
    expect(roundDecimal("-0.5", 0)).toEqual({ negative: true, whole: "1", fraction: "" });
    expect(roundDecimal("abc")).toBeNull();
  });

  it("tells sign and zero from the digits", () => {
    expect(isNegative("-45.00")).toBe(true);
    expect(isNegative("-0.00")).toBe(false);
    expect(isNegative(null)).toBe(false);
    expect(isPositive("0.00")).toBe(false);
    expect(isPositive("0.01")).toBe(true);
    expect(isPositive("-3")).toBe(false);
    expect(isPositive(null)).toBe(false);
  });

  it("keeps the exact value for the title", () => {
    expect(exactTitle("477541.750000")).toContain("477541.750000");
    expect(exactTitle(null)).toBeUndefined();
  });
});

describe("words and dates", () => {
  it("labels the tax year for people and keeps the service's form", () => {
    expect(taxYearLabel("2025-26")).toBe("FY 2025-26");
    expect(taxYearLabel("odd")).toBe("odd");
  });

  it("reads a date-only string as written, without a time zone", () => {
    expect(formatDate("2025-04-01")).toBe("1 Apr 2025");
    expect(formatDate("2026-03-31")).toBe("31 Mar 2026");
    expect(formatDate("")).toBe("");
  });

  it("shortens hashes and trailing zeros", () => {
    expect(shortHash("a3f9e1c0ffee7c21aa")).toBe("a3f9e1…21aa");
    expect(shortHash("short")).toBe("short");
    expect(plainNumber("290.200000")).toBe("290.2");
    expect(plainNumber("563.000000")).toBe("563");
  });
});
