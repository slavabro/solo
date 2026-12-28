"""The live module's browser bindings, shipped as ES modules (`client.js`, `regions.js`, `react.js`). A page served
without a bundler (a server-rendered app's one classic script) takes them through `script`: each module's `export `
keywords and `import` lines dropped, nothing else changed, so its functions are the script's own. A product with a
bundler imports them where the runtime it pins installed them (`folder`, which `python -m
factory_runtime.live.bindings.web` prints for its bundler's alias), never from a copy of its own."""

from __future__ import annotations

import re
from importlib import resources
from pathlib import Path

REGIONS = ("client.js", "regions.js")  # the server-rendered binding, in order: regions.js calls client.js's functions
_EXPORT = re.compile(r"^export ", re.M)
_IMPORT = re.compile(r"^import [^\n]*\n", re.M)


def inlined(text: str) -> str:
    """One module's text as a part of a classic script."""
    return _EXPORT.sub("", _IMPORT.sub("", text))


def source(name: str) -> str:
    """A binding's file as the runtime ships it."""
    return resources.files(__name__).joinpath(name).read_text()


def script(names: tuple[str, ...] = REGIONS) -> str:
    """The bindings `names`, in order, as one classic script's text."""
    return "".join(inlined(source(name)) for name in names)


def folder() -> Path:
    """The folder the installed runtime holds the bindings in: what a product's bundler aliases (e.g. Vite's
    `resolve.alias`), so the files it builds from are its pinned runtime's own and move with the pin."""
    return Path(str(resources.files(__name__)))
