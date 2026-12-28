"""The endings core: the record, its codec, the catalogue and what a face shows. Standard library only, no I/O (the
contract check enforces it). The workflow's sandbox passes this package through (PASSTHROUGH_MODULES)."""

from .model import (CALM, CONTRACT, ENVELOPE, FALLBACK, HIDDEN, LEGACY, NOTES, REWORDABLE, VERSION, WORLD, Catalogue,
                    CatalogueError, Do, Ending, EngineFact, EngineSource, Entry, Next, Quote, Source, Told, decode,
                    encode, legacy, of_plain, plain, redact)

__all__ = [
    "CALM", "CONTRACT", "Catalogue", "CatalogueError", "Do", "ENVELOPE", "Ending", "EngineFact", "EngineSource", "Entry",
    "FALLBACK", "HIDDEN", "LEGACY", "NOTES", "Next", "PASSTHROUGH_MODULES", "Quote", "REWORDABLE", "Source", "Told",
    "VERSION", "WORLD", "decode", "encode", "legacy", "of_plain", "plain", "redact",
]

PASSTHROUGH_MODULES = ("factory_runtime.endings.core",)
