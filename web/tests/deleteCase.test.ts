import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "@/lib/api";
import { deleteConfirmed, deletedWords, deleteNotice, notDeletedWords } from "@/lib/cases";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("deleting a case, in words", () => {
  it("says what goes from this computer before the CA confirms it", () => {
    expect(deleteNotice(2, 1)).toBe(
      "This deletes the case from this computer, with its 2 files, its run and the run's working papers. It cannot be undone. A backup made before keeps its copy.",
    );
    expect(deleteNotice(1, 3)).toBe(
      "This deletes the case from this computer, with its 1 file, its 3 runs and their working papers. It cannot be undone. A backup made before keeps its copy.",
    );
    expect(deleteNotice(0, 0)).toBe("This deletes the case from this computer. It cannot be undone. A backup made before keeps its copy.");
  });

  it("goes ahead only on the client reference as the case has it", () => {
    expect(deleteConfirmed("  SYN-101 ", "SYN-101")).toBe(true);
    expect(deleteConfirmed("syn-101", "SYN-101")).toBe(false);
    expect(deleteConfirmed("SYN-10", "SYN-101")).toBe(false);
    expect(deleteConfirmed("", "SYN-101")).toBe(false);
  });

  it("says what was deleted, and why not when it was not", () => {
    const result = { deleted: "0123456789abcdef", firm_ref: "FIRM-001", case_ref: "SYN-101", tax_year: "2025-26", documents: 2, runs: 1 };
    expect(deletedWords(result)).toBe("Case SYN-101 is deleted from this computer, with its 2 files and 1 run.");
    expect(deletedWords({ ...result, documents: 0, runs: 0 })).toBe("Case SYN-101 is deleted from this computer.");
    const held = "case SYN-101 was not deleted: one of its files is open in another program, such as a working paper in Excel. Close it, then delete the case again";
    expect(notDeletedWords("SYN-101", held)).toBe(
      "Case SYN-101 was not deleted: one of its files is open in another program, such as a working paper in Excel. Close it, then delete the case again.",
    );
    expect(notDeletedWords("SYN-101", "The ArthTrace service could not be reached. Start it, then try again.")).toBe(
      "Case SYN-101 was not deleted. The ArthTrace service could not be reached. Start it, then try again.",
    );
  });

  it("asks the service to delete with the client reference typed", async () => {
    const seen: { url: string; method?: string }[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        seen.push({ url, method: init?.method });
        return new Response(JSON.stringify({ deleted: "0123456789abcdef", firm_ref: "F", case_ref: "A&B 1", tax_year: "2025-26", documents: 0, runs: 0 }), { status: 200 });
      }),
    );
    expect((await api.deleteCase("0123456789abcdef", "A&B 1")).case_ref).toBe("A&B 1");
    expect(seen).toHaveLength(1);
    expect(seen[0].method).toBe("DELETE");
    expect(seen[0].url).toMatch(/\/cases\/0123456789abcdef\?confirm=A%26B%201$/);
  });
});
