// The rules the engine applies and a firm's sign-offs on them (GET /firms/{firm}/rules). A sign-off covers one
// rule version exactly: its id, its version and the hash of its parameters. Runs never change, so a sign-off
// made after a run shows on the case's next run, never on that one.
import type { FirmRules, Rule, RuleSignOff, Workflow } from "./api";
import { formatDate } from "./format";

export type RuleRef = { id: string; version: string; params_sha256: string };

export function ruleKey(rule: RuleRef): string {
  return `${rule.id}@${rule.version}#${rule.params_sha256}`;
}

export function signOffKey(item: Pick<RuleSignOff, "rule_id" | "version" | "params_sha256">): string {
  return ruleKey({ id: item.rule_id, version: item.version, params_sha256: item.params_sha256 });
}

// An id for a rule version on the page, for links such as /rules#PNL-FIFO-0.1.0-af1068a9.
export function ruleAnchor(rule: RuleRef): string {
  return `${rule.id}-${rule.version}-${rule.params_sha256.slice(0, 8)}`;
}

// "1 Apr 2025 to 31 Mar 2026", "from 1 Apr 2026", or "" for a rule that applies on any date.
export function ruleDates(rule: { applies_from?: string | null; applies_to?: string | null }): string {
  if (rule.applies_from && rule.applies_to) return `${formatDate(rule.applies_from)} to ${formatDate(rule.applies_to)}`;
  if (rule.applies_from) return `from ${formatDate(rule.applies_from)}`;
  if (rule.applies_to) return `until ${formatDate(rule.applies_to)}`;
  return "";
}

// "Confirmed by CA-01 on 22 Dec 2026" for a rule a run recorded as confirmed; "" for one that waits.
export function confirmedText(rule: Pick<Rule, "ca_confirmed" | "confirmed_by" | "confirmed_on">): string {
  if (!rule.ca_confirmed) return "";
  if (rule.confirmed_by && rule.confirmed_on) return `Confirmed by ${rule.confirmed_by} on ${formatDate(rule.confirmed_on)}`;
  return "CA confirmed";
}

export function signOffText(item: Pick<RuleSignOff, "confirmed_by" | "confirmed_on">): string {
  return `Confirmed by ${item.confirmed_by} on ${formatDate(item.confirmed_on)}`;
}

// The CA's reference on a sign-off, checked as the service checks it: a membership number or the firm's own
// reference for the CA, never a name, so it has no spaces.
export function caReferenceProblem(value: string): string {
  const text = value.trim();
  if (!text) return "Give the CA's reference, such as a membership number.";
  if (!/^[A-Za-z0-9._-]{1,32}$/.test(text)) {
    return "Use a reference such as a membership number: letters, digits, dot, dash or underscore, never a name.";
  }
  return "";
}

export const NOTE_LIMIT = 500;

export function noteProblem(value: string): string {
  return value.trim().length > NOTE_LIMIT ? `Keep the note to ${NOTE_LIMIT} characters.` : "";
}

export type FirmRule = FirmRules["rules"][number];
export type WorkflowRules = { workflow: string; title: string; rules: FirmRule[] };

// The rules by workflow, in the order the workflows are listed; a rule two workflows apply is under each,
// and a workflow the list does not know comes last, under its id.
export function rulesByWorkflow(rules: FirmRule[], workflows: Workflow[]): WorkflowRules[] {
  const titles = new Map(workflows.map((workflow) => [workflow.id, workflow.title]));
  const ids = [...new Set([...workflows.map((workflow) => workflow.id), ...rules.flatMap((rule) => rule.workflows)])];
  return ids
    .map((id) => ({ workflow: id, title: titles.get(id) ?? id, rules: rules.filter((rule) => rule.workflows.includes(id)) }))
    .filter((group) => group.rules.length > 0);
}

export function confirmedCount(rules: FirmRule[]): number {
  return rules.filter((rule) => rule.confirmation).length;
}

// A rule a run applied whose sign-off at the firm is no longer what the run recorded: confirmed since the
// run, withdrawn since, or confirmed again by another CA or on another day. Any of these makes the case's
// next run a new one.
export type RuleChange = { rule: Rule; now: RuleSignOff | null };

export function changedSince(runRules: Rule[], firm: FirmRules): RuleChange[] {
  const active = new Map(firm.rules.flatMap((rule) => (rule.confirmation ? [[ruleKey(rule), rule.confirmation] as const] : [])));
  return runRules.flatMap((rule) => {
    const now = active.get(ruleKey(rule)) ?? null;
    const recorded = rule.ca_confirmed ? `${rule.confirmed_by ?? ""}|${rule.confirmed_on ?? ""}` : null;
    const current = now ? `${now.confirmed_by}|${now.confirmed_on}` : null;
    return recorded === current ? [] : [{ rule, now }];
  });
}

export function changeText(change: RuleChange): string {
  const name = `${change.rule.id} ${change.rule.version}`;
  if (!change.now) return `${name}: the sign-off this run recorded has been withdrawn`;
  const by = `${change.now.confirmed_by} on ${formatDate(change.now.confirmed_on)}`;
  return change.rule.ca_confirmed ? `${name}: now confirmed by ${by}` : `${name}: confirmed by ${by}, after this run`;
}

// The rules a run applied that no CA had confirmed when it was made.
export function awaitingRules(run: { rules?: Rule[] }): Rule[] {
  return (run.rules ?? []).filter((rule) => !rule.ca_confirmed);
}

export function rulesHref(firmRef: string | null | undefined, rule?: RuleRef): string {
  const query = firmRef ? `?firm=${encodeURIComponent(firmRef)}` : "";
  return `/rules${query}${rule ? `#${ruleAnchor(rule)}` : ""}`;
}
