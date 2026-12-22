import { describe, expect, it } from "vitest";
import type { FirmRules, Rule, RuleSignOff, Workflow } from "@/lib/api";
import {
  awaitingRules,
  caReferenceProblem,
  changedSince,
  changeText,
  confirmedCount,
  confirmedText,
  noteProblem,
  ruleAnchor,
  ruleDates,
  ruleKey,
  rulesByWorkflow,
  rulesHref,
  signOffKey,
  type FirmRule,
} from "@/lib/rules";

const HASH_A = "a".repeat(64);
const HASH_B = "b".repeat(64);

function signOff(changes: Partial<RuleSignOff> = {}): RuleSignOff {
  return {
    rule_id: "PNL-FIFO",
    version: "0.1.0",
    params_sha256: HASH_A,
    confirmed_by: "CA-01",
    confirmed_on: "2026-12-22",
    note: "",
    recorded_at: "2026-12-22T10:00:00+00:00",
    withdrawn_at: null,
    ...changes,
  };
}

function firmRule(changes: Partial<FirmRule> = {}): FirmRule {
  return {
    id: "PNL-FIFO",
    version: "0.1.0",
    basis: "first in, first out",
    params: { method: "FIFO" },
    params_sha256: HASH_A,
    jurisdiction: "IN",
    applies_from: null,
    applies_to: null,
    workflows: ["itr3_fno"],
    confirmation: null,
    ...changes,
  };
}

function runRule(changes: Partial<Rule> = {}): Rule {
  return { id: "PNL-FIFO", version: "0.1.0", params_sha256: HASH_A, ca_confirmed: false, ...changes };
}

function firm(rules: FirmRule[]): FirmRules {
  return { firm_ref: "FIRM-DEMO", rules, confirmations: [] };
}

describe("a rule version", () => {
  it("is known by its id, version and parameter hash, since one version can hold two sets of parameters", () => {
    const rule115 = { id: "FX-SBI-TT", version: "0.1.0", params_sha256: HASH_A };
    const rule206 = { id: "FX-SBI-TT", version: "0.1.0", params_sha256: HASH_B };
    expect(ruleKey(rule115)).not.toBe(ruleKey(rule206));
    expect(ruleAnchor(rule115)).toBe("FX-SBI-TT-0.1.0-aaaaaaaa");
    expect(signOffKey(signOff())).toBe(ruleKey({ id: "PNL-FIFO", version: "0.1.0", params_sha256: HASH_A }));
  });

  it("says when it applies", () => {
    expect(ruleDates({ applies_from: "2025-04-01", applies_to: "2026-03-31" })).toBe("1 Apr 2025 to 31 Mar 2026");
    expect(ruleDates({ applies_from: "2026-04-01", applies_to: null })).toBe("from 1 Apr 2026");
    expect(ruleDates({})).toBe("");
  });

  it("says who confirmed it, as the run recorded", () => {
    expect(confirmedText(runRule({ ca_confirmed: true, confirmed_by: "CA-01", confirmed_on: "2026-12-22" }))).toBe("Confirmed by CA-01 on 22 Dec 2026");
    expect(confirmedText(runRule())).toBe("");
    expect(awaitingRules({ rules: [runRule(), runRule({ id: "TURNOVER-ICAI", ca_confirmed: true })] }).map((rule) => rule.id)).toEqual(["PNL-FIFO"]);
    expect(awaitingRules({})).toEqual([]);
  });
});

describe("a sign-off", () => {
  it("takes the CA's reference, never a name", () => {
    expect(caReferenceProblem("")).toMatch(/reference/);
    expect(caReferenceProblem("Asha Verma")).toMatch(/never a name/);
    expect(caReferenceProblem("123456")).toBe("");
    expect(caReferenceProblem(" CA-01 ")).toBe("");
  });

  it("keeps its note short", () => {
    expect(noteProblem("x".repeat(500))).toBe("");
    expect(noteProblem("x".repeat(501))).toMatch(/500/);
  });
});

describe("the rules page", () => {
  const workflows = [
    { id: "itr3_fno", title: "ITR-3 F&O" },
    { id: "fsi_dividends", title: "Schedule FSI dividends" },
  ] as Workflow[];

  it("lists the rules by workflow, in the workflows' order, and a rule two workflows apply under each", () => {
    const shared = firmRule({ id: "SHARED", workflows: ["fsi_dividends", "itr3_fno"] });
    const groups = rulesByWorkflow([firmRule({ id: "FX", workflows: ["fsi_dividends"] }), firmRule(), shared, firmRule({ id: "NEW", workflows: ["payments"] })], workflows);
    expect(groups.map((group) => [group.workflow, group.title, group.rules.map((rule) => rule.id)])).toEqual([
      ["itr3_fno", "ITR-3 F&O", ["PNL-FIFO", "SHARED"]],
      ["fsi_dividends", "Schedule FSI dividends", ["FX", "SHARED"]],
      ["payments", "payments", ["NEW"]],
    ]);
  });

  it("counts what the firm has confirmed", () => {
    expect(confirmedCount([firmRule(), firmRule({ id: "TURNOVER-ICAI", confirmation: signOff({ rule_id: "TURNOVER-ICAI" }) })])).toBe(1);
  });

  it("links to a firm's rules, and to one rule on that page", () => {
    expect(rulesHref("Mehta & Co")).toBe("/rules?firm=Mehta%20%26%20Co");
    expect(rulesHref(null, { id: "PNL-FIFO", version: "0.1.0", params_sha256: HASH_A })).toBe("/rules#PNL-FIFO-0.1.0-aaaaaaaa");
  });
});

describe("what changed at the firm since a run", () => {
  it("finds a rule confirmed after the run", () => {
    const changes = changedSince([runRule()], firm([firmRule({ confirmation: signOff() })]));
    expect(changes.map(changeText)).toEqual(["PNL-FIFO 0.1.0: confirmed by CA-01 on 22 Dec 2026, after this run"]);
  });

  it("finds a sign-off withdrawn after the run", () => {
    const recorded = runRule({ ca_confirmed: true, confirmed_by: "CA-01", confirmed_on: "2026-12-22" });
    expect(changedSince([recorded], firm([firmRule()])).map(changeText)).toEqual(["PNL-FIFO 0.1.0: the sign-off this run recorded has been withdrawn"]);
  });

  it("finds a rule confirmed again by another CA", () => {
    const recorded = runRule({ ca_confirmed: true, confirmed_by: "CA-01", confirmed_on: "2026-12-22" });
    const now = firm([firmRule({ confirmation: signOff({ confirmed_by: "CA-02", confirmed_on: "2026-12-23" }) })]);
    expect(changedSince([recorded], now).map(changeText)).toEqual(["PNL-FIFO 0.1.0: now confirmed by CA-02 on 23 Dec 2026"]);
  });

  it("finds nothing when the run recorded what the firm holds, or when a sign-off is for other parameters", () => {
    const recorded = runRule({ ca_confirmed: true, confirmed_by: "CA-01", confirmed_on: "2026-12-22" });
    expect(changedSince([recorded], firm([firmRule({ confirmation: signOff() })]))).toEqual([]);
    expect(changedSince([runRule()], firm([firmRule()]))).toEqual([]);
    const otherParameters = firmRule({ params_sha256: HASH_B, confirmation: signOff({ params_sha256: HASH_B }) });
    expect(changedSince([runRule()], firm([firmRule(), otherParameters]))).toEqual([]);
  });
});
