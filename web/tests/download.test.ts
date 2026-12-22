import { describe, expect, it, vi } from "vitest";
import { downloadBlob } from "@/lib/download";

describe("saving the evidence pack", () => {
  it("downloads the blob under the pack's name and lets the browser's copy go afterwards", () => {
    const link = { href: "", download: "", rel: "", click: vi.fn() };
    const body = { appendChild: vi.fn(), removeChild: vi.fn() };
    const doc = { createElement: vi.fn(() => link), body } as never;
    const urls = { createObjectURL: vi.fn(() => "blob:pack"), revokeObjectURL: vi.fn() };
    const later: (() => void)[] = [];
    downloadBlob(new Blob(["PK"]), "arthtrace-evidence-02abddc227b79b05.zip", doc, urls, (work) => later.push(work));
    expect(link.download).toBe("arthtrace-evidence-02abddc227b79b05.zip");
    expect(link.href).toBe("blob:pack");
    expect(link.click).toHaveBeenCalledOnce();
    expect(body.removeChild).toHaveBeenCalledWith(link);
    expect(urls.revokeObjectURL).not.toHaveBeenCalled();
    later.forEach((work) => work());
    expect(urls.revokeObjectURL).toHaveBeenCalledWith("blob:pack");
  });
});
