// A backup's check and restore (POST /restore/check and /restore) in the words the Settings page shows.
import type { RestoreClash, RestorePlan } from "./api";
import { formatDateTime, taxYearLabel } from "./format";

function count(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

// "a, b and c"
function joined(parts: string[]): string {
  return parts.length <= 1 ? (parts[0] ?? "") : `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`;
}

function contents(cases = 0, runs = 0, firms = 0): string {
  const parts = [count(cases, "case", "cases"), count(runs, "run", "runs")];
  if (firms > 0) parts.push(`the sign-offs or maps of ${count(firms, "firm", "firms")}`);
  return joined(parts);
}

// "Made on 24 Dec 2026, 15:40 by ArthTrace 0.2.0. It holds 8 cases, 12 runs and the sign-offs or maps of 2 firms."
export function backupWords(plan: RestorePlan): string {
  const made = plan.made_at ? `Made on ${formatDateTime(plan.made_at)}${plan.engine ? ` by ArthTrace ${plan.engine}` : ""}. ` : "";
  return `${made}It holds ${contents(plan.holds.cases, plan.holds.runs, plan.holds.firms)}.`;
}

export function clashName(clash: RestoreClash): string {
  if (clash.kind === "firm") return `the sign-offs or maps of ${clash.firm_ref ?? "a firm"}`;
  const year = clash.tax_year ? `, ${taxYearLabel(clash.tax_year)}` : "";
  return `case ${clash.case_ref ?? clash.id} of ${clash.firm_ref ?? "a firm"}${year}`;
}

// What restoring would do, or did, one sentence each, the change first.
export function restoreWords(plan: RestorePlan): string[] {
  if (plan.clashes.length === 1) {
    return [`Nothing can be restored: ${clashName(plan.clashes[0])} is on this computer with different contents from the backup's copy.`];
  }
  if (plan.clashes.length > 1) {
    const named = plan.clashes.map(clashName).join("; ");
    return [`Nothing can be restored: ${plan.clashes.length} things are on this computer with different contents from the backup's copies: ${named}.`];
  }
  const did = plan.restored === true;
  const lines: string[] = [];
  const { add, kept } = plan;
  if (add.files === 0) {
    lines.push(did ? "Everything in the backup was here already, so nothing changed." : "Everything in this backup is here already, so restoring changes nothing.");
  } else {
    const what = [];
    if (add.cases > 0) what.push(count(add.cases, "case", "cases"));
    if (add.runs > 0) what.push(count(add.runs, "run", "runs"));
    if (add.firms > 0) what.push(`the sign-offs or maps of ${count(add.firms, "firm", "firms")}`);
    if (add.settings) what.push("the firm reference");
    const added = what.length > 0 ? joined(what) : count(add.files, "file", "files");
    lines.push(did ? `Restored ${added}.` : `Restoring adds ${added}.`);
  }
  if (plan.same > 0 && add.files > 0) {
    lines.push(plan.same === 1 ? "1 file is here already, the same, and stays as it is." : `${plan.same} files are here already, the same, and stay as they are.`);
  }
  if (kept.sample_cases > 0 || kept.runs > 0) {
    const ours = [];
    if (kept.sample_cases > 0) ours.push(kept.sample_cases === 1 ? "the sample case" : `${kept.sample_cases} sample cases`);
    if (kept.runs > 0) ours.push(count(kept.runs, "run", "runs"));
    lines.push(`This computer's own copy of ${joined(ours)} stays as it is.`);
  }
  if (kept.settings) lines.push("This copy's firm reference stays as it is.");
  return lines;
}

// The restore button's words: what it adds, or why there is nothing to press.
export function restoreLabel(plan: RestorePlan): string {
  if (plan.add.files === 0) return "Nothing to restore";
  if (plan.add.cases > 0) return `Restore ${count(plan.add.cases, "case", "cases")}`;
  return "Restore the backup";
}
