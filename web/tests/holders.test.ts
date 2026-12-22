import { describe, expect, it } from "vitest";
import type { Exception, HolderCheck, HolderMarkPlace } from "@/lib/api";
import { holderLine, holderPlaces, placeText } from "@/lib/holders";
import { exceptionTitle } from "@/components/exceptions/words";

const LEDGER = "a".repeat(64);
const BANK = "b".repeat(64);
const TRADES = "c".repeat(64);

function mark(changes: Partial<HolderMarkPlace> = {}): HolderMarkPlace {
  return { id: "m".repeat(64), kind: "name", issuer: "", label: "Client Name", page: 1, row: 3, masked: false, ...changes };
}

function check(changes: Partial<HolderCheck> = {}): HolderCheck {
  return {
    check: { id: "HOLDER-MATCH", version: "0.1.0" },
    verdict: "same",
    linked_by: ["name"],
    raised: [],
    documents: [
      { document_sha256: LEDGER, holder: "h1", marks: [mark({ kind: "tax_id", label: "PAN", row: 2 }), mark()] },
      { document_sha256: BANK, holder: "h1", marks: [mark({ label: "account_holder", page: null, row: 2 })] },
      { document_sha256: TRADES, holder: null, marks: [] },
    ],
    holders: [{ id: "h1", documents: [LEDGER, BANK] }],
    comparisons: [],
    ...changes,
  };
}

describe("the holder check in words", () => {
  it("says the files are one holder's, how they are linked, and which files were not checked", () => {
    expect(holderLine(check())).toEqual({
      tone: "good",
      title: "Every file that names its holder names the same one",
      detail: "2 files, linked by name. 1 file names no holder and was not checked.",
    });
    expect(holderLine(check({ linked_by: ["name", "tax_id"] }))?.detail).toMatch(/^2 files, linked by name and PAN\./);
  });

  it("warns when one holder's files give names that differ", () => {
    const line = holderLine(check({ linked_by: ["tax_id"], raised: ["E18"] }));
    expect(line?.tone).toBe("warn");
    expect(line?.detail).toMatch(/share a PAN, but their names differ/);
  });

  it("is a stop sign when the files name different holders", () => {
    expect(holderLine(check({ verdict: "different", raised: ["E17"] }))).toMatchObject({ tone: "bad", title: "These files name different holders" });
  });

  it("says so when no file, or one file, names a holder, and says nothing for a run made before the check", () => {
    expect(holderLine(check({ verdict: "none" }))?.title).toBe("No file names its holder");
    expect(holderLine(check({ verdict: "single" }))?.tone).toBe("info");
    expect(holderLine(check({ verdict: "unsure" }))?.title).toBe("ArthTrace could not confirm one holder");
    expect(holderLine(null)).toBeNull();
    expect(holderLine(undefined)).toBeNull();
  });
});

describe("where each file names its holder", () => {
  it("gives each file's places, never a value", () => {
    expect(placeText(mark({ page: null, row: 2, label: "account_holder" }))).toBe("account_holder (row 2)");
    expect(holderPlaces(check(), { [LEDGER]: "ledger.pdf", [BANK]: "bank.csv" })).toEqual([
      { file: "ledger.pdf", where: "PAN (page 1, line 2); Client Name (page 1, line 3)" },
      { file: "bank.csv", where: "account_holder (row 2)" },
      { file: expect.stringMatching(/^c+/), where: "names no holder" },
    ]);
  });

  it("names the two holder exceptions in plain words", () => {
    const base = { id: "x", check: { id: "HOLDER-MATCH", version: "0.1.0" }, severity: "high", record_ids: [], status: "open", detail: {} };
    expect(exceptionTitle({ ...base, code: "E17" } as unknown as Exception)).toBe("The files name different holders");
    expect(exceptionTitle({ ...base, code: "E18" } as unknown as Exception)).toBe("The files may name one holder, which a CA confirms");
  });
});
