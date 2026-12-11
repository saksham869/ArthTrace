"""ArthTrace engine.

A pure library: broker files and the AIS in; canonical records, findings and a manifest out.
It never touches the network or a database, and no clock reading enters its results.
"""
from .version import ENGINE_NAME, ENGINE_VERSION, engine_identity
from .runner import run

__all__ = ["ENGINE_NAME", "ENGINE_VERSION", "engine_identity", "run"]
