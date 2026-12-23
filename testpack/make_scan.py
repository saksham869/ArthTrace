"""Writes the test pack's scanned statement and its reading, as Tesseract read it:

    fixtures/example-bank-scan.pdf            Example Bank's made-up statement (bank_samples.EXAMPLE_PDF) as a
                                              scanner would write it: each page drawn at 300 dots per inch in
                                              black and white, a picture with no text
    fixtures/example-bank-scan.reading.json   the scan as Tesseract read it with arth ocr's settings
                                              (kernel/scans.py), misreadings and all

Both are kept in the repository, so the tests need neither pypdfium2 nor Tesseract: the bytes stay the
same, while another version of either could draw or read the pages a little differently. Run it again
only to make them anew, from the engine folder (it needs the ocr extra and Tesseract):

    uv run --extra ocr python ../testpack/make_scan.py

Every line on the statement is made up; no bank issued it.
"""
from __future__ import annotations

import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures"
DPI = 300
WHITE = 160  # a grey this light or lighter is white paper; darker is ink


def scan(statement: bytes) -> bytes:
    """The statement's pages as black-and-white pictures in a PDF with no text."""
    import pdf_writer
    import pypdfium2

    document = pypdfium2.PdfDocument(statement)
    pages = []
    try:
        for index in range(len(document)):
            page = document[index]
            width_pt, height_pt = page.get_size()
            bitmap = page.render(scale=DPI / 72, grayscale=True)
            buffer, width, height, stride = bytes(bitmap.buffer), bitmap.width, bitmap.height, bitmap.stride
            rows = bytearray()
            for row in range(height):
                line = buffer[row * stride : row * stride + width]
                bits = "".join("1" if value >= WHITE else "0" for value in line).ljust(-(-width // 8) * 8, "1")
                rows += int(bits, 2).to_bytes(len(bits) // 8, "big")
            pages.append((width_pt, height_pt, width, height, zlib.compress(bytes(rows), 9)))
    finally:
        document.close()
    return pdf_writer.pictures(pages)


def main() -> None:
    sys.path.insert(0, str(HERE))
    sys.path.insert(0, str(HERE.parent / "engine"))
    import bank_samples
    from arth_engine.kernel import scans

    FIXTURES.mkdir(exist_ok=True)
    blob = scan(bank_samples.EXAMPLE_PDF)
    (FIXTURES / "example-bank-scan.pdf").write_bytes(blob)
    raw = scans.read(blob)
    (FIXTURES / "example-bank-scan.reading.json").write_text(scans.dumps(raw), encoding="utf-8")
    words = sum(len(page["words"]) for page in raw["pages"])
    print(f"Wrote {FIXTURES}: {len(blob):,} bytes of scan, {words} words read by {raw['engine']['ocr']}")


if __name__ == "__main__":
    main()
