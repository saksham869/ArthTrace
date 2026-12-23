import { describe, expect, it } from "vitest";
import type { Reading, ReadingWord } from "@/lib/api";
import {
  applyCorrection,
  changed,
  drafts,
  nextWord,
  placeWords,
  refusalPlace,
  removeCorrection,
  scanRefusal,
  sha256Hex,
  shownLine,
  stripOf,
  toCheck,
  toSave,
  undoCorrection,
  type Draft,
} from "@/lib/scans";

// A made-up line of Example Bank's scan: a date, an amount OCR split in two, and a balance it read whole.
const WORDS: ReadingWord[] = [
  { place: 10, text: "05/04/2025", box: [100, 500, 300, 530], confidence: 96 },
  { place: 11, text: "2,31", box: [1500, 500, 1580, 530], confidence: 64 },
  { place: 12, text: ",649.60", box: [1590, 500, 1720, 530], confidence: 64 },
  { place: 13, text: "1,000.00", box: [2000, 500, 2150, 530], confidence: 91 },
];

function reading(corrections: Reading["corrections"] = [], words = WORDS): Reading {
  return {
    format: "arthtrace.scan_reading/v1",
    document: "a".repeat(64),
    sha256: "a".repeat(64),
    dpi: 300,
    engine: { ocr: "tesseract 5.3.4" },
    words: 4,
    low: 80,
    corrections,
    pages: [{ page: 1, width: 2480, height: 3508, lines: [{ line: 1, words }] }],
    names: [],
    pictures: true,
  };
}

const fresh = (words: number[], text: string): Draft => ({ page: 1, words, text, by: "", read: "x", saved: false });

describe("a refused scan", () => {
  it("says whether its reading can be checked, or must be made elsewhere", () => {
    const checked = "s.pdf is not a file ArthTrace reads for this case yet: no map fits. It is a scan, read by OCR: check its reading";
    expect(scanRefusal(checked)).toBe("check");
    const unread = "s.pdf is a scan, a PDF of pictures with no text, and ArthTrace cannot read it on this computer: Tesseract is not installed";
    expect(scanRefusal(unread)).toBe("unread");
    expect(scanRefusal("s.pdf is password-protected")).toBeNull();
  });

  it("finds the page and line the refusal names", () => {
    expect(refusalPlace("page 1, line 18, column Balance: '2,31 ,649.60' is not a number")).toEqual({ page: 1, line: 18 });
    expect(refusalPlace("no map fits")).toBeNull();
  });
});

describe("a line of the reading", () => {
  it("marks the words OCR was unsure of", () => {
    const line = shownLine(WORDS, 1, reading(), []);
    expect(line.map((word) => word.state)).toEqual(["read", "unsure", "unsure", "read"]);
    expect(toCheck(line)).toBe(true);
    expect(toCheck(shownLine([WORDS[0], WORDS[3]], 1, reading(), []))).toBe(false);
  });

  it("shows a correction not saved yet as one word over the words it joins", () => {
    const line = shownLine(WORDS, 1, reading(), [fresh([11, 12], "2,31,649.60")]);
    expect(line.map((word) => [word.text, word.state])).toEqual([
      ["05/04/2025", "read"],
      ["2,31,649.60", "pending"],
      ["1,000.00", "read"],
    ]);
    expect(line[1].box).toEqual([1500, 500, 1720, 530]);
    expect(line[1].places).toEqual([11, 12]);
  });

  it("shows a drop not saved yet with the words it drops", () => {
    const line = shownLine(WORDS, 1, reading(), [fresh([11, 12], "")]);
    expect(line[1]).toMatchObject({ text: "2,31 ,649.60", state: "dropping" });
  });

  it("shows a saved correction as corrected, and its words as read again once the CA takes it back", () => {
    const joined: ReadingWord = { place: 11, text: "2,31,649.60", box: [1500, 500, 1720, 530], confidence: 100, corrected: true, read: "2,31 ,649.60" };
    const kept = reading([{ page: 1, words: [11, 12], text: "2,31,649.60", by: "CA-01", read: "2,31 ,649.60" }], [WORDS[0], joined, WORDS[3]]);
    const line = shownLine(kept.pages[0].lines[0].words, 1, kept, drafts(kept));
    expect(line[1]).toMatchObject({ text: "2,31,649.60", state: "corrected", places: [11, 12] });
    expect(changed(drafts(kept), kept)).toBe(false);
    const back = removeCorrection(drafts(kept), 1, 11);
    expect(shownLine(kept.pages[0].lines[0].words, 1, kept, back)[1]).toMatchObject({ text: "2,31 ,649.60", state: "restoring" });
    expect(changed(back, kept)).toBe(true);
  });
});

describe("corrections", () => {
  it("replace the ones they overlap, and new ones take the CA's reference", () => {
    const saved: Draft = { page: 1, words: [11], text: "2,31", by: "CA-01", read: "2,31", saved: true };
    const list = applyCorrection([saved, fresh([13], "1,000.00")], fresh([11, 12], "2,31,649.60"));
    expect(list.map((item) => item.words)).toEqual([[11, 12], [13]]);
    expect(toSave(list, "CA-02")).toEqual([
      { page: 1, words: [11, 12], text: "2,31,649.60", by: "CA-02" },
      { page: 1, words: [13], text: "1,000.00", by: "CA-02" },
    ]);
    expect(toSave([saved], "CA-02")[0].by).toBe("CA-01");
  });

  it("undo back to what the case keeps", () => {
    const kept = reading([{ page: 1, words: [11, 12], text: "2,31,649.60", by: "CA-01", read: "2,31 ,649.60" }]);
    const edited = applyCorrection(drafts(kept), fresh([11, 12], "2,31,649.6"));
    expect(undoCorrection(edited, kept, 1, [11, 12])).toEqual(drafts(kept));
    expect(undoCorrection([], kept, 1, [11, 12])).toEqual(drafts(kept)); // a correction taken back returns
    expect(undoCorrection([fresh([13], "1,000.00")], kept, 1, [13])).toEqual([]);
  });

  it("take in the next word only when it comes next on the page", () => {
    const line = shownLine(WORDS, 1, reading(), []);
    expect(nextWord(line, [11])?.places).toEqual([12]);
    expect(nextWord(line, [12])?.places).toEqual([13]);
    const gap = shownLine([WORDS[0], { ...WORDS[1], place: 40 }], 1, reading(), []);
    expect(nextWord(gap, [10])).toBeNull();
    expect(nextWord(line, [13])).toBeNull();
  });
});

describe("placing the words under the scan", () => {
  it("runs words a space apart together, and keeps each column under its box", () => {
    const line = shownLine(WORDS, 1, reading(), []);
    const { placed, rows } = placeWords(line, 2480, 992);
    expect(placed[0]).toEqual({ left: 40, row: 0, wide: 10 * 7.2 + 8 });
    expect(placed[1]).toMatchObject({ left: 600, row: 0 }); // "2,31" under its box
    expect(placed[2].left).toBeCloseTo(600 + 4 * 7.2 + 8); // ",649.60" a space after it, as OCR split the amount
    expect(placed[3]).toMatchObject({ left: 800, row: 0 });
    expect(rows).toBe(1);
  });

  it("moves a column that would run into the phrase before it to the next row", () => {
    const words: ReadingWord[] = [
      { place: 1, text: "Salary,Example", box: [1000, 500, 1050, 530], confidence: 90 },
      { place: 2, text: "B", box: [1100, 500, 1110, 530], confidence: 90 },
    ];
    const { placed, rows } = placeWords(shownLine(words, 1, reading(), []), 2480, 992);
    expect(placed.map((spot) => spot.row)).toEqual([0, 1]);
    expect(placed[1].left).toBe(440);
    expect(rows).toBe(2);
  });

  it("keeps a word at the right edge inside the line", () => {
    const edge = shownLine([{ place: 1, text: "4,51,808.85", box: [2450, 500, 2479, 530], confidence: 90 }], 1, reading(), []);
    const { placed } = placeWords(edge, 2480, 600);
    expect(placed[0].left + placed[0].wide).toBeCloseTo(600);
  });

  it("shows a strip of the page around the line", () => {
    expect(stripOf(shownLine(WORDS, 1, reading(), []), 3508)).toEqual({ top: 486, height: 58 });
  });
});

it("names a file by its SHA-256, as the service does", async () => {
  expect(await sha256Hex(new Blob(["abc"]))).toBe("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
});
