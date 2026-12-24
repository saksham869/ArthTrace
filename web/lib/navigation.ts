// Where the app goes after something changes a run. A run never changes: a decision, new CA inputs or a
// change in the firm's rule sign-offs make a new run, and the page moves to it, naming the run it came
// from. Both are run ids (the first 16 hex digits of a manifest hash), never a client's details.

export type RunChange = "decision" | "inputs" | "rules";

const CHANGES: Record<RunChange, string> = {
  decision: "Run updated after your decision",
  inputs: "Run updated after your CA inputs",
  rules: "Run updated after the firm's rule sign-offs",
};

const RUN_ID = /^[0-9a-f]{16}$/;

export function isRunId(value: string | null | undefined): value is string {
  return typeof value === "string" && RUN_ID.test(value);
}

// A run's page and a case's: the id rides in the address's query, so the screens can be built as plain files
// that the service shows itself (arthtrace), with no page per run or case.
export function runPath(id: string): string {
  return `/runs/?id=${encodeURIComponent(id)}`;
}

export function casePath(id: string): string {
  return `/cases/?id=${encodeURIComponent(id)}`;
}

// The address of the new run, carrying the old one so the page can say what happened.
export function runAfterChange(previous: string, next: string, why: RunChange): string {
  if (!isRunId(previous) || !isRunId(next)) throw new Error("not a run id");
  return `${runPath(next)}&from=${previous}&after=${why}`;
}

export type RunBanner = { previous: string; why: RunChange } | null;

// What the address says about how this run came to be; anything that is not a run id is ignored.
export function readRunBanner(current: string, params: { get(name: string): string | null }): RunBanner {
  const previous = params.get("from");
  const why = params.get("after");
  if (!isRunId(previous) || previous === current) return null;
  if (why !== "decision" && why !== "inputs" && why !== "rules") return null;
  return { previous, why };
}

export function bannerText(banner: NonNullable<RunBanner>): string {
  return CHANGES[banner.why];
}

// After a decision or new inputs: the address to move to, or null when the service gave back this same
// run (nothing changed, so there is nothing new to show).
export function afterChange(current: string, next: string, why: RunChange): string | null {
  return next === current ? null : runAfterChange(current, next, why);
}

export type DecisionOutcome = { kind: "move"; href: string } | { kind: "same" } | { kind: "elsewhere"; caseId: string; runId: string };

// What to do with the run a decision gives back. The decision is recorded on the run it was made on, so the
// new run is this case's; if it ever belonged to another case, that is reported, never moved to.
export function afterDecision(current: { id: string; case_id: string }, returned: { id: string; case_id: string }): DecisionOutcome {
  if (returned.case_id !== current.case_id) return { kind: "elsewhere", caseId: returned.case_id, runId: returned.id };
  const href = afterChange(current.id, returned.id, "decision");
  return href ? { kind: "move", href } : { kind: "same" };
}
