import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { firmRefProblem, firmToShow } from "@/lib/settings";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("a firm's reference", () => {
  it("is a short code", () => {
    for (const good of ["FIRM-001", "FIRM.002_B", "ka", "  FIRM-001  ", "9DELHI", "F".repeat(40)]) {
      expect(firmRefProblem(good), good).toBe("");
    }
  });

  it("is refused with the reason a CA can act on, as the service refuses it", () => {
    expect(firmRefProblem("")).toBe("Type your firm's reference.");
    expect(firmRefProblem("   ")).toBe("Type your firm's reference.");
    expect(firmRefProblem("Rahul Mehta")).toBe("Take out the spaces: a firm's reference is a short code, not a name.");
    expect(firmRefProblem("F")).toBe("Use at least 2 characters.");
    expect(firmRefProblem("F".repeat(41))).toBe("Use at most 40 characters: this one has 41.");
    expect(firmRefProblem("-FIRM")).toBe("Start with a letter or a digit.");
    expect(firmRefProblem("FIRM/01")).toBe("Use only letters, digits, dots (.), dashes (-) or underscores (_).");
    expect(firmRefProblem("Mehta&Co")).toBe("Use only letters, digits, dots (.), dashes (-) or underscores (_).");
    expect(firmRefProblem("abcde1234f")).toBe("This looks like a PAN. Use a short code for your firm instead.");
    expect(firmRefProblem("Sample")).toBe("SAMPLE is kept for the sample case. Use another reference.");
  });

  it("is the firm a page shows when its address names none, before the most recent case's", () => {
    expect(firmToShow("FIRM-001", "SAMPLE", "FIRM-DEMO")).toBe("FIRM-001");
    expect(firmToShow(null, "SAMPLE", "FIRM-DEMO")).toBe("SAMPLE");
    expect(firmToShow(null, undefined, "FIRM-DEMO")).toBe("FIRM-DEMO");
  });
});

describe("the settings and sample calls", () => {
  // Each test starts with a fresh api module, so the answer it keeps from one test never reaches the next.
  beforeEach(() => {
    vi.resetModules();
  });

  function recording(answers: ((url: string, init?: RequestInit) => Response)[]) {
    const seen: { url: string; method: string; body: unknown }[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        seen.push({ url, method: init?.method ?? "GET", body: init?.body ? JSON.parse(String(init.body)) : null });
        const next = answers.shift();
        if (!next) throw new Error(`no answer left for ${url}`);
        return next(url, init);
      }),
    );
    return seen;
  }

  const ok = (body: unknown) => () => new Response(JSON.stringify(body), { status: 200 });

  it("reads the settings once for every screen that asks", async () => {
    const seen = recording([ok({ firm_ref: null, data_dir: "/data" })]);
    const { api } = await import("@/lib/api");
    const [first, second] = await Promise.all([api.settings(), api.settings()]);
    expect(first).toEqual({ firm_ref: null, data_dir: "/data" });
    expect(second).toBe(first);
    expect(seen).toHaveLength(1);
    expect(seen[0].url).toMatch(/\/settings$/);
  });

  it("saves the reference as typed, trimmed, and every screen then reads the saved one", async () => {
    const seen = recording([ok({ firm_ref: null, data_dir: "/data" }), ok({ firm_ref: "FIRM-001", data_dir: "/data" })]);
    const { api } = await import("@/lib/api");
    await api.settings();
    const saved = await api.saveSettings("  FIRM-001 ");
    expect(seen[1]).toEqual({ url: expect.stringMatching(/\/settings$/), method: "PUT", body: { firm_ref: "FIRM-001" } });
    expect(await api.settings()).toBe(saved);
    expect(seen).toHaveLength(2);
  });

  it("asks again after a failed read, so a service started late is found", async () => {
    const seen = recording([() => { throw new TypeError("Failed to fetch"); }, ok({ firm_ref: "FIRM-001", data_dir: "/data" })]);
    const { api } = await import("@/lib/api");
    await expect(api.settings()).rejects.toThrow(/could not be reached/);
    expect((await api.settings()).firm_ref).toBe("FIRM-001");
    expect(seen).toHaveLength(2);
  });

  it("asks for a workflow's sample case by its id", async () => {
    const seen = recording([ok({ case: { id: "c" }, run_id: "r", made: true })]);
    const { api } = await import("@/lib/api");
    const sample = await api.makeSample("itr3_fno");
    expect(seen[0]).toEqual({ url: expect.stringMatching(/\/samples\/itr3_fno$/), method: "POST", body: null });
    expect(sample.run_id).toBe("r");
  });
});
