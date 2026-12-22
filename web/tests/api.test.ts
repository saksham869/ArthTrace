import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, call, detailOf, filenameFrom, problemText, UNREACHABLE, uploadDocument } from "@/lib/api";

afterEach(() => {
  vi.unstubAllGlobals();
});

// The error a call ends with, typed: every test here expects one.
async function refusal(promise: Promise<unknown>): Promise<ApiError> {
  try {
    await promise;
  } catch (problem) {
    return problem as ApiError;
  }
  throw new Error("expected the call to be refused");
}

function answer(status: number, body: unknown, headers: Record<string, string> = {}) {
  return new Response(typeof body === "string" ? body : JSON.stringify(body), { status, statusText: status === 422 ? "Unprocessable Entity" : "OK", headers });
}

describe("the service's words for a refusal", () => {
  it("reads FastAPI's string detail", () => {
    expect(detailOf({ detail: "case abc: no documents uploaded yet" }, "fallback")).toBe("case abc: no documents uploaded yet");
  });

  it("joins FastAPI's list of field problems instead of showing JSON", () => {
    const body = { detail: [{ loc: ["body", "firm_ref"], msg: "Field required" }, { loc: ["body", "tax_year"], msg: "Field required" }] };
    expect(detailOf(body, "fallback")).toBe("firm_ref: Field required; tax_year: Field required");
  });

  it("falls back when there is no detail", () => {
    expect(detailOf(null, "fallback")).toBe("fallback");
    expect(detailOf({ detail: "" }, "fallback")).toBe("fallback");
    expect(detailOf({ other: 1 }, "fallback")).toBe("fallback");
  });
});

describe("call", () => {
  it("parses a good answer", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => answer(200, { service: "ArthTrace", engine: "0.2.0", see: "/docs" })));
    await expect(api.service()).resolves.toEqual({ service: "ArthTrace", engine: "0.2.0", see: "/docs" });
  });

  it("turns a refusal into an ApiError with the service's own words", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => answer(422, { detail: "the CA input indian_tax_rate is '31.2%'" })));
    const failure = await refusal(call("/x"));
    expect(failure).toBeInstanceOf(ApiError);
    expect(failure.status).toBe(422);
    expect(failure.message).toBe("the CA input indian_tax_rate is '31.2%'");
    expect(failure.unreachable).toBe(false);
  });

  it("says so plainly when the service cannot be reached", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))));
    const failure = await refusal(call("/x"));
    expect(failure).toBeInstanceOf(ApiError);
    expect(failure.status).toBe(0);
    expect(failure.unreachable).toBe(true);
    expect(failure.message).toBe(UNREACHABLE);
  });

  it("uses the status line when the error body is not JSON", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => answer(422, "<html>oops</html>")));
    const failure = await refusal(call("/x"));
    expect(failure.message).toBe("422 Unprocessable Entity");
  });

  it("gives a readable message for anything else", () => {
    expect(problemText(new ApiError(409, "duplicate"))).toBe("duplicate");
    expect(problemText("nope", "fallback")).toBe("fallback");
  });
});

describe("a decision", () => {
  it("is sent for the run it was made on, so it lands in that run's case", async () => {
    const seen: { url: string; body: unknown }[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        seen.push({ url, body: JSON.parse(String(init?.body)) });
        return answer(200, { decision: { exception_id: "ee02", decision: "accepted", note: "", reviewer_ref: "CA-01" }, run: { id: "745d7a82bdd9dd06" } });
      }),
    );
    await api.decide("7250431f8258f280", "ee02cac07023", { decision: "accepted", note: "", reviewer_ref: "CA-01" });
    expect(seen[0].url).toMatch(/\/runs\/7250431f8258f280\/exceptions\/ee02cac07023\/decisions$/);
    expect(seen[0].body).toEqual({ decision: "accepted", note: "", reviewer_ref: "CA-01" });
  });

  it("shows the service's refusal as it is", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => answer(404, { detail: "run 7250431f8258f280 has no exception 0000" })));
    await expect(api.decide("7250431f8258f280", "0000", { decision: "noted", note: "", reviewer_ref: "CA-01" })).rejects.toThrow("has no exception");
  });
});

describe("rule sign-offs", () => {
  function recording(body: unknown) {
    const seen: { url: string; method: string; body: unknown }[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        seen.push({ url, method: init?.method ?? "GET", body: init?.body ? JSON.parse(String(init.body)) : null });
        return answer(200, body);
      }),
    );
    return seen;
  }

  it("asks for the firm's rules with the firm's reference encoded in the address", async () => {
    const seen = recording({ firm_ref: "Mehta & Co", rules: [], confirmations: [] });
    await api.firmRules(" Mehta & Co ");
    expect(seen[0].url).toMatch(/\/firms\/Mehta%20%26%20Co\/rules$/);
  });

  it("sends a sign-off with the hash the CA reviewed and the review ticked, and no date", async () => {
    const seen = recording({ firm_ref: "FIRM-DEMO", confirmation: {} });
    const body = { rule_id: "PNL-FIFO", version: "0.1.0", params_sha256: "a".repeat(64), confirmed_by: "CA-01", note: "", reviewed: true as const };
    await api.confirmRule("FIRM-DEMO", body);
    expect(seen[0]).toEqual({ url: expect.stringMatching(/\/firms\/FIRM-DEMO\/rule_confirmations$/), method: "POST", body });
  });

  it("withdraws the sign-off on one exact rule version", async () => {
    const seen = recording({ firm_ref: "FIRM-DEMO", rules: [], confirmations: [] });
    await api.withdrawRule("FIRM-DEMO", { id: "FX-SBI-TT", version: "0.1.0", params_sha256: "b".repeat(64) });
    expect(seen[0].method).toBe("DELETE");
    expect(seen[0].url).toMatch(new RegExp(`/firms/FIRM-DEMO/rule_confirmations/FX-SBI-TT/0\\.1\\.0/${"b".repeat(64)}$`));
  });

  it("shows a refused sign-off in the service's words", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => answer(409, { detail: "PNL-FIFO 0.1.0 is already confirmed by CA-01 on 2026-12-22" })));
    const body = { rule_id: "PNL-FIFO", version: "0.1.0", params_sha256: "a".repeat(64), confirmed_by: "CA-02", note: "", reviewed: true as const };
    const failure = await refusal(api.confirmRule("FIRM-DEMO", body));
    expect(failure.status).toBe(409);
    expect(failure.message).toMatch(/already confirmed by CA-01/);
  });
});

describe("the evidence pack download", () => {
  it("names the file as the service does when the header cannot be read", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(new Blob(["PK"]), { status: 200 })));
    const pack = await api.exportPack("02abddc227b79b05");
    expect(pack.filename).toBe("arthtrace-evidence-02abddc227b79b05.zip");
    expect(await pack.blob.text()).toBe("PK");
  });

  it("uses the header's filename when the browser can read it", async () => {
    const headers = { "content-disposition": 'attachment; filename="arthtrace-evidence-1234567890abcdef.zip"' };
    vi.stubGlobal("fetch", vi.fn(async () => new Response(new Blob(["PK"]), { status: 200, headers })));
    expect((await api.exportPack("1234567890abcdef")).filename).toBe("arthtrace-evidence-1234567890abcdef.zip");
  });

  it("reports a refused export in the service's words", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => answer(404, { detail: "no run 0000000000000000" })));
    await expect(api.exportPack("0000000000000000")).rejects.toThrow("no run 0000000000000000");
  });

  it("reads filenames safely", () => {
    expect(filenameFrom(null, "fallback.zip")).toBe("fallback.zip");
    expect(filenameFrom("attachment; filename*=UTF-8''pack%20one.zip", "f")).toBe("pack one.zip");
    expect(filenameFrom('attachment; filename="../etc/passwd"', "fallback.zip")).toBe("fallback.zip");
    expect(filenameFrom("attachment", "fallback.zip")).toBe("fallback.zip");
  });
});

// A stand-in for the browser's XMLHttpRequest: answers with the status and body it is given.
class FakeRequest {
  static next: { status: number; body: unknown } = { status: 200, body: {} };
  static sent: FormData | null = null;
  status = 0;
  statusText = "";
  response: unknown = null;
  responseType = "";
  upload: { onprogress: ((event: { lengthComputable: boolean; loaded: number; total: number }) => void) | null } = { onprogress: null };
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onabort: (() => void) | null = null;
  open() {}
  abort() {
    this.onabort?.();
  }
  send(form: FormData) {
    FakeRequest.sent = form;
    this.upload.onprogress?.({ lengthComputable: true, loaded: 5, total: 10 });
    this.status = FakeRequest.next.status;
    this.response = FakeRequest.next.body;
    this.onload?.();
  }
}

describe("uploading one file", () => {
  it("reports progress and the files the service added", async () => {
    vi.stubGlobal("XMLHttpRequest", FakeRequest);
    FakeRequest.next = { status: 200, body: { case_id: "e8e3f4f595a0732a", added: [{ name: "statement.pdf", sha256: "8f59", size: 4275 }] } };
    const progress: number[] = [];
    const result = await uploadDocument("e8e3f4f595a0732a", new File(["%PDF"], "statement.pdf"), { onProgress: (value) => progress.push(value) });
    expect(result.added[0].name).toBe("statement.pdf");
    expect(progress).toEqual([0.5]);
    expect(FakeRequest.sent?.get("password")).toBeNull(); // no password unless one is given
  });

  it("refuses with the service's exact reason", async () => {
    vi.stubGlobal("XMLHttpRequest", FakeRequest);
    const reason = "scanned.pdf is not a file ArthTrace reads for this case yet; nothing was added";
    FakeRequest.next = { status: 422, body: { detail: reason } };
    const failure = await refusal(uploadDocument("e8e3f4f595a0732a", new File(["x"], "scanned.pdf")));
    expect(failure).toBeInstanceOf(ApiError);
    expect(failure.status).toBe(422);
    expect(failure.message).toBe(reason);
  });

  it("sends a password once, only when one is given", async () => {
    vi.stubGlobal("XMLHttpRequest", FakeRequest);
    FakeRequest.next = { status: 200, body: { case_id: "c", added: [] } };
    await uploadDocument("c", new File(["%PDF"], "statement-locked.pdf"), { password: "1234" });
    expect(FakeRequest.sent?.get("password")).toBe("1234");
  });
});
