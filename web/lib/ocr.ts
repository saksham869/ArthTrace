// Whether scans can be read on this computer (GET /ocr), in the words the Settings page shows.
import type { OcrStatus } from "./api";

const LANGUAGES: Record<string, string> = { eng: "English" };

export function languageName(code: string): string {
  return LANGUAGES[code] ?? code;
}

export function ocrLine(status: OcrStatus): string {
  if (status.available) return `Scans are read on this computer by ${status.engine ?? "Tesseract"}, in ${languageName(status.language)}.`;
  return `Scanned PDFs cannot be read on this computer yet: ${status.problem ?? "Tesseract is not ready"}.`;
}
