import { afterEach, describe, expect, it, vi } from "vitest";
import { api, type CaseBrief } from "@/lib/api";
import { caseStatus, choices, filtering, filterQuery, matches, NO_FILTERS, readFilters, type CaseFilters } from "@/lib/cases";

afterEach(() => {
  vi.unstubAllGlobals();
});

function brief(over: Partial<CaseBrief> = {}): CaseBrief {
  return {
    id: "4b3bbeb4845d16aa",
    firm_ref: "FIRM-001",
    case_ref: "SYN-001",
    tax_year: "2025-26",
    workflow: "itr3_fno",
    origin: "synthetic",
    created_at: "2026-12-24T09:00:00+00:00",
    updated_at: "2026-12-24T10:00:00+00:00",
    consent: true,
    documents: 2,
    runs: 1,
    latest_run: "4673b64f7c74fa33",
    exceptions: 1,
    open_exceptions: 1,
    ...over,
  };
}

const only = (over: Partial<CaseFilters>): CaseFilters => ({ ...NO_FILTERS, ...over });

describe("a case's next step", () => {
  it("follows the order a case is made in: consent, files, a run, then decisions", () => {
    expect(caseStatus(brief({ consent: false, documents: 0, latest_run: null }))).toEqual({ step: "consent", label: "Needs consent", tone: "neutral" });
    expect(caseStatus(brief({ documents: 0, latest_run: null })).label).toBe("Needs source files");
    expect(caseStatus(brief({ latest_run: null, exceptions: null, open_exceptions: null })).label).toBe("Not run yet");
    expect(caseStatus(brief())).toEqual({ step: "decide", label: "1 exception to decide", tone: "warn" });
    expect(caseStatus(brief({ exceptions: 4, open_exceptions: 3 })).label).toBe("3 exceptions to decide");
    expect(caseStatus(brief({ open_exceptions: 0 }))).toEqual({ step: "done", label: "Every exception decided", tone: "good" });
    expect(caseStatus(brief({ exceptions: 0, open_exceptions: 0 })).label).toBe("No exceptions");
  });
});

describe("the filters", () => {
  it("live in the address, and only the ones that narrow the list", () => {
    const filters = only({ q: " SYN ", year: "2025-26", status: "decide" });
    expect(filterQuery(filters)).toBe("?q=SYN&year=2025-26&status=decide");
    expect(readFilters(new URLSearchParams("q=SYN&year=2025-26&status=decide&id=ignored"))).toEqual(only({ q: "SYN", year: "2025-26", status: "decide" }));
    expect(filterQuery(NO_FILTERS)).toBe("");
    expect(filtering(NO_FILTERS)).toBe(false);
    expect(filtering(only({ origin: "real" }))).toBe(true);
  });

  it("find a case by part of its client reference, in any case, or by the start of its id", () => {
    expect(matches(brief(), only({ q: "syn-0" }))).toBe(true);
    expect(matches(brief(), only({ q: "4b3bbe" }))).toBe(true);
    expect(matches(brief(), only({ q: "16aa" }))).toBe(false); // the end of an id is not its start
    expect(matches(brief(), only({ q: "CLIENT-9" }))).toBe(false);
  });

  it("keep one firm, workflow, year, kind of files or next step", () => {
    expect(matches(brief(), only({ firm: "FIRM-002" }))).toBe(false);
    expect(matches(brief(), only({ workflow: "fsi_dividends" }))).toBe(false);
    expect(matches(brief(), only({ year: "2026-27" }))).toBe(false);
    expect(matches(brief(), only({ origin: "real" }))).toBe(false);
    expect(matches(brief(), only({ firm: "FIRM-001", workflow: "itr3_fno", year: "2025-26", origin: "synthetic", status: "decide" }))).toBe(true);
    expect(matches(brief({ consent: false }), only({ status: "setup" }))).toBe(true);
    expect(matches(brief({ documents: 0 }), only({ status: "setup" }))).toBe(true);
    expect(matches(brief({ open_exceptions: 0 }), only({ status: "done" }))).toBe(true);
    expect(matches(brief(), only({ status: "run" }))).toBe(false);
  });

  it("offer the values the cases have, the newest year first", () => {
    const cases = [
      brief({ firm_ref: "FIRM-B", tax_year: "2025-26" }),
      brief({ firm_ref: "FIRM-A", tax_year: "2026-27", workflow: "fsi_dividends", origin: "real" }),
      brief({ firm_ref: "FIRM-B", tax_year: "2025-26" }),
    ];
    expect(choices(cases)).toEqual({
      firms: ["FIRM-A", "FIRM-B"],
      workflows: ["fsi_dividends", "itr3_fno"],
      years: ["2026-27", "2025-26"],
      origins: ["real", "synthetic"],
    });
  });
});

describe("the case list call", () => {
  it("asks the service for every case and gives the list", async () => {
    const seen: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        seen.push(url);
        return new Response(JSON.stringify({ cases: [brief()] }), { status: 200 });
      }),
    );
    const cases = await api.listCases();
    expect(seen[0]).toMatch(/\/cases$/);
    expect(cases.map((item) => item.case_ref)).toEqual(["SYN-001"]);
  });
});
