"""A PDF writer for the test pack's made-up statements: text in Helvetica placed where a page needs it,
rules, an optional picture, and optional RC4 encryption, written byte by byte (no PDF library), so every
machine writes the same bytes. The samples are in pdf_samples.py, bank_samples.py, fsi_samples.py and
ledger_samples.py; this file holds no data of theirs.
"""
from __future__ import annotations

import hashlib

A4 = (595, 842)
PAD = bytes.fromhex("28BF4E5E4E758A4164004E56FFFA01082E2E00B6D0683E802F0CA9FE6453697A")  # PDF spec, Algorithm 3.2

# Helvetica's widths per 1000 em (Adobe's metrics; Arial's are the same), for text placed by its right
# edge or its middle. Digits, commas and full stops are the same width in Helvetica-Bold.
WIDTHS = {
    **dict(zip(" !\"#$%&'()*+,-./", (278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278))),
    **{str(digit): 556 for digit in range(10)},
    **dict(zip(":;<=>?@", (278, 278, 584, 584, 584, 556, 1015))),
    **dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", (667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833,
                                              722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611))),
    **dict(zip("[\\]^_`", (278, 278, 278, 469, 556, 333))),
    **dict(zip("abcdefghijklmnopqrstuvwxyz", (556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833,
                                              556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500))),
    **dict(zip("{|}~", (334, 260, 334, 584))),
}  # fmt: skip


def num(value: float) -> bytes:
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return (text if text not in ("", "-0") else "0").encode("ascii")


def escape(text: str) -> bytes:
    data = text.encode("latin-1")
    return data.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def width(text: str, size: float) -> float:
    return sum(WIDTHS[char] for char in text) * size / 1000


def text(font: str, size: float, x: float, y: float, words: str, align: str = "left") -> bytes:
    """words in font F1 (Helvetica) or F2 (Helvetica-Bold) at size points, from x (or ending at x, for align
    "right") on the baseline y, in points from the page's bottom left corner."""
    if align == "right":
        x -= width(words, size)
    return b"BT /%s %s Tf 1 0 0 1 %s %s Tm (%s) Tj ET\n" % (font.encode(), num(size), num(x), num(y), escape(words))


def rule(y: float) -> bytes:
    return b"0.5 w 50 %s m 545 %s l S\n" % (num(y), num(y))


def _rc4(key: bytes, data: bytes) -> bytes:
    state = list(range(256))
    j = 0
    for i in range(256):
        j = (j + state[i] + key[i % len(key)]) % 256
        state[i], state[j] = state[j], state[i]
    out = bytearray()
    i = j = 0
    for byte in data:
        i = (i + 1) % 256
        j = (j + state[i]) % 256
        state[i], state[j] = state[j], state[i]
        out.append(byte ^ state[(state[i] + state[j]) % 256])
    return bytes(out)


def _md5(data: bytes) -> bytes:
    return hashlib.md5(data, usedforsecurity=False).digest()


def _security(user: str, owner: str, file_id: bytes, permissions: int = -4) -> tuple[bytes, bytes, bytes]:
    """The standard security handler, revision 2 (PDF 1.4 spec, Algorithms 3.2 to 3.4): O, U and the key."""

    def padded(password: str) -> bytes:
        return (password.encode("latin-1") + PAD)[:32]

    owner_entry = _rc4(_md5(padded(owner))[:5], padded(user))
    key = _md5(padded(user) + owner_entry + (permissions & 0xFFFFFFFF).to_bytes(4, "little") + file_id)[:5]
    return owner_entry, _rc4(key, PAD), key


def build(
    pages: list[bytes], *, image: bytes | None = None, password: str | None = None, size: tuple[int, int] = A4
) -> bytes:
    """A PDF 1.4 file: Helvetica and Helvetica-Bold, one content stream per page, an optional 8x8 grey
    picture called /Im1, and optional RC4 encryption with a user password. Pages are A4 unless a size
    (width and height in points) is given."""
    objects: dict[int, tuple[bytes, bytes | None]] = {
        1: (b"<< /Type /Catalog /Pages 2 0 R >>", None),
        3: (b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>", None),
        4: (b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>", None),
    }
    number = 5
    resources = b"<< /Font << /F1 3 0 R /F2 4 0 R >>"
    if image is not None:
        objects[number] = (
            b"<< /Type /XObject /Subtype /Image /Width 8 /Height 8 /ColorSpace /DeviceGray /BitsPerComponent 8 >>",
            image,
        )
        resources += b" /XObject << /Im1 %d 0 R >>" % number
        number += 1
    resources += b" >>"
    kids = []
    for content in pages:
        objects[number] = (b"<< >>", content)
        objects[number + 1] = (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Resources %s /Contents %d 0 R >>"
            % (size[0], size[1], resources, number),
            None,
        )
        kids.append(number + 1)
        number += 2
    objects[2] = (
        b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(b"%d 0 R" % kid for kid in kids), len(kids)),
        None,
    )
    file_id = _md5(b"arthtrace sample|" + b"|".join(pages) + (image or b""))
    key = encrypt = None
    if password is not None:
        owner_entry, user_entry, key = _security(password, "arthtrace-owner", file_id)
        encrypt = number
        objects[encrypt] = (
            b"<< /Filter /Standard /V 1 /R 2 /O <%s> /U <%s> /P -4 >>"
            % (owner_entry.hex().encode(), user_entry.hex().encode()),
            None,
        )
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = {}
    for index in sorted(objects):
        dictionary, data = objects[index]
        offsets[index] = len(out)
        out += b"%d 0 obj\n" % index
        if data is None:
            out += dictionary
        else:
            if key is not None:
                data = _rc4(_md5(key + index.to_bytes(3, "little") + b"\x00\x00")[:10], data)
            out += dictionary[:-2] + b"/Length %d >>\nstream\n" % len(data) + data + b"\nendstream"
        out += b"\nendobj\n"
    start = len(out)
    size = max(objects) + 1
    out += b"xref\n0 %d\n0000000000 65535 f \n" % size
    out += b"".join(b"%010d 00000 n \n" % offsets[index] for index in range(1, size))
    trailer = b"<< /Size %d /Root 1 0 R /ID [<%s> <%s>]" % (size, file_id.hex().encode(), file_id.hex().encode())
    if encrypt is not None:
        trailer += b" /Encrypt %d 0 R" % encrypt
    out += b"trailer\n" + trailer + b" >>\nstartxref\n%d\n%%%%EOF\n" % start
    return bytes(out)


def pictures(pages: list[tuple[float, float, int, int, bytes]]) -> bytes:
    """A PDF of pages that each hold one black-and-white picture and no text, as a scanner writes one: each
    page's width and height in points, the picture's width and height in pixels, and its rows of bits
    (1 for white), compressed with zlib. The same pictures always give the same bytes."""
    objects: list[bytes] = [b"<< /Type /Catalog /Pages 2 0 R >>", b""]
    kids = []
    for width_pt, height_pt, width_px, height_px, data in pages:
        objects.append(
            b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray /BitsPerComponent 1 "
            b"/Filter /FlateDecode /Length %d >>\nstream\n" % (width_px, height_px, len(data)) + data + b"\nendstream"
        )
        picture = len(objects)
        content = b"q " + num(width_pt) + b" 0 0 " + num(height_pt) + b" 0 0 cm /Im1 Do Q\n"
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"endstream")
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 " + num(width_pt) + b" " + num(height_pt) + b"] "
            b"/Resources << /XObject << /Im1 %d 0 R >> >> /Contents %d 0 R >>" % (picture, len(objects))
        )
        kids.append(len(objects))
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(b"%d 0 R" % kid for kid in kids), len(kids))
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)
    return bytes(out)


def wrap(text: str, limit: float, size: float = 8) -> list[str]:
    """Text cut at its spaces into lines no wider than limit points, as a statement wraps a long value."""
    lines, current = [], ""
    for word in text.split(" "):
        trial = f"{current} {word}" if current else word
        if current and width(trial, size) > limit:
            lines.append(current)
            current = word
        else:
            current = trial
    return [*lines, current]
