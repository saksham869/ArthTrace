// How the screen treats the service's answer to one uploaded file. The service decides; this only reads
// its answer: a locked PDF is refused with words about its password, and only then is a password asked for.
export type UploadOutcome = "added" | "locked" | "refused";

export function refusalKind(status: number, message: string, filename: string): Exclude<UploadOutcome, "added"> {
  return status === 422 && /password/i.test(message) && /\.pdf$/i.test(filename) ? "locked" : "refused";
}
