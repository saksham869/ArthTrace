import { afterEach, describe, expect, it, vi } from "vitest";
import { builtFrom, formulaLine, heldLine, missingTools, reportRows, versionLine } from "@/lib/about";
import { api, type About } from "@/lib/api";

afterEach(() => {
  vi.unstubAllGlobals();
});

const COMMIT = "0123456789abcdef0123456789abcdef01234567";

const about: About = {
  arthtrace: "v0.1",
  commit: COMMIT,
  build: `ArthTrace v0.1, built from commit ${COMMIT}`,
  engine: "0.2.0",
  python: "3.12.13",
  system: "Windows 11",
  platform: "Windows-11-10.0.26100-SP0",
  machine: "AMD64",
  data_dir: "C:\\Users\\Meera\\ArthTrace",
  counts: { cases: 1, runs: 3, firms: 1 },
  firm_ref_saved: true,
  workflows: ["itr3_fno", "fsi_dividends", "funds_ledger", "ledger_bank"],
  tools: {
    ocr: {
      available: true,
      tesseract: "C:\\Program Files\\Tesseract-OCR\\tesseract.exe",
      engine: "tesseract 5.5.3",
      language: "eng",
      languages: ["eng", "osd"],
      problem: null,
      install: "install it with the Windows installer",
      installer: "https://github.com/UB-Mannheim/tesseract/wiki",
    },
    formula_check: {
      available: false,
      program: null,
      problem: "LibreOffice is not installed",
      install: "install it with the Windows installer from https://www.libreoffice.org/download/download/",
      installer: "https://www.libreoffice.org/download/download/",
    },
  },
  report: "ArthTrace support report, made 2026-12-24T10:00:00+00:00\nVersion: v0.1\nCases: 1; runs: 3\n",
};

describe("this copy, in words", () => {
  it("names a release by its version and the commit it was built from", () => {
    expect(versionLine(about)).toBe("ArthTrace v0.1");
    expect(builtFrom(about)).toBe("Built from commit 0123456");
    expect(versionLine({ ...about, arthtrace: null })).toBe("ArthTrace, built with no version named");
  });

  it("says when it runs from the code rather than a release", () => {
    const code = { ...about, arthtrace: null, commit: null, build: null };
    expect(versionLine(code)).toBe("ArthTrace, run from the code rather than a release");
    expect(builtFrom(code)).toBeNull();
  });

  it("counts what the data folder holds", () => {
    expect(heldLine(about)).toBe("1 case and 3 runs");
    expect(heldLine({ ...about, counts: { cases: 0, runs: 0, firms: 0 } })).toBe("0 cases and 0 runs");
  });

  it("shows the whole report with no scrolling", () => {
    expect(reportRows(about.report)).toBe(4);
    expect(reportRows("a\n".repeat(13))).toBe(14);
  });
});

describe("tools on this computer, in words", () => {
  it("says whether working papers' formulas are checked, and why not", () => {
    expect(formulaLine(about.tools.formula_check)).toBe(
      "Working papers are made without the formula check on this computer: LibreOffice is not installed.",
    );
    const found = { ...about.tools.formula_check, available: true, program: "C:\\Program Files\\LibreOffice\\program\\soffice.exe", problem: null };
    expect(formulaLine(found)).toBe("Each working paper's formulas are recalculated by LibreOffice before it is handed over.");
  });

  it("names the tools this computer is missing", () => {
    expect(missingTools(about)).toEqual(["LibreOffice"]);
    const none = { ...about.tools.ocr, available: false };
    expect(missingTools({ ...about, tools: { ...about.tools, ocr: none } })).toEqual(["Tesseract", "LibreOffice"]);
  });

  it("asks the service each time", async () => {
    const seen: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        seen.push(url);
        return new Response(JSON.stringify(about), { status: 200 });
      }),
    );
    expect((await api.about()).report).toBe(about.report);
    await api.about();
    expect(seen).toHaveLength(2);
    expect(seen[0]).toMatch(/\/about$/);
  });
});
