import { describe, expect, it } from "vitest";
import { forgetCase, readRecent, readTheme, RECENT_KEY, rememberCase, writeTheme } from "@/lib/storage";

function memory() {
  const items = new Map<string, string>();
  return {
    items,
    getItem: (key: string) => items.get(key) ?? null,
    setItem: (key: string, value: string) => void items.set(key, value),
    removeItem: (key: string) => void items.delete(key),
  };
}

const entry = { case_id: "edc773e8b1d76b7d", firm_ref: "FIRM-DEMO", case_ref: "SYN-FNO", tax_year: "2025-26", workflow: "itr3_fno" };

describe("recent cases on this computer", () => {
  it("keeps only references and ids", () => {
    const storage = memory();
    rememberCase({ ...entry, last_run_id: "02abddc227b79b05", documents: ["statement.pdf"], pan: "ABCDE1234F" } as never, storage);
    const stored = JSON.parse(storage.items.get(RECENT_KEY)!);
    expect(stored).toEqual([{ ...entry, last_run_id: "02abddc227b79b05" }]);
    expect(Object.keys(stored[0]).sort()).toEqual(["case_id", "case_ref", "firm_ref", "last_run_id", "tax_year", "workflow"]);
  });

  it("puts the latest case first, once, and keeps its last run when none is given", () => {
    const storage = memory();
    rememberCase({ ...entry, last_run_id: "02abddc227b79b05" }, storage);
    rememberCase({ ...entry, case_id: "329a4b6d0d09099c", case_ref: "SYN-LED", workflow: "funds_ledger" }, storage);
    const list = rememberCase(entry, storage);
    expect(list.map((item) => item.case_id)).toEqual(["edc773e8b1d76b7d", "329a4b6d0d09099c"]);
    expect(list[0].last_run_id).toBe("02abddc227b79b05");
    expect(list[1].last_run_id).toBeNull();
  });

  it("refuses an entry whose ids are not the service's", () => {
    const storage = memory();
    expect(rememberCase({ ...entry, case_id: "../../etc" }, storage)).toEqual([]);
    expect(rememberCase({ ...entry, last_run_id: "not-a-run" }, storage)).toEqual([]);
  });

  it("removes a case from the list only", () => {
    const storage = memory();
    rememberCase(entry, storage);
    expect(forgetCase(entry.case_id, storage)).toEqual([]);
    expect(readRecent(storage)).toEqual([]);
  });

  it("survives a broken list, a full store or no store at all", () => {
    const storage = memory();
    storage.items.set(RECENT_KEY, "{not json");
    expect(readRecent(storage)).toEqual([]);
    storage.items.set(RECENT_KEY, JSON.stringify([{ case_id: "zzz" }, { ...entry, last_run_id: null }]));
    expect(readRecent(storage)).toEqual([{ ...entry, last_run_id: null }]);
    const full = { ...memory(), setItem: () => { throw new Error("QuotaExceededError"); } };
    expect(() => rememberCase(entry, full)).not.toThrow();
    expect(readRecent(null)).toEqual([]);
  });

  it("keeps at most twenty cases", () => {
    const storage = memory();
    for (let index = 0; index < 25; index += 1) rememberCase({ ...entry, case_id: index.toString(16).padStart(16, "0") }, storage);
    expect(readRecent(storage)).toHaveLength(20);
  });

  it("remembers the theme and nothing else under its key", () => {
    const storage = memory();
    writeTheme("dark", storage);
    expect(readTheme(storage)).toBe("dark");
    storage.items.set("arthtrace.theme", "neon");
    expect(readTheme(storage)).toBeNull();
  });
});
