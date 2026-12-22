import { describe, expect, it } from "vitest";
import { refusalKind } from "@/lib/uploads";

describe("a refused upload", () => {
  it("asks for a password only for a PDF the service says is locked", () => {
    const locked = "statement-locked.pdf is password-protected: upload it again with its password; nothing was added";
    expect(refusalKind(422, locked, "statement-locked.pdf")).toBe("locked");
    expect(refusalKind(422, "statement-locked.pdf: the password does not open this PDF; nothing was added", "statement-locked.pdf")).toBe("locked");
  });

  it("treats everything else as a refusal with its reason", () => {
    expect(refusalKind(422, "scanned.pdf is not a file ArthTrace reads; nothing was added", "scanned.pdf")).toBe("refused");
    expect(refusalKind(409, "statement.pdf is already in this case", "statement.pdf")).toBe("refused");
    expect(refusalKind(422, "password-protected", "dividends.csv")).toBe("refused");
    // A workbook locked with a password cannot be unlocked here: the service says to save a copy without one.
    const workbook = "bank.xlsx is not a file ArthTrace reads for this case yet (...): a workbook locked with a password";
    expect(refusalKind(422, workbook, "bank.xlsx")).toBe("refused");
    expect(refusalKind(0, "The ArthTrace service could not be reached", "statement.pdf")).toBe("refused");
  });
});
