import { describe, expect, it } from "vitest";
import { afterChange, afterDecision, bannerText, casePath, isRunId, readRunBanner, runAfterChange, runPath } from "@/lib/navigation";

const params = (query: string) => new URLSearchParams(query);

describe("after a decision or new inputs", () => {
  it("moves to the new run and names the one it came from", () => {
    expect(runAfterChange("2d1795f115f6126a", "02abddc227b79b05", "decision")).toBe("/runs/?id=02abddc227b79b05&from=2d1795f115f6126a&after=decision");
    expect(afterChange("d6e92120ca2c71f8", "e116fc8f94985b29", "inputs")).toBe("/runs/?id=e116fc8f94985b29&from=d6e92120ca2c71f8&after=inputs");
  });

  it("stays put when the service gives back the same run", () => {
    expect(afterChange("2d1795f115f6126a", "2d1795f115f6126a", "decision")).toBeNull();
  });

  it("puts nothing but run ids in the address", () => {
    expect(() => runAfterChange("2d1795f115f6126a", "SYN-FNO?pan=X", "decision")).toThrow();
    expect(isRunId("02abddc227b79b05")).toBe(true);
    expect(isRunId("02ABDDC227B79B05")).toBe(false);
  });
});

describe("the new run's banner", () => {
  it("says what happened and links the earlier run, which stays as it was", () => {
    const banner = readRunBanner("02abddc227b79b05", params("from=2d1795f115f6126a&after=decision"));
    expect(banner).toEqual({ previous: "2d1795f115f6126a", why: "decision" });
    expect(bannerText(banner!)).toBe("Run updated after your decision");
    expect(runPath(banner!.previous)).toBe("/runs/?id=2d1795f115f6126a"); // the old run keeps its own address
  });

  it("says when the firm's rule sign-offs made the new run", () => {
    const banner = readRunBanner("02abddc227b79b05", params("from=2d1795f115f6126a&after=rules"));
    expect(banner && bannerText(banner)).toBe("Run updated after the firm's rule sign-offs");
  });

  it("ignores an address it did not write", () => {
    expect(readRunBanner("02abddc227b79b05", params(""))).toBeNull();
    expect(readRunBanner("02abddc227b79b05", params("from=<script>&after=decision"))).toBeNull();
    expect(readRunBanner("02abddc227b79b05", params("from=2d1795f115f6126a&after=anything"))).toBeNull();
    expect(readRunBanner("02abddc227b79b05", params("from=02abddc227b79b05&after=decision"))).toBeNull();
  });
});

describe("the run a decision gives back", () => {
  const current = { id: "3b978df264225614", case_id: "a640f7799f82fc77" };

  it("moves to the new run of the same case", () => {
    expect(afterDecision(current, { id: "1111111111111111", case_id: "a640f7799f82fc77" })).toEqual({
      kind: "move",
      href: "/runs/?id=1111111111111111&from=3b978df264225614&after=decision",
    });
  });

  it("stays when the same run comes back", () => {
    expect(afterDecision(current, { ...current })).toEqual({ kind: "same" });
  });

  it("never moves to another case's run: it reports where the decision went", () => {
    expect(afterDecision(current, { id: "02abddc227b79b05", case_id: "edc773e8b1d76b7d" })).toEqual({
      kind: "elsewhere",
      caseId: "edc773e8b1d76b7d",
      runId: "02abddc227b79b05",
    });
  });
});

describe("the addresses of a run and a case", () => {
  it("carry the id in the query, so the screens can be plain files", () => {
    expect(runPath("2d1795f115f6126a")).toBe("/runs/?id=2d1795f115f6126a");
    expect(casePath("a1b2c3d4e5f60718")).toBe("/cases/?id=a1b2c3d4e5f60718");
    expect(casePath("odd id&x")).toBe("/cases/?id=odd%20id%26x");
  });
});
