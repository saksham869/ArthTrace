// The firm's own reference, given once at first start and kept in the data folder (GET and PUT /settings).
// The service checks it with the same rule (firm_ref_problem in service/arth_service/main.py); these are the
// reasons in the screens' words, one at a time, most likely first.

export const SAMPLE_FIRM = "SAMPLE"; // the sample cases' firm, never a firm's own
export const FIRM_EXAMPLE = "FIRM-001";

const SHAPE = /^[A-Za-z0-9][A-Za-z0-9._-]{1,39}$/;
const PAN = /^[A-Za-z]{5}\d{4}[A-Za-z]$/;

export function firmRefProblem(raw: string): string {
  const value = raw.trim();
  if (!value) return "Type your firm's reference.";
  if (/\s/.test(value)) return "Take out the spaces: a firm's reference is a short code, not a name.";
  if (value.length < 2) return "Use at least 2 characters.";
  if (value.length > 40) return `Use at most 40 characters: this one has ${value.length}.`;
  if (!/^[A-Za-z0-9]/.test(value)) return "Start with a letter or a digit.";
  if (!SHAPE.test(value)) return "Use only letters, digits, dots (.), dashes (-) or underscores (_).";
  if (PAN.test(value)) return "This looks like a PAN. Use a short code for your firm instead.";
  if (value.toUpperCase() === SAMPLE_FIRM) return `${SAMPLE_FIRM} is kept for the sample case. Use another reference.`;
  return "";
}

// The firm a page shows when its address names none: the firm's own reference, else the firm of the most
// recent case in this browser, else the demo firm.
export function firmToShow(saved: string | null | undefined, recent: string | undefined, fallback: string): string {
  return saved || recent || fallback;
}
