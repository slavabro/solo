"""The live module's browser bindings, shipped as ES modules (`client.js`, `regions.js`, `react.js`). A page served
without a bundler (a server-rendered app's one classic script) takes them through `script`: each module's `export `
keywords and `import` lines dropped, nothing else changed, so its functions are the script's own."""

from __future__ import annotations

import re
from importlib import resources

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
