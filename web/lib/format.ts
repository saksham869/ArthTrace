// Formatting for people. Every amount arrives from the service as an exact decimal string; nothing here
// does arithmetic on money with floating point. Rounding for display is done on the digits themselves.

export const WAITING = "Waiting for CA input";

const DECIMAL = /^(-)?(\d+)(?:\.(\d+))?$/;

// "4,77,541.75" from "477541", "75": the Indian grouping, thousands then lakhs and crores.
function groupIndian(digits: string): string {
  if (digits.length <= 3) return digits;
  const last = digits.slice(-3);
  let head = digits.slice(0, -3);
  const groups: string[] = [];
  while (head.length > 2) {
    groups.unshift(head.slice(-2));
    head = head.slice(0, -2);
  }
  if (head) groups.unshift(head);
  return `${groups.join(",")},${last}`;
}

// Adds one to a string of digits: "0999" -> "1000".
function increment(digits: string): string {
  const out = digits.split("");
  for (let i = out.length - 1; i >= 0; i -= 1) {
    if (out[i] !== "9") {
      out[i] = String(Number(out[i]) + 1);
      return out.join("");
    }
    out[i] = "0";
  }
  return `1${out.join("")}`;
}

// The value rounded to `places` decimals, half away from zero, as sign, whole part and fraction digits.
export function roundDecimal(value: string, places = 2): { negative: boolean; whole: string; fraction: string } | null {
  const match = DECIMAL.exec(value.trim());
  if (!match) return null;
  const [, sign, wholeRaw, fractionRaw = ""] = match;
  let whole = wholeRaw.replace(/^0+(?=\d)/, "");
  let fraction = fractionRaw.padEnd(places + 1, "0");
  const roundUp = Number(fraction[places]) >= 5;
  fraction = fraction.slice(0, places);
  if (roundUp) {
    const bumped = increment(whole + fraction);
    whole = bumped.slice(0, bumped.length - places) || "0";
    fraction = places ? bumped.slice(-places) : "";
  }
  const zero = /^0*$/.test(whole + fraction);
  return { negative: Boolean(sign) && !zero, whole, fraction };
}

// ₹12,34,567.89 from "1234567.891". null or undefined is a figure that waits for the CA, never ₹0.
export function formatInr(value: string | number | null | undefined): string {
  if (value === null || value === undefined) return WAITING;
  const text = typeof value === "number" ? String(value) : value;
  const rounded = roundDecimal(text, 2);
  if (!rounded) return text; // not a decimal: shown exactly as the service sent it
  return `${rounded.negative ? "-" : ""}₹${groupIndian(rounded.whole)}.${rounded.fraction}`;
}

export function isNegative(value: string | null | undefined): boolean {
  return typeof value === "string" && value.trim().startsWith("-") && Boolean(roundDecimal(value)?.negative);
}

// True when a decimal string is above zero, decided on its digits: never through a float.
export function isPositive(value: string | null | undefined): boolean {
  if (typeof value !== "string") return false;
  const match = DECIMAL.exec(value.trim());
  return Boolean(match) && !match![1] && /[1-9]/.test(match![2] + (match![3] ?? ""));
}

// What a title attribute shows: the exact value the service sent, when the display rounds it.
export function exactTitle(value: string | null | undefined, currency = "INR"): string | undefined {
  if (value === null || value === undefined) return undefined;
  return `${value} ${currency} (exact, as the service sent it)`;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

// "16 Apr 2025" from "2025-04-16": a date-only string is read as written, never through a time zone.
export function formatDate(value: string | null | undefined): string {
  if (!value) return "";
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  if (!match) return value;
  return `${Number(match[3])} ${MONTHS[Number(match[2]) - 1]} ${match[1]}`;
}

// "19 Dec 2026, 00:42" in this computer's time, for a timestamp with its zone.
export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "";
  const when = new Date(value);
  if (Number.isNaN(when.getTime())) return value;
  const day = `${when.getDate()} ${MONTHS[when.getMonth()]} ${when.getFullYear()}`;
  return `${day}, ${String(when.getHours()).padStart(2, "0")}:${String(when.getMinutes()).padStart(2, "0")}`;
}

// "a3f9e1…7c21": a hash short enough for a table; the full value goes in a title.
export function shortHash(value: string, head = 6, tail = 4): string {
  return value.length <= head + tail + 1 ? value : `${value.slice(0, head)}…${value.slice(-tail)}`;
}

export function fileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} bytes`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function plural(count: number, word: string, many = `${word}s`): string {
  return `${count.toLocaleString("en-IN")} ${count === 1 ? word : many}`;
}

// "FY 2025-26" for people; the service keeps "2025-26".
export function taxYearLabel(year: string): string {
  return /^\d{4}-\d{2}$/.test(year) ? `FY ${year}` : year;
}

// A price or quantity as the file wrote it, without trailing zeros: "290.200000" -> "290.2".
export function plainNumber(value: string | number): string {
  return String(value).replace(/(\.\d*?[1-9])0+$/, "$1").replace(/\.0+$/, "");
}

export function sentence(text: string): string {
  const trimmed = text.trim();
  if (!trimmed) return trimmed;
  const first = trimmed.charAt(0).toUpperCase() + trimmed.slice(1);
  return /[.!?)]$/.test(first) ? first : `${first}.`;
}
