"""The endings module (docs/designs/modules.md §3): the record of why a step or run ended and the sentence a person reads
for it, the same type the factory's run log keeps. A product's workflows give an `Ending` where something ends, from
what their code holds, and tell it through a `Catalogue` of their own sentences; its adapters pass the conformance suite
in `testing`. The core is a byte-identical copy of the factory's `plugins/factory/sfactory/endings.py` (a product
installs the runtime and never the plugin; the factory's tests hold the two equal). Its core is the one other module's
core any module may import (`testing/contract.py`, SHARED_CORE)."""
