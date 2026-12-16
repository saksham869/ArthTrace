"""Finding the adapter for a file.

detect() asks each of the pack's adapters about a file. Exactly one must claim it: none means an
unknown layout, two means an ambiguous one, and both stop the run. The kernel holds no adapters of
its own; each pack brings the ones it reads.
"""
from __future__ import annotations

from collections.abc import Sequence

from .errors import AmbiguousLayout, UnknownLayout
from .workflow import Adapter


def detect(blob: bytes, name: str, adapters: Sequence[Adapter]) -> tuple[Adapter, str]:
    hits = []
    for adapter in adapters:
        layout = adapter.detect(blob)
        if layout is not None:
            hits.append((adapter, layout))
    if not hits:
        raise UnknownLayout(name, [f"{adapter.kind}: {adapter.explain(blob)}" for adapter in adapters])
    if len(hits) > 1:
        layouts = ", ".join(layout for _, layout in hits)
        raise AmbiguousLayout(f"{name}: matches more than one layout ({layouts}); refused")
    return hits[0]
