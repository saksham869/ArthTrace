"""Canonical JSON.

Keys sorted, no whitespace, decimals written as strings at the scale they carry, UTF-8, and no
floats or timestamps. The manifest hash is the SHA-256 of these bytes (Engine Spec, manifest).
Lists are written in the order given: callers sort them by ID first.
"""
from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from typing import Any


class NotCanonical(TypeError):
    """A value that has no single canonical form."""


def _check(value: Any, path: str = "$") -> None:
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        raise NotCanonical(f"{path}: floats are not allowed in canonical output")
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise NotCanonical(f"{path}: {value} is not a finite decimal")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise NotCanonical(f"{path}: keys must be strings")
            _check(item, f"{path}.{key}")
        return
    if isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _check(item, f"{path}[{index}]")
        return
    raise NotCanonical(f"{path}: {type(value).__name__} is not allowed in canonical output")


def _decimal_text(value: Decimal) -> str:
    if value == 0:
        value = abs(value)  # never write "-0.00"
    return format(value, "f")


def _default(value: Any) -> str:
    if isinstance(value, Decimal):
        return _decimal_text(value)
    raise NotCanonical(f"{type(value).__name__} is not allowed in canonical output")


def canonical_bytes(value: Any) -> bytes:
    _check(value)
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=_default)
    return text.encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def digest(value: Any) -> str:
    """SHA-256 of the canonical bytes of a value."""
    return sha256_hex(canonical_bytes(value))
