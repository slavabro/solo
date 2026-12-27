# Review: #792 — Every ending says what happened in plain words, the same on every face

**Design:** [design.md](design.md)

## What This Does

When a step or run ends badly, every screen and command will say what happened in a sentence a person can read, the same way everywhere.

- The build the weekly limit stopped would read: "▲ Stopped: Build stopped by something outside the change", with the agent's own first line, "You've hit your weekly limit · resets Dec 29 at 11am", shown right under it, then what the system did next and what you can do.
- One record of why a step or run ended replaces the free text each piece of code wrote. Every place that ends a step or run badly today is listed and gives that record. One list of sentences, support's included, says it, and one reader gives it to every face.
- No rule knows about usage limits: the sentence comes from the general design.
- You can reword any sentence, or add your own, from the Desk, the API or the CLI. The change goes through as a pull request, like other settings files.
- The button beside an ending is only offered where it applies: "Resume" only on the step where the run stopped, "Answer" when the run waits for you, "Start a new run" when it can't be resumed, and "Nothing for you to do" only when the system is carrying on by itself.

## Data Changes

- Run log, `outputs.note` and `runs.says`: these columns hold a typed record instead of free text, so no new store version is needed. Old rows still display, quoted as they were written (with credentials hidden and your home folder shown as `~`), and they are counted.
- Temporal history: a step's record is passed along without the source's words. The words are read back from the kept output file when the step's end is written, so one long error message can never bloat the history.

## New Files, Modified Files, Deleted Files and Totals

> Drawn by the factory from the design's Files table (`factory task step review-files`, after every step that writes
> the design): write no file list here.

## New Files

- `plugins/factory/sfactory/endings.py`
  The core, standard library only and no I/O: `Ending`, `Quote`, the codec, `Catalogue`, `Told`, `Source`. The one owner of the record's shape and of how a sentence is built from it
- `plugins/factory/sfactory/endings.toml`
  The factory's catalogue as data: classes' words, sources' labels, the "what next" phrases, every kind's sentence with its names, allowed classes and a sample; support's signal sentences too
- `plugins/factory/sfactory/endingsources.py`
  The adapters (agent, script, check, step, human, flow, engine, operator), the one place an `Ending` is built outside the core, and the one loader of the catalogue (the factory's file plus the project's `endings.toml` in the SDLC folder its config names, falling back to the factory's file when the project's is broken); wires redaction and the bound, and gives a record its quote back from its kept evidence (`requote`)
- `plugins/factory/sfactory/endingscontract.py`
  The conformance suite every source adapter passes (a mixin for `unittest.TestCase`); owner of the suite. It imports nothing from its package (the subclass hands it the core module), so the same bytes work in the plugin and in the runtime
- `runtime/factory_runtime/endings/__init__.py`
  The runtime module a product's workflows use to give the same record (the module shape, `docs/designs/modules.md` §3)
- `runtime/factory_runtime/endings/core/__init__.py`
  Marks the module's core
- `runtime/factory_runtime/endings/core/model.py`
  Byte-identical copy of #1 (a product installs the runtime and never the plugin); `tests/test_endings.py` holds the two equal
- `runtime/factory_runtime/endings/testing/__init__.py`
  The module's test kit
- `runtime/factory_runtime/endings/testing/conformance.py`
  Byte-identical copy of #4: a product's adapter runs the same suite; `tests/test_endings.py` holds the two equal
- `tests/test_endings.py`
  The core: codec, catalogue loading, sentence rules, legacy rows, the copy check
- `tests/test_endings_sources.py`
  Every adapter passes the conformance suite; the catalogue and the adapters agree; the project's catalogue is found, checked and falls back
- `tests/test_endings_real_failures.py`
  Replays the real failures through the adapters and the reader
- `tests/fixtures/endings/real_failures.json`
  The frozen rows: facts, today's text, the expected kind and sentence
- `tests/test_one_reader.py`
  Guard: only `runlog.py` reads the stored record, and no module but `endings.py` and `endingsources.py` constructs an `Ending`
- `runtime/tests/test_endings_module.py`
  The module contract on the real package, the conformance suite on an in-memory source
- `engine/tests/test_endings_faces.py`
  One sentence on every face; one sample for every kind; the measure; support reads the record
- `engine/tests/histories/flow-step-failed.json`
  A history recorded on today's code in which a step's activity fails and the workflow passes `problem`: the replay proof of the `ending-record` patch

## Modified Files

- `runtime/factory_runtime/support/core/evidence.py`
  `redact` becomes the one in `endings` core (it keeps its name for support's callers, with no patterns of its own), imported through the new pure-core exception (#11)
- `runtime/factory_runtime/testing/contract.py`
  A new, narrower exception, with its own reason and test: a module's **core** may import `factory_runtime.endings.core` (`SHARED_CORE = ("endings",)`), the one pure standard-library base every module tells an ending with. Today's `SHARED = ("temporal",)` allows only bindings, and stays as it is
- `docs/designs/modules.md`
  Section 3 and 9 name `endings` and the one cross-import it allows
- `plugins/factory/sfactory/runlog.py`
  `end` and `finish` take the `Ending` (and `end` refuses a `cause` whose class differs from the record's); `output_end` loses `note`; `add_ending`; `endings_of`, `why`, `words_of`, `ending_measure` are the one reader; what a person can do is worked out from the step and what came next; `reasons`/`reasons_of` go
- `plugins/factory/sfactory/flow.py`
  `_close_outputs` and `end` build the step's `Ending` through the adapters instead of joining notes; `finish` builds the run's (`run.stopped`, `run.cost_cap`, `run.unfiled`); `cause_line` and `failure_lines` are imported from `excerpt`; `_close`, `answer`, `_keep_words`, `_reasons`, `approval_notes`, `run_cause`, `outputs_text` read through the reader
- `plugins/factory/sfactory/agentresult.py`
  `AgentResult.last_words` and `.stated`: the client's last words and its own stated reason, read per format (claude stream and json, codex, text)
- `plugins/factory/sfactory/flowstats.py`
  `Why.reason` becomes the ending; `part_words` no longer tells the failure in the engine's vocabulary
- `plugins/factory/sfactory/limits.py`
  Passes the endings (`runlog.endings_of`) where it passed `reasons_of`
- `plugins/factory/sfactory/doctor.py`
  `checks` reads the step's ending through the reader; the prepare failure becomes a `step.unprepared` ending
- `plugins/factory/sfactory/sdlc.py`
  `factory sdlc check` validates the project's `endings.toml` with the same loader; `factory sdlc run` prints the ending's text
- `plugins/factory/sfactory/reports/model.py`
  A failed step's word in the task report's `states` is the reader's sentence
- `plugins/factory/sfactory/ui/detail.py`
  `ending(told)`: the one UI part (sentence, what next and what to do with its action, the source's words folded, the evidence link)
- `plugins/factory/sfactory/ui/html.py`
  The part's styles, from tokens only
- `engine/engine/models.py`
  `FlowStepInput.ending` (the record as `endings.plain`, without its quote) beside `problem`, which stays one release as a deprecated field an execution begun before still sends; `StepResult` and `FlowCheck` carry `ending`
- `engine/engine/workflows/flow.py`
  Every place that ends a step or a run badly (the table "Every place that ends badly") passes a record: the one the activity carried, else the engine's own from the typed Temporal failure (never its text); versioned with `workflow.patched("ending-record")`
- `engine/engine/activities/agent.py`
  Every `ApplicationError` it raises (a non-zero exit, a signal, a budget stop, `WorktreeMissing`, `AgentMissing`) carries its ending in `details`, without the quote; a session that is not ok returns its ending in `StepResult.ending`
- `engine/engine/activities/flows.py`
  `flow_end`, `flow_close`, the handover step write endings (the record carried, its quote given back from the kept evidence by `endingsources.requote`, else `endings.legacy(problem)` for an old-shape input); `FlowRefused` carries its ending; `flow_check` gives `check.cost_cap` and `check.sends_back_used` in `FlowCheck.ending`; the engine log line says the sentence
- `engine/engine/ops.py`
  `run_outputs`, the run read and `resume_preview` carry `why` (the reader's value) and drop the raw note; `ending_measure`
- `engine/engine/api.py`
  A read `endings` (the catalogue, with each kind's sample), named with `settings=` for the `endings` settings kind so every face changes it through `settings.change`; a read `ending-measure`; the run reads carry `why`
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
- `plugins/factory/sfactory/settingskinds.py`
  A settings kind `endings`: the project's `<sdlc dir>/endings.toml` (add a kind, or reword a factory kind's sentence), checked by the catalogue's loader, saved by `settings.change` as a flow run that opens a PR (`docs/factory-sdlc.md`, "A settings change is a flow run")
- `engine/engine/activities/repo.py`
  `PrepareFailed` and `PrepareCrashed` carry the `step.unprepared` ending in `details`
- `engine/tests/test_activities.py`
  The agent activity, given a kept stream file, raises `AgentFailed` with the agent's ending in `details` and no quote; `flow_end` and `flow_close` with an old-shape (`problem`) input
- `tests/test_flow_causes.py`
  Its `outputs["note"]` assertions (lines 210, 484) assert the record through `runlog.why`
- `tests/test_script_outcomes.py`
  Its note assertion (line 371) asserts the `script.reported` record
- `tests/test_outputs.py`
  Its note assertion (line 200) asserts the record; real steps that fail by check, missing file and both at once
- `tests/test_doctor.py`
  The prepare failure reads as `step.unprepared` through the reader
- `tests/test_flowstats.py`
  A lost part's words carry the reader's sentence and none of `[rules] banned`
- `tests/test_limits.py`
  `limits` reads `runlog.endings_of` where it read `reasons_of`
- `plugins/factory/sfactory/excerpt.py`
  `cause_line` and `failure_lines` move here from `flow.py`, unchanged, so `endingsources` reads a kept output without importing `flow`

Totals: 17 new, 39 modified, 0 deleted

## Key Decisions

- Why keep the record in the old columns? A new store version would delete the history of every past run, and you asked for old rows to display.
- Why copy two files into the runtime? The plugin installs without the runtime, and a product installs the runtime without the plugin, so the record and its test suite have to exist in both. A test fails when either copy differs from the original.
- Why can a project reword the factory's sentences? Every config must be changeable from every face. Without rewording, a wrong sentence could not be fixed from the page that shows them all.

## Open Questions

- Split into four sub-tasks (core and store; the adapters and the transport; the faces and the settings kind; support and the product module)? Recommended: yes. This run designs the whole task as one.
- Core placement: one file owned by the plugin, plus a checked copy in the runtime. Recommended.
- Store: the record goes in the existing columns. Recommended; a later store version can rename the columns once old history may go.
- Run key: today's normalised words, plus the kind and names. Recommended, because it keeps today's pause and repeat behaviour.
- Changing sentences from a face: a settings kind that can add kinds and reword the factory's. Recommended.
- A check's plain name: the name the flow declares for it, otherwise "its check" without a name. If the run log already records a block's own plain name, the build uses that.
- Which hold waits for you: the build uses the same field the "waiting for you" display already reads.
- The row count: the ask says 97, and the record holds 90 today. The test freezes whatever rows it exports.
- Product adoption of its own failure line: not now. The module and its suite are ready for the first product.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
