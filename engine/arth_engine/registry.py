"""Plug-ins by kind. For January the registry is a fixed list; a loader comes later.

detect() asks every adapter about a file. Exactly one must claim it: none means an unknown layout,
two means an ambiguous one, and both stop the run.
"""
from __future__ import annotations

from .adapters.zerodha_tradebook import ZerodhaTradebook
from .checks import r2_duplicates
from .errors import AmbiguousLayout, UnknownLayout

ADAPTERS = (ZerodhaTradebook(),)
CHECKS = {r2_duplicates.ID: r2_duplicates}


def detect(blob: bytes, name: str):
    hits = []
    for adapter in ADAPTERS:
        layout = adapter.detect(blob)
        if layout is not None:
            hits.append((adapter, layout))
    if not hits:
        raise UnknownLayout(name, [f"{adapter.kind}: {adapter.explain(blob)}" for adapter in ADAPTERS])
    if len(hits) > 1:
        layouts = ", ".join(layout for _, layout in hits)
        raise AmbiguousLayout(f"{name}: matches more than one layout ({layouts}); refused")
    return hits[0]
