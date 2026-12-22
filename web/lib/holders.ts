// The holder check in words: whether the files that name their holder (a PAN, a name, an account) name one
// person. The engine keeps where each file prints it, never the value, so these words name places only.
import type { HolderCheck, HolderMarkPlace } from "./api";
import { plural, shortHash } from "./format";

export type HolderLine = { tone: "good" | "bad" | "warn" | "info" | "neutral"; title: string; detail: string };

const KINDS: Record<string, string> = { tax_id: "PAN", name: "name", account: "account" };

function joined(words: string[]): string {
  return words.length <= 1 ? (words[0] ?? "") : `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}`;
}

export function holderLine(check: HolderCheck | null | undefined): HolderLine | null {
  if (!check) return null;
  const named = check.documents.filter((item) => item.marks.length > 0).length;
  const unnamed = check.documents.length - named;
  const rest = unnamed && named ? ` ${plural(unnamed, "file")} ${unnamed === 1 ? "names" : "name"} no holder and ${unnamed === 1 ? "was" : "were"} not checked.` : "";
  switch (check.verdict) {
    case "none":
      return {
        tone: "neutral",
        title: "No file names its holder",
        detail: "None of these files prints a PAN, a name or an account, so ArthTrace could not check that they are one person's.",
      };
    case "single":
      return { tone: "info", title: "One file names its holder", detail: `No other file in this case names one to compare it with.${rest}` };
    case "same":
      if (check.raised.includes("E18")) {
        return {
          tone: "warn",
          title: "One holder, named in different ways",
          detail: `${plural(named, "file")} share a ${joined(check.linked_by.map((kind) => KINDS[kind] ?? kind))}, but their names differ: see the exception.${rest}`,
        };
      }
      return {
        tone: "good",
        title: "Every file that names its holder names the same one",
        detail: `${plural(named, "file")}, linked by ${joined(check.linked_by.map((kind) => KINDS[kind] ?? kind))}.${rest}`,
      };
    case "different":
      return {
        tone: "bad",
        title: "These files name different holders",
        detail: "The exception points at the lines that differ. Remove the other person's files from the case, or record a decision if they belong in it." + rest,
      };
    default:
      return {
        tone: "warn",
        title: "ArthTrace could not confirm one holder",
        detail: `${plural(named, "file")} name their holder, but share no detail that can be compared, or name it in ways a CA confirms (see the exceptions).${rest}`,
      };
  }
}

export function placeText(mark: HolderMarkPlace): string {
  const where = mark.page === null ? `row ${mark.row}` : `page ${mark.page}, line ${mark.row}`;
  return `${mark.label} (${where})`;
}

// Each file, and where it prints its holder: the CA opens the file there to read the value.
export function holderPlaces(check: HolderCheck, fileNames: Record<string, string>): { file: string; where: string }[] {
  return check.documents.map((item) => ({
    file: fileNames[item.document_sha256] ?? shortHash(item.document_sha256),
    where: item.marks.length ? item.marks.map(placeText).join("; ") : "names no holder",
  }));
}
