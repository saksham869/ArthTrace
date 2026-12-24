import { afterEach, describe, expect, it, vi } from "vitest";
import { api, type RestorePlan } from "@/lib/api";
import { backupWords, clashName, restoreLabel, restoreWords } from "@/lib/backups";

afterEach(() => {
  vi.unstubAllGlobals();
});

function plan(over: Partial<RestorePlan> = {}): RestorePlan {
  return {
    format: "arthtrace.backup/v1",
    made_at: "2026-12-24T10:10:00+00:00",
    engine: "0.2.0",
    holds: { cases: 8, runs: 12, firms: 2 },
    files: 60,
    add: { files: 40, cases: 5, runs: 7, firms: 1, settings: false },
    same: 20,
    kept: { files: 0, settings: false, sample_cases: 0, runs: 0 },
    clashes: [],
    can_restore: true,
    ...over,
  };
}

describe("a backup's check in words", () => {
  it("says when it was made and what it holds", () => {
    expect(backupWords(plan())).toMatch(/^Made on 24 Dec 2026, \d\d:\d\d by ArthTrace 0\.2\.0\. It holds 8 cases, 12 runs and the sign-offs or maps of 2 firms\.$/);
    expect(backupWords(plan({ made_at: null, holds: { cases: 1, runs: 1, firms: 0 } }))).toBe("It holds 1 case and 1 run.");
  });

  it("says what restoring adds, what is here already and what stays", () => {
    expect(restoreWords(plan())).toEqual(["Restoring adds 5 cases, 7 runs and the sign-offs or maps of 1 firm.", "20 files are here already, the same, and stay as they are."]);
    const kept = plan({ add: { files: 3, cases: 1, runs: 0, firms: 0, settings: false }, same: 1, kept: { files: 4, settings: true, sample_cases: 1, runs: 2 } });
    expect(restoreWords(kept)).toEqual([
      "Restoring adds 1 case.",
      "1 file is here already, the same, and stays as it is.",
      "This computer's own copy of the sample case and 2 runs stays as it is.",
      "This copy's firm reference stays as it is.",
    ]);
    expect(restoreWords(plan({ add: { files: 1, cases: 0, runs: 0, firms: 0, settings: true }, same: 0 }))).toEqual(["Restoring adds the firm reference."]);
  });

  it("says when nothing would change, and what a restore did", () => {
    const nothing = plan({ add: { files: 0, cases: 0, runs: 0, firms: 0, settings: false }, same: 60 });
    expect(restoreWords(nothing)).toEqual(["Everything in this backup is here already, so restoring changes nothing."]);
    expect(restoreLabel(nothing)).toBe("Nothing to restore");
    expect(restoreWords(plan({ restored: true }))[0]).toBe("Restored 5 cases, 7 runs and the sign-offs or maps of 1 firm.");
    expect(restoreLabel(plan())).toBe("Restore 5 cases");
    expect(restoreLabel(plan({ add: { files: 2, cases: 0, runs: 1, firms: 0, settings: false } }))).toBe("Restore the backup");
  });

  it("names each clash as a CA knows it, and restores nothing", () => {
    const clashes = [
      { kind: "case" as const, id: "ea61291b7c449c9d", case_ref: "SYN-001", firm_ref: "FIRM-001", tax_year: "2025-26", files: ["cases/ea61291b7c449c9d/case.json"] },
      { kind: "firm" as const, id: "0123456789abcdef", firm_ref: "FIRM-001", files: ["firms/0123456789abcdef/maps.json"] },
    ];
    expect(clashName(clashes[0])).toBe("case SYN-001 of FIRM-001, FY 2025-26");
    expect(restoreWords(plan({ clashes, can_restore: false }))).toEqual([
      "Nothing can be restored: 2 things are on this computer with different contents from the backup's copies: case SYN-001 of FIRM-001, FY 2025-26; the sign-offs or maps of FIRM-001.",
    ]);
    expect(restoreWords(plan({ clashes: clashes.slice(0, 1), can_restore: false }))).toEqual([
      "Nothing can be restored: case SYN-001 of FIRM-001, FY 2025-26 is on this computer with different contents from the backup's copy.",
    ]);
  });
});

describe("the backup calls", () => {
  it("download from the service, and send the chosen backup as a form", async () => {
    const seen: { url: string; method: string; file: unknown }[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        seen.push({ url, method: init?.method ?? "GET", file: (init?.body as FormData).get("file") });
        return new Response(JSON.stringify(plan()), { status: 200 });
      }),
    );
    expect(api.backupUrl()).toMatch(/\/backup$/);
    const file = new File([new Uint8Array([80, 75, 3, 4])], "arthtrace-backup-2026-12-24-1540.zip", { type: "application/zip" });
    await api.checkRestore(file);
    await api.restore(file);
    expect(seen.map((call) => [call.url.replace(/^.*(\/restore.*)$/, "$1"), call.method])).toEqual([["/restore/check", "POST"], ["/restore", "POST"]]);
    expect((seen[0].file as File).name).toBe("arthtrace-backup-2026-12-24-1540.zip");
  });
});
