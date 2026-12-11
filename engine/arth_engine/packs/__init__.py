"""Workflow packs: which inputs, checks and outputs a workflow uses.

For the January demo a pack is a Python constant. The YAML loader comes after 9 January; run()
already takes the pack as an argument, so nothing else changes when it arrives.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class WorkflowPack:
    id: str
    version: str
    purpose: str  # the consent purpose every case must carry
    inputs: tuple[str, ...]  # document kinds this pack reads
    required: tuple[str, ...]  # kinds that must be present
    checks: tuple[str, ...]  # check IDs, run in this order


from .itr3_fno import ITR3_FNO  # noqa: E402

__all__ = ["WorkflowPack", "ITR3_FNO"]
