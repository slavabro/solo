"""`python -m factory_runtime.live.bindings.web`: the folder of the browser bindings this runtime installed, for a
product's bundler alias (a component binding is imported from the pinned runtime, never copied into a product)."""

from . import folder

print(folder())
