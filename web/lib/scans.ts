// A scan's reading as a CA checks it: each line of the scan above the words OCR read there, and the CA's
// corrections to them. The service keeps the reading and checks every correction; these only arrange the
// reading for the screen, apply corrections not saved yet, and place each word under its box on the scan.
import type { Correction, Reading, ReadingWord } from "./api";

// The SHA-256 of a file, as the service names a scan's reading by it.
export async function sha256Hex(blob: Blob): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", await blob.arrayBuffer());
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

// What the service's words for a refused upload say about a scan: read by OCR, so its reading can be
// checked; or not readable on this computer, so a reading made elsewhere can be given for it.
export function scanRefusal(message: string): "check" | "unread" | null {
  if (/It is a scan, read by OCR/.test(message)) return "check";
  if (/is a scan, a PDF of pictures with no text, and ArthTrace cannot read it/.test(message)) return "unread";
  return null;
}

// The page and line a refusal names, such as "page 1, line 18, column Balance: ...".
export function refusalPlace(message: string): { page: number; line: number } | null {
  const found = /page (\d+), line (\d+)/.exec(message);
  return found ? { page: Number(found[1]), line: Number(found[2]) } : null;
}

// A correction as the screen holds it: what OCR read there, and whether it is the one the case keeps.
export type Draft = Correction & { read: string; saved: boolean };

export function drafts(reading: Reading): Draft[] {
  return reading.corrections.map(({ page, words, text, by, read }) => ({ page, words: [...words], text, by, read, saved: true }));
}

// A new correction replaces any it overlaps on its page; the list stays in page and word order.
export function applyCorrection(list: Draft[], next: Draft): Draft[] {
  const kept = list.filter((item) => item.page !== next.page || !item.words.some((place) => next.words.includes(place)));
  return [...kept, next].sort((a, b) => a.page - b.page || a.words[0] - b.words[0]);
}

export function removeCorrection(list: Draft[], page: number, first: number): Draft[] {
  return list.filter((item) => item.page !== page || item.words[0] !== first);
}

// Back to what the case keeps for these words: a correction not saved yet goes, and a saved one it replaced,
// or one the CA took back, returns.
export function undoCorrection(list: Draft[], reading: Reading, page: number, places: number[]): Draft[] {
  const overlaps = (item: Draft, words: number[]) => item.page === page && item.words.some((place) => words.includes(place));
  const kept = list.filter((item) => !overlaps(item, places));
  const back = drafts(reading).filter((item) => overlaps(item, places) && !kept.some((other) => overlaps(other, item.words)));
  return [...kept, ...back].sort((a, b) => a.page - b.page || a.words[0] - b.words[0]);
}

// What would be saved: the corrections as the service takes them, a new one with the CA's reference.
export function toSave(list: Draft[], reference: string): Correction[] {
  return list.map(({ page, words, text, by, saved }) => ({ page, words, text, by: saved ? by : reference }));
}

export function changed(list: Draft[], reading: Reading): boolean {
  const kept = reading.corrections.map(({ page, words, text, by }) => ({ page, words, text, by }));
  return JSON.stringify(toSave(list, "")) !== JSON.stringify(kept) || list.some((item) => !item.saved);
}

// One word on screen. A correction shows as one word standing for all of its words; one not saved yet, a
// drop not saved yet, and a saved one the CA took back (its words as OCR read them return on saving) each
// show so.
export type WordState = "read" | "unsure" | "corrected" | "pending" | "dropping" | "restoring";
export type Shown = {
  places: number[];
  text: string; // what the word shows
  read: string; // what OCR read there
  box: [number, number, number, number];
  confidence: number;
  state: WordState;
};

export function shownLine(words: ReadingWord[], page: number, reading: Reading, list: Draft[]): Shown[] {
  const saved = new Map(reading.corrections.filter((item) => item.page === page).map((item) => [item.words[0], item]));
  const shown: Shown[] = [];
  let open: { draft: Draft; at: number } | null = null; // a correction not saved yet, gathering its words
  for (const word of words) {
    const places = word.corrected ? (saved.get(word.place)?.words ?? [word.place]) : [word.place];
    const read = word.corrected ? (word.read ?? word.text) : word.text;
    const draft = list.find((item) => item.page === page && item.words.includes(word.place));
    if (open && draft === open.draft) {
      const joined = shown[open.at];
      joined.box = [Math.min(joined.box[0], word.box[0]), Math.min(joined.box[1], word.box[1]), Math.max(joined.box[2], word.box[2]), Math.max(joined.box[3], word.box[3])];
      if (draft.text === "") joined.text = `${joined.text} ${read}`;
      continue;
    }
    open = null;
    const same = draft && word.corrected && draft.saved && draft.words.join() === places.join();
    if (draft && !same) {
      open = { draft, at: shown.length };
      shown.push({ places: draft.words, text: draft.text || read, read: draft.read, box: word.box, confidence: 100, state: draft.text ? "pending" : "dropping" });
    } else if (word.corrected && !draft) {
      shown.push({ places, text: read, read, box: word.box, confidence: 0, state: "restoring" });
    } else {
      const state = word.corrected ? "corrected" : word.confidence < reading.low ? "unsure" : "read";
      shown.push({ places, text: word.text, read, box: word.box, confidence: word.confidence, state });
    }
  }
  return shown;
}

// Whether a line is one for the CA to look at: a word OCR was unsure of, or a correction, saved or not.
export function toCheck(line: Shown[]): boolean {
  return line.some((word) => word.state !== "read");
}

// Each word placed under its box on the scan, as wide as its text in the monospaced face. Words a space apart
// run together as a phrase, as the line reads; a gap wider than the line's words are tall starts the next
// column. A phrase that would run into the one before it goes down to the next free row, so every column's
// words stay under their own boxes.
export const CHAR = 0.6; // IBM Plex Mono's advance, in ems
export function placeWords(line: Shown[], pageWidth: number, width: number, size = 12, pad = 8, gap = 6) {
  const scale = width / pageWidth;
  const heights = line.map((word) => word.box[3] - word.box[1]).sort((a, b) => a - b);
  const tall = heights[Math.floor(heights.length / 2)] ?? 0;
  const phrases: number[][] = [];
  line.forEach((word, index) => {
    const before = line[index - 1];
    if (before && word.box[0] - before.box[2] <= tall) phrases[phrases.length - 1].push(index);
    else phrases.push([index]);
  });
  const wides = line.map((word) => [...word.text].length * CHAR * size + pad);
  const placed: { left: number; row: number; wide: number }[] = [];
  const ends: number[] = [];
  for (const phrase of phrases) {
    const wide = phrase.reduce((sum, index) => sum + wides[index], 0);
    const left = Math.max(0, Math.min(line[phrase[0]].box[0] * scale, width - wide));
    let row = ends.findIndex((end) => end + gap <= left);
    if (row === -1) {
      row = ends.length;
      ends.push(0);
    }
    ends[row] = left + wide;
    let at = left;
    for (const index of phrase) {
      placed[index] = { left: at, row, wide: wides[index] };
      at += wides[index];
    }
  }
  return { placed, rows: Math.max(1, ends.length) };
}

// The part of the page a line's strip of the scan shows: the line's words, with room above and below.
export function stripOf(line: Shown[], pageHeight: number): { top: number; height: number } {
  const top = Math.min(...line.map((word) => word.box[1]));
  const bottom = Math.max(...line.map((word) => word.box[3]));
  const room = Math.max(8, Math.round((bottom - top) * 0.45));
  const from = Math.max(0, top - room);
  return { top: from, height: Math.min(pageHeight, bottom + room) - from };
}

// The word after the selection on its line, when a correction can take it in: its words come next on the page.
export function nextWord(line: Shown[], places: number[]): Shown | null {
  const last = Math.max(...places);
  const at = line.findIndex((word) => word.places.includes(last));
  const next = at === -1 ? undefined : line[at + 1];
  return next && next.places[0] === last + 1 ? next : null;
}
