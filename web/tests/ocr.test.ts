import { afterEach, describe, expect, it, vi } from "vitest";
import { api, type OcrStatus } from "@/lib/api";
import { languageName, ocrLine } from "@/lib/ocr";

afterEach(() => {
  vi.unstubAllGlobals();
});

const ready: OcrStatus = {
  available: true,
  tesseract: "C:\\Program Files\\Tesseract-OCR\\tesseract.exe",
  engine: "tesseract 5.5.3",
  language: "eng",
  languages: ["eng", "osd"],
  problem: null,
  install: "install it with the Windows installer",
  installer: "https://github.com/UB-Mannheim/tesseract/wiki",
};

describe("reading scans, in words", () => {
  it("names the Tesseract that reads them, and its language", () => {
    expect(ocrLine(ready)).toBe("Scans are read on this computer by tesseract 5.5.3, in English.");
    expect(languageName("hin")).toBe("hin");
  });

  it("says why they cannot be read yet", () => {
    const missing = { ...ready, available: false, tesseract: null, engine: null, problem: "Tesseract is not installed, and ArthTrace reads scans with it" };
    expect(ocrLine(missing)).toBe("Scanned PDFs cannot be read on this computer yet: Tesseract is not installed, and ArthTrace reads scans with it.");
  });

  it("asks the service each time", async () => {
    const seen: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        seen.push(url);
        return new Response(JSON.stringify(ready), { status: 200 });
      }),
    );
    await api.ocr();
    await api.ocr();
    expect(seen).toHaveLength(2);
    expect(seen[0]).toMatch(/\/ocr$/);
  });
});
