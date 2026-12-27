"""The endings core: the record, its codec, the catalogue and what a face shows. Standard library only, no I/O (the
contract check enforces it). The workflow's sandbox passes this package through (PASSTHROUGH_MODULES)."""

from .model import (CALM, ENVELOPE, FALLBACK, HIDDEN, LEGACY, REWORDABLE, VERSION, Catalogue, CatalogueError, Do,
                    Ending, Entry, Next, Quote, Source, Told, decode, encode, legacy, of_plain, plain, redact)

__all__ = [
    "CALM", "Catalogue", "CatalogueError", "Do", "ENVELOPE", "Ending", "Entry", "FALLBACK", "HIDDEN", "LEGACY", "Next",
    "PASSTHROUGH_MODULES", "Quote", "REWORDABLE", "Source", "Told", "VERSION", "decode", "encode", "legacy", "of_plain",
    "plain", "redact",
]

PASSTHROUGH_MODULES = ("factory_runtime.endings.core",)
