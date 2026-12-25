"""A zip writer for the test pack's made-up downloads: files stored as they are, optionally locked with a
password in the zip format's own scheme (traditional PKWARE encryption, sometimes called ZipCrypto), the
one Python's zipfile can open, as a statement's download sometimes comes locked with the account
holder's date of birth. Written byte by byte, with fixed dates and fixed padding, so every machine
writes the same bytes. aes() marks a file as locked with AES, which zipfile cannot open, for the
refusal of such a zip. This file holds no data of any sample.
"""
from __future__ import annotations

import struct
import zlib

_DATE = ((2026 - 1980) << 9) | (11 << 5) | 14  # 14 November 2026, in the zip's own date format
_LOCKED, _AES = 0x1, 99


def _crc(value: int, byte: int) -> int:
    """CRC-32's step for one byte, without the inversion zlib adds before and after."""
    return zlib.crc32(bytes([byte]), value ^ 0xFFFFFFFF) ^ 0xFFFFFFFF


class _Keys:
    """The three keys of PKWARE's scheme (APPNOTE.TXT, section 6.1), started from the password."""

    def __init__(self, password: bytes):
        self.keys = [0x12345678, 0x23456789, 0x34567890]
        for byte in password:
            self._update(byte)

    def _update(self, byte: int) -> None:
        k0, k1, k2 = self.keys
        k0 = _crc(k0, byte)
        k1 = ((k1 + (k0 & 0xFF)) * 134775813 + 1) & 0xFFFFFFFF
        k2 = _crc(k2, k1 >> 24)
        self.keys = [k0, k1, k2]

    def lock(self, data: bytes) -> bytes:
        out = bytearray()
        for byte in data:
            temp = (self.keys[2] | 2) & 0xFFFF
            out.append(byte ^ (((temp * (temp ^ 1)) >> 8) & 0xFF))
            self._update(byte)
        return bytes(out)


def build(files: dict[str, bytes], password: str | None = None, *, aes: bool = False) -> bytes:
    """A zip of the files, in order, stored. With a password each file is locked with it; with aes each
    file is only marked as locked with AES (method 99), its bytes left as they are."""
    out, central = bytearray(), bytearray()
    for name, data in files.items():
        crc = zlib.crc32(data) & 0xFFFFFFFF
        flags, method, body = 0, 0, data
        if password is not None:
            header = bytes(range(11)) + bytes([crc >> 24])  # the twelfth byte lets a reader check the password
            flags, body = _LOCKED, _Keys(password.encode("utf-8")).lock(header + data)
        if aes:
            flags, method = _LOCKED, _AES
        encoded = name.encode("utf-8")
        offset = len(out)
        out += struct.pack("<4s5H3L2H", b"PK\x03\x04", 20, flags, method, 0, _DATE, crc, len(body), len(data),
                           len(encoded), 0)  # fmt: skip
        out += encoded + body
        central += struct.pack("<4s6H3L5H2L", b"PK\x01\x02", 20, 20, flags, method, 0, _DATE, crc, len(body),
                               len(data), len(encoded), 0, 0, 0, 0, 0, offset)  # fmt: skip
        central += encoded
    start = len(out)
    out += central
    out += struct.pack("<4s4H2LH", b"PK\x05\x06", 0, 0, len(files), len(files), len(central), start, 0)
    return bytes(out)
