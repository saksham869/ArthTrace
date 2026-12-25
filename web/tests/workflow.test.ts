import { describe, expect, it } from "vitest";
import type { CaInputSpec, CaseRecord, Figure, Workflow } from "@/lib/api";
import {
  checkCaInputs,
  formulaCheckText,
  givenInputs,
  groupFigures,
  latestRun,
  orderWorkflows,
  packFiles,
  purposeOf,
  readiness,
  realConsent,
  reviewerProblem,
  syntheticConsent,
  CODES,
  workflowShort,
} from "@/lib/workflow";

const DIVIDENDS: Workflow = {
  id: "fsi_dividends",
  version: "0.2.0",
  title: "Schedule FSI",
  reads: "a dividend statement",
  inputs: ["foreign.dividends"],
  references: ["sbi.tt_buying_rates"],
  ca_inputs: [],
};

const SPECS: CaInputSpec[] = [
  { name: "indian_tax_rate", pattern: "indian_tax_rate", label: "Rate of Indian tax", help: "", unit: "%" },
  { name: "treaty_rate.<country>", pattern: "treaty_rate\\.[A-Z]{2}", label: "Treaty rate", help: "", unit: "%" },
];

function kase(overrides: Partial<CaseRecord> = {}): CaseRecord {
  return {
    id: "e8e3f4f595a0732a",
    firm_ref: "FIRM-DEMO",
    case_ref: "SYN-001",
    tax_year: "2025-26",
    origin: "synthetic",
    workflow: "fsi_dividends",
    documents: [],
    references: {},
    consent: null,
    ...overrides,
  };
}

const file = { name: "statement.pdf", sha256: "8f59", size: 4275 };

describe("consent gates the case", () => {
  it("lists consent first among what a case lacks", () => {
    const state = readiness(kase(), DIVIDENDS);
    expect(state.ready).toBe(false);
    expect(state.consent).toBe(false);
    expect(state.missing).toEqual(["consent", "a source document", "SBI TT buying rates"]);
  });

  it("is ready with consent, a document and every reference file", () => {
    const consent = syntheticConsent("fsi_dividends", new Date("2026-12-22T10:00:00Z"));
    const state = readiness(kase({ consent, documents: [file], references: { "sbi.tt_buying_rates": file } }), DIVIDENDS);
    expect(state).toMatchObject({ ready: true, consent: true, documents: true, missing: [] });
  });

  it("records the service's synthetic test consent, never a real client's", () => {
    const consent = syntheticConsent("ledger_bank", new Date("2026-12-22T10:00:00Z"));
    expect(consent).toEqual({
      notice_version: "synthetic-v1",
      purposes: ["tax_working_paper"],
      data_categories: ["broker_statements", "bank_statements"],
      given_at: "2026-12-22T10:00:00.000Z",
      channel: "synthetic test data",
    });
  });

  it("records a real client's consent as the CA typed it, trimmed", () => {
    const consent = realConsent("itr3_fno", " v3 ", " signed form ", new Date("2026-12-22T10:00:00Z"));
    expect(consent.notice_version).toBe("v3");
    expect(consent.channel).toBe("signed form");
    expect(consent.data_categories).toEqual(["broker_statements"]);
  });
});

describe("CA inputs", () => {
  it("accepts the names the workflow takes, one per country for a family", () => {
    expect(checkCaInputs(SPECS, { indian_tax_rate: "31.2", "treaty_rate.US": "25" })).toEqual([]);
  });

  it("refuses a name the workflow does not take", () => {
    expect(checkCaInputs(SPECS, { "treaty_rate.usa": "25" })).toEqual([{ name: "treaty_rate.usa", problem: "treaty_rate.usa is not an input this workflow takes" }]);
    expect(checkCaInputs(SPECS, { surcharge: "10" })[0].problem).toContain("not an input");
  });

  it("refuses an empty value or one with spaces", () => {
    expect(checkCaInputs(SPECS, { indian_tax_rate: " " })[0].problem).toBe("give a value, or remove this input");
    expect(checkCaInputs(SPECS, { indian_tax_rate: "31 .2" })[0].problem).toBe("a value has no spaces");
  });

  it("treats an empty field as not given, never as zero", () => {
    expect(givenInputs({ indian_tax_rate: "", "treaty_rate.US": " 25 " })).toEqual({ "treaty_rate.US": "25" });
  });
});

describe("a case's latest run", () => {
  it("is the run its inputs gave last, which can be an earlier one again", () => {
    expect(latestRun({ runs: ["1111111111111111", "2222222222222222"], latest_run: "1111111111111111" })).toBe("1111111111111111");
  });

  it("is the last one made when the service does not say", () => {
    expect(latestRun({ runs: ["1111111111111111", "2222222222222222"] })).toBe("2222222222222222");
    expect(latestRun({ runs: [] })).toBeNull();
  });
});

describe("reviewer references", () => {
  it("takes a reference such as CA-01", () => {
    expect(reviewerProblem("CA-01")).toBe("");
    expect(reviewerProblem(" ca_2.b ")).toBe("");
  });

  it("refuses an empty reference or a person's name", () => {
    expect(reviewerProblem("")).toContain("Give a reviewer reference");
    expect(reviewerProblem("Asha Verma")).toContain("no spaces"); // a made-up name
  });
});

describe("words for the run", () => {
  it("says how the working paper's formulas checked", () => {
    expect(formulaCheckText({ status: "passed", checked: 12, problems: [] })).toEqual({ tone: "good", text: "Working paper formulas checked: 12 of 12 match" });
    expect(formulaCheckText({ status: "skipped", checked: 0, problems: [] }).tone).toBe("warn");
    expect(formulaCheckText({ status: "failed", checked: 10, problems: ["B4", "B9"] })).toEqual({ tone: "bad", text: "Working paper formulas checked: 10 of 12 match" });
    expect(formulaCheckText(undefined).tone).toBe("warn");
  });

  it("puts F&O first and keeps the service's order for the rest", () => {
    const listed = ["fsi_dividends", "itr3_fno", "funds_ledger"].map((id) => ({ ...DIVIDENDS, id }));
    expect(orderWorkflows(listed).map((item) => item.id)).toEqual(["itr3_fno", "fsi_dividends", "funds_ledger"]);
  });

  it("lists the files the service puts in each workflow's pack", () => {
    expect(packFiles("fsi_dividends")).toEqual(["working_paper.xlsx", "manifest.json", "manifest.sha256", "findings.json", "documents.json", "dividends.json", "references.json"]);
    expect(packFiles("itr3_fno")).toContain("pnl.json");
  });

  it("groups figures under their schedule, keeping the service's order", () => {
    const figure = (field: string, amount: string | null): Figure => ({ id: `r~${field}`, field, label: field, amount, rule: "R", awaiting_ca_confirmation: true });
    const groups = groupFigures("fsi_dividends", [
      figure("dividends.gross_inr", "21681.18"),
      figure("dividends.country.GB", "8420.00"),
      figure("foreign_tax.credit_inr", null),
      figure("something.new", "1"),
    ]);
    expect(groups.map((group) => [group.title, group.figures.length])).toEqual([
      ["Schedule FSI: dividends from abroad", 2],
      ["Foreign tax credit", 1],
      ["Other figures", 1],
    ]);
    expect(groupFigures("funds_ledger", [figure("ledger.closing_balance", "6749.50")])[0].title).toBe("Funds ledger");
  });
});

describe("a gateway's settlements against the bank", () => {
  it("asks for consent to reconcile payments, not for a tax working paper", () => {
    expect(purposeOf("settlement_bank")).toEqual({ purpose: "payment_reconciliation", words: "reconciling the client's payments" });
    expect(purposeOf("ledger_bank").purpose).toBe("tax_working_paper");
    const at = new Date("2026-12-25T00:00:00Z");
    expect(syntheticConsent("settlement_bank", at)).toMatchObject({
      purposes: ["payment_reconciliation"],
      data_categories: ["gateway_settlements", "bank_statements"],
    });
    expect(realConsent("settlement_bank", " notice-v2 ", " in person ", at).purposes).toEqual(["payment_reconciliation"]);
    expect(realConsent("itr3_fno", "notice-v2", "in person", at).purposes).toEqual(["tax_working_paper"]);
  });

  it("groups its figures, names its files and words its exceptions", () => {
    const figure = (field: string) => ({ id: `r~${field}`, field, label: field, amount: "1.00", entries: 1 }) as Figure;
    const groups = groupFigures("settlement_bank", [figure("settlements.flow.payments"), figure("settlements.settlement.short"), figure("settlements.bank.in")]);
    expect(groups.map((group) => group.title)).toEqual(["How the money flowed", "Settlements", "Bank lines"]);
    expect(packFiles("settlement_bank")).toContain("settlements.json");
    expect(workflowShort("settlement_bank")).toBe("Settlements against the bank");
    expect(Object.keys(CODES)).toEqual(expect.arrayContaining(["E20", "E21", "E22", "E23"]));
  });
});

describe("approved payments against the bank's payment report", () => {
  it("asks for consent to check payments against their approvals, not to reconcile them or for a tax paper", () => {
    expect(purposeOf("payment_execution")).toEqual({ purpose: "payment_assurance", words: "checking the client's payments against their approvals" });
    const at = new Date("2026-12-25T00:00:00Z");
    expect(syntheticConsent("payment_execution", at)).toMatchObject({
      purposes: ["payment_assurance"],
      data_categories: ["approved_payments", "bank_payment_reports"],
    });
    expect(realConsent("payment_execution", " notice-v2 ", " in person ", at).purposes).toEqual(["payment_assurance"]);
  });

  it("groups its figures, names its files and words its exceptions", () => {
    const figure = (field: string) => ({ id: `r~${field}`, field, label: field, amount: "1.00", entries: 1 }) as Figure;
    const groups = groupFigures("payment_execution", [figure("payments.flow.paid"), figure("payments.payment.twice"), figure("payments.line.rejected")]);
    expect(groups.map((group) => group.title)).toEqual(["From approved to paid", "Approved payments", "Bank lines that paid nothing"]);
    expect(packFiles("payment_execution")).toContain("payments.json");
    expect(workflowShort("payment_execution")).toBe("Payments against approvals");
    expect(Object.keys(CODES)).toEqual(expect.arrayContaining(["E24", "E25", "E26", "E27", "E28", "E29", "E30", "E31", "E32"]));
  });
});

describe("the AIS against the tradebooks", () => {
  it("asks for consent to the client's tradebooks and their AIS, for a tax working paper", () => {
    expect(purposeOf("ais_trades")).toEqual({ purpose: "tax_working_paper", words: "a tax working paper" });
    const at = new Date("2026-12-25T00:00:00Z");
    expect(syntheticConsent("ais_trades", at)).toMatchObject({
      purposes: ["tax_working_paper"],
      data_categories: ["broker_statements", "tax_statements"],
    });
  });

  it("groups its figures, names its files and words its exceptions", () => {
    const figure = (field: string) => ({ id: `r~${field}`, field, label: field, amount: "1.00", entries: 1 }) as Figure;
    const groups = groupFigures("ais_trades", [figure("ais.flow.stated"), figure("ais.trades.not_in_ais"), figure("ais.found.difference")]);
    expect(groups.map((group) => group.title)).toEqual(["What the AIS records", "Delivery sales in the tradebooks", "The sales found on both sides"]);
    expect(packFiles("ais_trades")).toContain("ais.json");
    expect(workflowShort("ais_trades")).toBe("AIS against the trades");
    expect([CODES.E33, CODES.E34]).toEqual(["The AIS records a sale that no file in the case shows", "A delivery sale in the tradebooks that the AIS does not list"]);
  });
});

describe("tax deducted against the bank", () => {
  it("asks for consent to the client's Form 26AS and bank statement, for a tax working paper", () => {
    expect(purposeOf("tds_bank")).toEqual({ purpose: "tax_working_paper", words: "a tax working paper" });
    const at = new Date("2026-12-26T00:00:00Z");
    expect(syntheticConsent("tds_bank", at)).toMatchObject({
      purposes: ["tax_working_paper"],
      data_categories: ["tax_statements", "bank_statements"],
    });
  });

  it("groups its figures, names its files and words its exceptions", () => {
    const figure = (field: string) => ({ id: `r~${field}`, field, label: field, amount: "1.00", entries: 1 }) as Figure;
    const groups = groupFigures("tds_bank", [figure("tds.tax.deducted"), figure("tds.income.interest"), figure("tds.bank.no_credit")]);
    expect(groups.map((group) => group.title)).toEqual(["Tax deducted, as Form 26AS gives it", "Income with tax deducted", "Interest and dividends in the bank"]);
    expect(packFiles("tds_bank")).toContain("tds.json");
    expect(workflowShort("tds_bank")).toBe("Tax deducted against the bank");
    expect([CODES.E35, CODES.E36]).toEqual(["Tax deducted that Form 26AS does not mark final", "Interest or a dividend with no bank credit of its net"]);
  });
});
