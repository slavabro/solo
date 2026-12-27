# Review: #792 — Every ending says what happened in plain words, the same on every face

**Design:** [design.md](design.md)

## What This Does

Everything that ends badly says what happened in a sentence a person can read, the same on every screen and command.

- The build the weekly limit stopped would read: "Build stopped by something outside the change", then what the system did next, what you can do, and the agent's own last words folded below.
- One record of why a step or run ended replaces the free text each piece of code wrote; one list of sentences (support's included) says it; one reader gives it to every face.
- No rule knows about usage limits: the sentence comes from the general design.

## Data Changes

- Run log, `outputs.note` and `runs.says`: they hold a typed record instead of free text, in the same columns, so no new store version is made and old rows still display (shown as "recorded before endings had sentences", with their text quoted, and counted).

## New Files, Modified Files, Deleted Files and Totals

> Drawn by the factory from the design's Files table (`factory task step review-files`, after every step that writes
> the design): write no file list here.

## New Files

- `plugins/factory/sfactory/endings.py`
  The core, standard library only and no I/O: `Ending`, `Quote`, the codec, `Catalogue`, `Told`, `Source`. The one owner of the record's shape and of how a sentence is built from it
- `plugins/factory/sfactory/endings.toml`
  The factory's catalogue as data: classes' words, sources' labels, the "what next" phrases, every kind's sentence with its names, allowed classes and a sample; support's signal sentences too
- `plugins/factory/sfactory/endingsources.py`
  The adapters (agent, script, check, human, flow, engine) and the one loader of the catalogue (the factory's file plus the project's `endings.toml` in its SDLC folder); wires redaction and the bound
- `plugins/factory/sfactory/endingscontract.py`
  The conformance suite every source adapter passes (a mixin for `unittest.TestCase`); owner of the suite
- `runtime/factory_runtime/endings/__init__.py`
  The runtime module a product's workflows use to give the same record (the module shape, `docs/designs/modules.md` §3)
- `runtime/factory_runtime/endings/core/__init__.py`
  Marks the module's core
- `runtime/factory_runtime/endings/core/model.py`
  Byte-identical copy of #1 (a product installs the runtime and never the plugin); `tests/test_endings.py` holds the two equal
- `runtime/factory_runtime/endings/testing/__init__.py`
  The module's test kit
- `runtime/factory_runtime/endings/testing/conformance.py`
  Byte-identical copy of #4: a product's adapter runs the same suite
- `tests/test_endings.py`
  The core: codec, catalogue loading, sentence rules, legacy rows, the copy check
- `tests/test_endings_sources.py`
  Every adapter passes the conformance suite; the catalogue and the adapters agree
- `tests/test_endings_real_failures.py`
  Replays the real failures through the adapters and the reader
- `tests/fixtures/endings/real_failures.json`
  The frozen rows: facts, today's text, the expected kind and sentence
- `tests/test_one_reader.py`
  Guard: only `runlog.py` reads the stored record
- `runtime/tests/test_endings_module.py`
  The module contract on the real package, the conformance suite on an in-memory source
- `engine/tests/test_endings_faces.py`
  One sentence on every face; one sample for every kind; the measure; support reads the record

## Modified Files

- `runtime/factory_runtime/support/core/evidence.py`
  `redact` becomes the one in `endings` core (it keeps its name for support's callers, with no patterns of its own)
- `runtime/factory_runtime/testing/contract.py`
  A module's core may import `factory_runtime.endings.core` (the record every module tells an ending with), as `temporal` is the one other exception
- `docs/designs/modules.md`
  Section 3 and 9 name `endings` and the one cross-import it allows
- `plugins/factory/sfactory/runlog.py`
  `end` and `finish` take the `Ending`; `output_end` loses `note`; `add_ending`; `endings_of`, `why`, `words_of`, `ending_measure` are the one reader; `reasons`/`reasons_of` go
- `plugins/factory/sfactory/flow.py`
  `_close_outputs` and `end` build the step's `Ending` through the adapters instead of joining notes; `_close`, `answer`, `_keep_words`, `_reasons`, `approval_notes`, `run_cause`, `outputs_text` read through the reader
- `plugins/factory/sfactory/agentresult.py`
  `AgentResult.last_words` and `.stated`: the client's last words and its own stated reason, read per format (claude stream and json, codex, text)
- `plugins/factory/sfactory/flowstats.py`
  `Why.reason` becomes the ending; `part_words` no longer tells the failure in the engine's vocabulary
- `plugins/factory/sfactory/limits.py`
  Passes the endings (`runlog.endings_of`) where it passed `reasons_of`
- `plugins/factory/sfactory/doctor.py`
  `checks` reads the step's ending through the reader; the prepare failure becomes a `check.failed` ending
- `plugins/factory/sfactory/sdlc.py`
  `factory sdlc check` validates the project's `endings.toml` with the same loader; `factory sdlc run` prints the ending's text
- `plugins/factory/sfactory/reports/model.py`
  A failed step's word in the task report's `states` is the reader's sentence
- `plugins/factory/sfactory/ui/detail.py`
  `ending(told)`: the one UI part (sentence, what next and what to do with its action, the source's words folded, the evidence link)
- `plugins/factory/sfactory/ui/html.py`
  The part's styles, from tokens only
- `engine/engine/models.py`
  `FlowStepInput.problem` becomes `ending` (a plain dict of the record); `StepResult` carries `ending`
- `engine/engine/workflows/flow.py`
  The workflow builds the engine's own endings from the typed Temporal failure (never its text) and passes the record on; versioned with `workflow.patched`
- `engine/engine/activities/agent.py`
  A non-zero exit, a signal, a budget stop raise `ApplicationError` carrying the agent's ending in `details`
- `engine/engine/activities/flows.py`
  `flow_end`, `flow_close`, the handover step write endings; the engine log line says the sentence
- `engine/engine/ops.py`
  `run_outputs`, the run read and `resume_preview` carry `why` (the reader's value) and drop the raw note; `ending_measure`
- `engine/engine/api.py`
  A read `endings` (the catalogue, with each kind's sample) and a read `ending-measure`; the run reads carry `why`
- `engine/engine/desk/pages.py`
  The run page's "Why:" line and its `output_html` note become the one part
- `engine/engine/desk/figures.py`
  `attempt_lost` no longer says a failure; the "Lost" words keep naming time only
- `engine/engine/desk/overview.py`
  A failed run's problem row is the one part; the measure shows as a figure
- `engine/engine/desk/design_page.py`
  A sample of the part for every kind of the catalogue
- `engine/engine/support/catalog.py`
  `READS` loses its `says` lambdas: each kind's sentence is a catalogue entry
- `engine/engine/support/service.py`
  A run's line in the case's evidence is the reader's sentence and its quote
- `engine/engine/support/steps.py`
  `answer` reads the person's words through the reader
- `engine/engine/support/adapters.py`
  `EngineOperator` returns the `support.not_done` ending when an operation cannot be done
- `tests/test_runlog.py`
  The writer takes the record; a failed step without one is refused; a row written before it reads as legacy
- `tests/test_agentresult.py`
  `last_words` and `stated` in every format; never raises

Totals: 16 new, 29 modified, 0 deleted

## Key Decisions

- Why keep the record in the old columns? A new store version deletes the history of every past run; you asked for old rows to display.
- Why a copy of one file in the runtime? The plugin installs without the runtime and a product installs the runtime without the plugin, so one file has to be in both; a test fails when they differ.
- Why does support's sentence move into the same list? One owner of every sentence; support still decides what to try from the class, as today.
- The kind of ending is always set by code where it happens, never worked out from words, so the quoted words decide nothing.

## Open Questions

- Split into four sub-tasks (core and store, adapters, faces, support and product module)? Recommended: yes; an unattended run designs the whole task.
- Core placement: one plugin-owned file plus a checked runtime copy. Recommended.
- Store: envelope in the existing columns. Recommended; a later `v6` can rename them when history may go.
- Run key: today's normalised words plus the kind and names. Recommended, keeps today's pause and repeat behaviour.
- Changing the sentences from a face: for now by pull request like flows and blocks; every face shows them.
- The check's plain name: the action's declared name, else the step's name (to confirm against the flow files at build).
- The row count: the ask says 97, the record holds 90 today; the test freezes what it exports.
- Product adoption of its own failure line: not now; the module and suite are ready for the first product.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
