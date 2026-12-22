// Saves a file the service built (the evidence pack) through the browser's own download, without opening
// it in a page or keeping a copy anywhere else.
type Doc = Pick<Document, "createElement"> & { body: Pick<HTMLElement, "appendChild" | "removeChild"> };
type Urls = { createObjectURL(blob: Blob): string; revokeObjectURL(url: string): void };

export function downloadBlob(
  blob: Blob,
  filename: string,
  doc: Doc = document,
  urls: Urls = URL,
  later: (work: () => void) => void = (work) => window.setTimeout(work, 30_000),
): void {
  const url = urls.createObjectURL(blob);
  const link = doc.createElement("a");
  link.href = url;
  link.download = filename;
  link.rel = "noopener";
  doc.body.appendChild(link);
  link.click();
  doc.body.removeChild(link);
  later(() => urls.revokeObjectURL(url)); // after the browser has taken the file
}
