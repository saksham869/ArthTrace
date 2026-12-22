import type { Exception } from "@/lib/api";
import { sentence } from "@/lib/format";
import { CODES } from "@/lib/workflow";

// The heading for an exception: plain words for the codes the engine raises today, else the service's own.
export function exceptionTitle(item: Exception): string {
  if (CODES[item.code]) return CODES[item.code];
  if (typeof item.detail.what === "string" && item.detail.what.trim()) return sentence(item.detail.what);
  return `Exception ${item.code}`;
}

// The service's own sentence, under a heading in plain words; none when the heading already is that sentence.
export function exceptionSubtitle(item: Exception): string {
  return CODES[item.code] && typeof item.detail.what === "string" ? item.detail.what : "";
}

export function statusLabel(status: string): string {
  return status ? status[0].toUpperCase() + status.slice(1) : status;
}

export function statusTone(status: string): "good" | "bad" | "warn" | "info" | "neutral" {
  if (status === "open") return "warn";
  if (status === "accepted") return "good";
  if (status === "rejected") return "bad";
  if (status === "noted") return "info";
  return "neutral";
}

// Detail fields shown as they are, beside the ones with their own section.
const OWN = new Set(["what", "lines", "copies", "excluded", "excluded_if_rejected", "rows"]);

export function plainDetails(detail: Exception["detail"]): [string, string][] {
  return Object.entries(detail)
    .filter(([key, value]) => !OWN.has(key) && (typeof value === "string" || typeof value === "number" || typeof value === "boolean"))
    .map(([key, value]) => [key.replace(/_/g, " "), String(value)]);
}
