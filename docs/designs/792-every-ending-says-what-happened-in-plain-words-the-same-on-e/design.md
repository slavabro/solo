# #792: Every ending says what happened in plain words, the same on every face: one record of why a step or run ended, one catalogue of sentences, one reader

**Design:** approved

## Description

When a step or run ends badly the Desk shows what the failing code happened to write: a command line and an exit code,
a file name, an error class with a path. A build the subscription's weekly limit stopped read "AgentFailed: the agent
exited with 1; output /Users/…", while the agent's own last words, "You've hit your weekly limit · resets Dec 29 at
11am", sat in a file nobody was pointed to. This change replaces the free-text note with one typed record of an ending
(`kind`, `class`, `names`, the source's `said`, its `evidence`), set by code where the ending happens, one catalogue of
sentences keyed by kind (support's sentences join it), one small adapter per kind of source behind one interface and
one conformance suite, and one reader (`runlog.why`) that every face draws through one UI part. No kind knows about
usage limits: the sentence for the weekly limit falls out of "the agent exited with an error, and these were its last
words".

## Files to Create/Modify

No file below is one of the project's rules files (skills, `.factory.toml`, `.factory/`): the build changes none. The
design only reads `sfactory/causes.py` (the class, kept as it is), `sfactory/outputs.py` and
`sfactory/agentsession.py`; `sfactory/excerpt.py` takes `cause_line` and `failure_lines` from `flow.py` unchanged (#56),
so the adapters read a kept output without importing `flow`.

| # | File | Action | Description |
|---|---|---|---|
| 1 | `plugins/factory/sfactory/endings.py` | Create | The core, standard library only and no I/O: `Ending`, `Quote`, the codec, `Catalogue`, `Told`, `Source`. The one owner of the record's shape and of how a sentence is built from it |
| 2 | `plugins/factory/sfactory/endings.toml` | Create | The factory's catalogue as data: classes' words, sources' labels, the "what next" phrases, every kind's sentence with its names, allowed classes and a sample; support's signal sentences too |
| 3 | `plugins/factory/sfactory/endingsources.py` | Create | The adapters (agent, script, check, step, human, flow, engine, operator), the one place an `Ending` is built outside the core, and the one loader of the catalogue (the factory's file plus the project's `endings.toml` in the SDLC folder its config names, falling back to the factory's file when the project's is broken); wires redaction and the bound, and gives a record its quote back from its kept evidence (`requote`) |
| 4 | `plugins/factory/sfactory/endingscontract.py` | Create | The conformance suite every source adapter passes (a mixin for `unittest.TestCase`); owner of the suite. It imports nothing from its package (the subclass hands it the core module), so the same bytes work in the plugin and in the runtime |
| 5 | `runtime/factory_runtime/endings/__init__.py` | Create | The runtime module a product's workflows use to give the same record (the module shape, `docs/designs/modules.md` §3) |
| 6 | `runtime/factory_runtime/endings/core/__init__.py` | Create | Marks the module's core |
| 7 | `runtime/factory_runtime/endings/core/model.py` | Create | Byte-identical copy of #1 (a product installs the runtime and never the plugin); `tests/test_endings.py` holds the two equal |
| 8 | `runtime/factory_runtime/endings/testing/__init__.py` | Create | The module's test kit |
| 9 | `runtime/factory_runtime/endings/testing/conformance.py` | Create | Byte-identical copy of #4: a product's adapter runs the same suite; `tests/test_endings.py` holds the two equal |
| 10 | `runtime/factory_runtime/support/core/evidence.py` | Modify | `redact` becomes the one in `endings` core (it keeps its name for support's callers, with no patterns of its own), imported through the new pure-core exception (#11) |
| 11 | `runtime/factory_runtime/testing/contract.py` | Modify | A new, narrower exception, with its own reason and test: a module's **core** may import `factory_runtime.endings.core` (`SHARED_CORE = ("endings",)`), the one pure standard-library base every module tells an ending with. Today's `SHARED = ("temporal",)` allows only bindings, and stays as it is |
| 12 | `docs/designs/modules.md` | Modify | Section 3 and 9 name `endings` and the one cross-import it allows |
| 13 | `plugins/factory/sfactory/runlog.py` | Modify | `end` and `finish` take the `Ending` (and `end` refuses a `cause` whose class differs from the record's); `output_end` loses `note`; `add_ending`; `endings_of`, `why`, `words_of`, `ending_measure` are the one reader; what a person can do is worked out from the step and what came next; `reasons`/`reasons_of` go |
| 14 | `plugins/factory/sfactory/flow.py` | Modify | `_close_outputs` and `end` build the step's `Ending` through the adapters instead of joining notes; `finish` builds the run's (`run.stopped`, `run.cost_cap`, `run.unfiled`); `cause_line` and `failure_lines` are imported from `excerpt`; `_close`, `answer`, `_keep_words`, `_reasons`, `approval_notes`, `run_cause`, `outputs_text` read through the reader |
| 15 | `plugins/factory/sfactory/agentresult.py` | Modify | `AgentResult.last_words` and `.stated`: the client's last words and its own stated reason, read per format (claude stream and json, codex, text) |
| 16 | `plugins/factory/sfactory/flowstats.py` | Modify | `Why.reason` becomes the ending; `part_words` no longer tells the failure in the engine's vocabulary |
| 17 | `plugins/factory/sfactory/limits.py` | Modify | Passes the endings (`runlog.endings_of`) where it passed `reasons_of` |
| 18 | `plugins/factory/sfactory/doctor.py` | Modify | `checks` reads the step's ending through the reader; the prepare failure becomes a `step.unprepared` ending |
| 19 | `plugins/factory/sfactory/sdlc.py` | Modify | `factory sdlc check` validates the project's `endings.toml` with the same loader; `factory sdlc run` prints the ending's text |
| 20 | `plugins/factory/sfactory/reports/model.py` | Modify | A failed step's word in the task report's `states` is the reader's sentence |
| 21 | `plugins/factory/sfactory/ui/detail.py` | Modify | `ending(told)`: the one UI part (sentence, what next and what to do with its action, the source's words folded, the evidence link) |
| 22 | `plugins/factory/sfactory/ui/html.py` | Modify | The part's styles, from tokens only |
| 23 | `engine/engine/models.py` | Modify | `FlowStepInput.ending` (the record as `endings.plain`, without its quote) beside `problem`, which stays one release as a deprecated field an execution begun before still sends; `StepResult` and `FlowCheck` carry `ending` |
| 24 | `engine/engine/workflows/flow.py` | Modify | Every place that ends a step or a run badly (the table "Every place that ends badly") passes a record: the one the activity carried, else the engine's own from the typed Temporal failure (never its text); versioned with `workflow.patched("ending-record")` |
| 25 | `engine/engine/activities/agent.py` | Modify | Every `ApplicationError` it raises (a non-zero exit, a signal, a budget stop, `WorktreeMissing`, `AgentMissing`) carries its ending in `details`, without the quote; a session that is not ok returns its ending in `StepResult.ending` |
| 26 | `engine/engine/activities/flows.py` | Modify | `flow_end`, `flow_close`, the handover step write endings (the record carried, its quote given back from the kept evidence by `endingsources.requote`, else `endings.legacy(problem)` for an old-shape input); `FlowRefused` carries its ending; `flow_check` gives `check.cost_cap` in `FlowCheck.ending` (`check.sends_back_used` was dropped in build: see the second-pass entry (f)); the engine log line says the sentence |
| 27 | `engine/engine/ops.py` | Modify | `run_outputs`, the run read and `resume_preview` carry `why` (the reader's value) and drop the raw note; `ending_measure` |
| 28 | `engine/engine/api.py` | Modify | A read `endings` (the catalogue, with each kind's sample), named with `settings=` for the `endings` settings kind so every face changes it through `settings.change`; a read `ending-measure`; the run reads carry `why` |
| 29 | `engine/engine/desk/pages.py` | Modify | The run page's "Why:" line and its `output_html` note become the one part |
| 30 | `engine/engine/desk/figures.py` | Modify | `attempt_lost` no longer says a failure; the "Lost" words keep naming time only |
| 31 | `engine/engine/desk/overview.py` | Modify | A failed run's problem row is the one part; the measure shows as a figure |
| 32 | `engine/engine/desk/design_page.py` | Modify | A sample of the part for every kind of the catalogue |
| 33 | `engine/engine/support/catalog.py` | Modify | `READS` loses its `says` lambdas: each kind's sentence is a catalogue entry |
| 34 | `engine/engine/support/service.py` | Modify | A run's line in the case's evidence is the reader's sentence and its quote |
| 35 | `engine/engine/support/steps.py` | Modify | `answer` reads the person's words through the reader |
| 36 | `engine/engine/support/adapters.py` | Modify | `EngineOperator` returns the `support.not_done` ending when an operation cannot be done |
| 37 | `tests/test_endings.py` | Create | The core: codec, catalogue loading, sentence rules, legacy rows, the copy check |
| 38 | `tests/test_endings_sources.py` | Create | Every adapter passes the conformance suite; the catalogue and the adapters agree; the project's catalogue is found, checked and falls back |
| 39 | `tests/test_endings_real_failures.py` | Create | Replays the real failures through the adapters and the reader |
| 40 | `tests/fixtures/endings/real_failures.json` | Create | The frozen rows: facts, today's text, the expected kind and sentence |
| 41 | `tests/test_one_reader.py` | Create | Guard: only `runlog.py` reads the stored record, and no module but `endings.py` and `endingsources.py` constructs an `Ending` |
| 42 | `tests/test_runlog.py` | Modify | The writer takes the record; a failed step without one is refused; a row written before it reads as legacy |
| 43 | `runtime/tests/test_endings_module.py` | Create | The module contract on the real package, the conformance suite on an in-memory source |
| 44 | `engine/tests/test_endings_faces.py` | Create | One sentence on every face; one sample for every kind; the measure; support reads the record |
| 45 | `tests/test_agentresult.py` | Modify | `last_words` and `stated` in every format; never raises |
| 46 | `plugins/factory/sfactory/settingskinds.py` | Modify | A settings kind `endings`: the project's `<sdlc dir>/endings.toml` (add a kind, or reword a factory kind's sentence), checked by the catalogue's loader, saved by `settings.change` as a flow run that opens a PR (`docs/factory-sdlc.md`, "A settings change is a flow run") |
| 47 | `engine/engine/activities/repo.py` | Modify | `PrepareFailed` and `PrepareCrashed` carry the `step.unprepared` ending in `details` |
| 48 | `engine/tests/histories/flow-step-failed.json` | Create | A history recorded on today's code in which a step's activity fails and the workflow passes `problem`: the replay proof of the `ending-record` patch |
| 49 | `engine/tests/test_activities.py` | Modify | The agent activity, given a kept stream file, raises `AgentFailed` with the agent's ending in `details` and no quote; `flow_end` and `flow_close` with an old-shape (`problem`) input |
| 50 | `tests/test_flow_causes.py` | Modify | Its `outputs["note"]` assertions (lines 210, 484) assert the record through `runlog.why` |
| 51 | `tests/test_script_outcomes.py` | Modify | Its note assertion (line 371) asserts the `script.reported` record |
| 52 | `tests/test_outputs.py` | Modify | Its note assertion (line 200) asserts the record; real steps that fail by check, missing file and both at once |
| 53 | `tests/test_doctor.py` | Modify | The prepare failure reads as `step.unprepared` through the reader |
| 54 | `tests/test_flowstats.py` | Modify | A lost part's words carry the reader's sentence and none of `[rules] banned` |
| 55 | `tests/test_limits.py` | Modify | `limits` reads `runlog.endings_of` where it read `reasons_of` |
| 56 | `plugins/factory/sfactory/excerpt.py` | Modify | `cause_line` and `failure_lines` move here from `flow.py`, unchanged, so `endingsources` reads a kept output without importing `flow` |

## Technical Design

### What exists and what each piece becomes

| Today | Becomes |
|---|---|
| `outputs.note`, free text, written by `output_end(note=…)` from five places | The record, encoded in the same column (below), written only by `runlog.end` and `runlog.add_ending` |
| `runs.says`, a run's own words, written by `finish(says=…)` | The same record, in the same column |
| `runlog.why(run)`, a string, run level only | `runlog.why(run, seq=None) -> Told`, for a run and for a step; every face reads it |
| The "Why:" line, "Lost, failed: failed at build (world)", `causes.jsonl`, the note | The one part. `causes.jsonl` stays as the retry record (it keys repeats; it is not told to a person) |
| `Kind.says` lambdas in `engine/support/catalog.py` | Catalogue entries keyed by the signal's event name |
| `evidence.redact` | The same function, owned by `endings` core |
| `flow.cause_line` and `failure_lines` | Moved unchanged to `excerpt.py` (`flow` imports them from there): the script and check adapters' `line` fact is `cause_line`'s output, and `requote` reads a kept output with them |
| `causes.py` | Unchanged: the class still decides routing |

### Where it lives (the point 2 question)

`plugins/factory` is standard library only and installed with no runtime; a product installs `factory-runtime` and never
the plugin; the engine imports both. So one pure file has to be importable from both, and the module rule forbids
support importing another module. The core is therefore one standard-library file, owned by
`plugins/factory/sfactory/endings.py`, and the runtime holds a byte-identical copy as the core of a new module
`factory_runtime.endings`, with a test that fails, with the `cp` command in its message, when they differ. That copy is
the one a reviewer is asked to accept (`principles.one-owner`: a copy that cannot be avoided, with its check). Support's
core does not import it as a sibling module. It imports it through a **new, narrower exception** (#11): today
`contract.py` lets only a module's bindings import another package (`SHARED = ("temporal",)`), and no core imports
anything outside its module. The new `SHARED_CORE = ("endings",)` lets a core import exactly one pure standard-library
file with no I/O, because the record every module tells an ending with is the shared base, not a second module of its
own kind; the contract's own test proves a core may import `endings.core` and still not `endings`' bindings or any other
module. Support's
`Kind.says` stays a callable port; the engine's composition root (`support/catalog.py`) builds it from the catalogue, so
support core keeps its shape. The shared shape is a **new type both use**: support's kind-with-a-sentence is not
extended, because a signal's sentence and a step's ending are two facts with one catalogue and one renderer, not one
object. A product composes it in its own composition root: its catalogue file, its adapters, the conformance suite.

How a product reports failures today: `factory_runtime.temporal.get_run_failure` gives one line of a closed run's
Temporal failure. That line stays what it is (a diagnostic for a developer); a product that wants the record gives an
`Ending` from its own failure the way the engine's workflow does below. No binding is written now (modules.md §4: a
second binding only when something needs it).

### The record

```
Ending
  kind      which ending, set by code where it happens, from what that code holds; never from words
  cls       the existing class (causes.py: world, budget, contract, change), or "" for an ending that is no failure
  names     the declared names the sentence needs (step, check, file, flow, from, to…), plain strings code holds
  said      the source's own words, redacted (the home folder written `~`) and bounded, with `by`: who said them
            (agent, command, person, …)
  evidence  the NAME of a kept file of the step attempt holding the whole of it (a link on a face, never a path)
  also      the other facts of the same end, each a full Ending without its own `also` (a step can fail to commit
            and to make a file)
```

Only `endings.py` (the record's shape and codec) and `endingsources.py` (the adapters) construct an `Ending`; the guard
(#41) refuses any other. A record crosses a workflow boundary (an activity failure's `details`, `StepResult.ending`,
`FlowStepInput.ending`) as `endings.plain(e, quote=False)`: kind, class, names, evidence and `also`, never the quote, so
history holds no unbounded words; the activity that writes the run log gives it its quote back from the kept evidence
(`endingsources.requote`, below).

Not stored, derived each time by the reader from state: what happened next (a later attempt of the step, the run held or
waiting, the run ended), and what the person can do (`runlog.resumable`, the run's hold, the actions of `engine/api.py`).

**Stored shape, no new store version.** `stores.py` never migrates: a changed schema is `runs.v6.db`, and
`factory engine upgrade` deletes `runs.v5.db` with every run in it, which would break "rows written before still
display". The record is therefore encoded in the two TEXT columns that already hold the free text, `outputs.note` and
`runs.says`: a JSON object whose first key is `"ending"` (the format's version). A value that is not that object is a
row written before: it reads as `ending.legacy` with its text as the quote, labelled "as recorded" and counted. The
column names stay (SQLite cannot rename for free; a comment at `SCHEMA` says what they hold). Only `endings.encode` and
`endings.decode` know the envelope, and only `runlog.py` calls them (`tests/test_one_reader.py`). An older build still
finishing a run pinned to v5 reads the new envelope as text: it shows JSON for those rows until it upgrades, and breaks
nothing.

### The catalogue

One TOML file is the data (like `support.toml`), the project adds its own beside it. Sentence holes are `{name}`; two
holes are always available, `{whose}` (from the class) and `{step}` where the kind declares it.

```
[class.world]    whose = "something outside the change"
[source.agent]   label = "The agent's last words"   evidence = "Open the agent's whole output"
[tone.stopped]   mark = "▲"  word = "Stopped"
[next.again_running]  says = "Started again at {at}; it is running."
[[kind]] id = "agent.exited"  source = "agent"  classes = ["world"]  names = ["step"]  quotes = true  tone = "stopped"
         says = "{step} stopped by {whose}."
```

What else an entry may declare, each for a fact the record already holds:

- `optional = ["check"]` with `says_without`: the sentence used when an optional name is empty. A check's plain words
  come only from a declared name; with none, "At Review bar, its check was not met." is said, never the step's name twice.
- `times = ["from", "to"]`: names that hold an instant (ISO, UTC, as the run log stores times); `told` says each through
  the face's `when`, with the day when it is not today, as it says `next.at`.
- `tone`: one of `[tone.*]` (`stopped`, `failed`, `cut`, `note`), whose mark and word every face shows beside the
  sentence, so no state is told by colour alone and no face invents a mark.

The factory's `endings.toml` ships every kind below. A project's own file, in the SDLC folder its config names
(`cfg.sdlc.dir`), adds kinds (an id not taken, the same fields) and may reword a factory kind (`says`, `says_without`
and `sample` only; its source, classes, names and tone stay the factory's, or the loader raises `CatalogueError`). The
loader `endingsources.catalogue(root)` takes only the project's root and finds that folder itself, so the reader,
`/design`, the `endings` read and `factory sdlc check` load the same table through one call. A project file that does
not parse or does not load is named by `factory sdlc check`; the reader, meanwhile, says so once in the engine's log and
uses the factory's table alone, so no face breaks. A kind a project adds is data and gets its sample on `/design` like
the factory's. A sentence is built only from `names`, the class' `whose` and the catalogue: never from the source's
words.

**Changed from every face (rule 12).** The project's file is a settings kind, `endings` (#46): the Desk, the API and
the CLI change it through `settings.change`, which checks the new table with the same loader, shows the reworded
sentence rendered from its sample as the preview, and opens a PR as a flow run, as `ci-settings` and `flow-change` do
for their files. The `endings` read names it with `settings=`, so `engine/tests/test_every_face.py` holds it. The
factory's shipped file changes by a pull request to the factory, as any code does; a project rewords a factory sentence
in its own file.

### The kinds in the real record

The 90 steps of 20 to 27 Dec that `runs.v5.db` holds as failed or interrupted today (97 when the ask was written; the
fixture freezes the rows it is built from, #40) fall into these shapes. "Today" is the recorded text; the sentence is
what the catalogue says for the record the adapter would have set. The factory's blocks declare no name on their
commands today (`review-bar.toml` has `run = ["factory step bar"]`), so the check rows read the `says_without` sentence;
where a flow declares the action's name, it is said in quotes ("At Review bar, the check “the review's findings are
within the bar” was not met.").

| Kind | Today | Sentence (the source's words quoted below it) | Rows |
|---|---|---|---|
| `check.failed` | `` `factory step bar` failed (exit 1): factory step bar: 2 findings … `` | At Review bar, its check was not met. What the command said: "2 findings at the review's bar (blocking, major)…" | most, in the 20+12+10+7+… rows of a script step's check |
| `check.unavailable` | `` `factory look …` failed (exit 75): factory look: the app exited (1) before it answered `` | At Look again, its check could not run: something outside the change kept it from its work. What the command said: "the app exited (1) before it answered" | 3 |
| `check.stopped` | `` `factory pr checks …` failed (exit -15) `` | At Checks, its check was stopped from outside. | 2 |
| `step.missing_file` | `did not make build.md` | Build did not leave build.md, which it must make. | 9 |
| `agent.exited` | `AgentFailed: the agent exited with 1; output /Users/…` | Build stopped by something outside the change. The agent's last words: "You've hit your weekly limit · resets Dec 29 at 11am (Asia/Jerusalem)" | 4 |
| `agent.over_budget` | `AgentOverBudget: the agent ran past its 15-minute budget and was stopped; what it did is in /Users/…` | Report used up the time you allowed (15 minutes) and was stopped. | 3 |
| `agent.refused` | `the agent was refused 1 command it needed, so the step cannot have done its work; to allow them add …` | Docs was refused commands it needed, so it could not do its work. Client's words: the refused commands | 1 |
| `agent.changed_rules` | `the step changed the project's rules, which no step may: .factory.toml` | Build changed the project's rules, which no step may. Files: .factory.toml | 1 |
| `engine.silent` | `activity Heartbeat timeout` | Build went silent: the engine heard nothing from it, so it was taken as lost. | 3 |
| `engine.slept` (interrupted) | no class, an empty or Temporal note | The machine slept from 02:10 to 07:40 while Build ran, so it was cut short (times in the face's own time, with the day when it is not today). | in the 22 with no class |
| `engine.between_steps` | `no step failed: the engine failed the run between steps` | The engine stopped the run between steps; no step is at fault. | 1 |
| `engine.out_of_time` | `Not enough time to schedule next retry before activity ScheduleToClose timeout` | Build could not be tried again in the time it had. | seen in the run notes |
| `ending.legacy` | any row written before this change | Build failed; this was recorded in the old format, as it was written. As recorded: "…" (redacted, the home folder as `~`, bounded) | every old row |

A row for each remaining kind (`script.reported`, `human.changes`, `human.rejected`, `person.noted`, `handover.said`,
`flow.inner`, `run.stopped`, `support.not_done`, the signal kinds, `ending.fallback`) is in `endings.toml` with its
sample and appears on `/design`. So are the kinds for the places that end a step or run badly which today write their own
words (the table "Every place that ends badly", below): `agent.missing`, `step.no_worktree`, `step.unprepared`,
`flow.refused`, `check.cost_cap`, `run.cost_cap` and `run.unfiled`.

### The adapters (point 3)

Each adapter is `Source[Fact]`: `ending(fact) -> Ending` and `requote(ending, kept_text, lines) -> Quote | None` (its
words back from the kept evidence, after a record crossed Temporal without them), declares `id` and `kinds`, never
raises, takes its own typed fact that the caller builds from what it holds. Every fact that carries words has a
required `lines`, with no default: the caller passes the project's `[logs] excerpt_lines` (`cfg.logs.excerpt_lines`;
the engine's `wcfg.logs_excerpt_lines`), so the bound has one owner. Every adapter is in `SOURCES` and passes the suite.

| Source | Fact (set by code at the failure) | Kinds | The source's words |
|---|---|---|---|
| agent | `AgentFact(step, how, lines, last_words, stated, minutes, listed, client, evidence)`; `how` is one of exited, signalled, over_budget, no_result, refused, changed_rules, missing, set by `activities/agent.py` where each is raised or returned | `agent.*` | `AgentResult.last_words` (what the client's final `result` event says; its `api_error` text when the text is empty), read per format in `agentresult.py`; the refused commands; the changed files |
| script | `ScriptFact(step, word, cls, lines, line, evidence)` | `script.reported` | the output line `flow.cause_line` names |
| check | `CheckFact(step, check, code, cls, lines, line, evidence)`; `check` is the action's declared `name`, or "" when it has none (never the step's name, never the command) | `check.failed`, `check.timed_out`, `check.stopped`, `check.unavailable` (`causes.stopped`, `causes.TIMED_OUT`, `causes.TEMPFAIL` pick the kind); `check.cost_cap` (the agent step's check loop; the sends-back bound ends as `check.failed`, build departure (f)) | the same line, or the check's `why` |
| step | `StepFact(step, how, cls, lines, files, said, evidence)`; `how` is missing_file, unprepared or no_worktree | `step.*` | the setup's output for `unprepared` |
| human | `HumanFact(step, outcome, lines, note)` | `human.changes`, `human.rejected`, `person.noted` | the person's own note |
| flow | `InnerFact(step, flow, inner: Ending)`, `RunFact(how, who, lines, said, also)` | `flow.inner` with `also=(inner,)`, `flow.refused`, `handover.said`, `run.stopped`, `run.cost_cap`, `run.unfiled` | the inner run's own record, carried up; a handover's line; why a run was stopped; the tasks that could not be filed |
| engine | `EngineFact(step, how, permanent, since, until)`; `how` from the typed Temporal failure (`TimeoutError.type`, `ApplicationError.type`), `permanent` from `non_retryable`, `since` and `until` from `sleeps` | `engine.*`, else `ending.fallback` with the step named | none: what the engine knows is in `names` |
| operator | `OperatorFact(operation, says, lines)` | `support.not_done` | what the operator says |

`ending.legacy` and `ending.fallback` are set by the core (`endings.legacy`, `Catalogue.sentence`), not by an adapter;
their entries say so (`by = "core"`), and the catalogue test reads that field instead of a list in the test.

The step's end composes them: `flow._close_outputs` builds the primary ending by the precedence the code has today
(the script's check, then the missing file, then the commit) and puts the rest in `also`; the session note
(`agentsession.how`) rides in `names["session"]` and is shown in the folded detail, not in the sentence.

### Every place that ends badly

Each place that fails or interrupts a step or a run today, and the record it gives instead of its own words. With
`runlog.end` refusing a failed step without a record, none may be left out; test 20 and the real-step rows drive each.

| Place today | Writes today | Record (adapter, kind) | Built where |
|---|---|---|---|
| Agent activity raises: exit, signal, budget (`activities/agent.py`) | `str(e.cause)[:500]` | agent: `agent.exited`, `agent.signalled`, `agent.over_budget` | the activity, carried in `details` |
| `WorktreeMissing`, `AgentMissing` (`agent.py:55, 92, 209, 221`) | the same | step: `step.no_worktree`; agent: `agent.missing` (class `contract`, non-retryable) | the activity, carried in `details` |
| A session that is not ok (`workflows/flow.py:464`, `session.message, session.cause`) | the session's message | agent: `agent.no_result`, `agent.refused`, `agent.changed_rules` | the activity, in `StepResult.ending` |
| The check loop's cost cap and sends-back bound (`:480`, `:491`) | `"{why}\n(the run's cost cap is reached)"` | check: `check.cost_cap` (class `budget`; the sends-back bound records `check.failed`, build departure (f)), the check's `why` quoted | `flow_check`, in `FlowCheck.ending` |
| A lost script step (`:294`) | `str(e.cause)[:500]` | engine: `engine.silent`, or `engine.slept` when the machine's record says it slept | the workflow from the failure's type; `flow_end` turns silent into slept from `sleeps` |
| The prepare failure (`:398`, `_unprepared`; `PrepareFailed`, `PrepareCrashed` in `activities/repo.py`) | `prepared.message` or the error text | step: `step.unprepared` (`contract` when non-retryable, else `world`), the setup's output quoted | `repo.py`, carried in `details` / `StepResult.ending` |
| Any other step activity failure with no record | — | engine: `ending.fallback` with the step named, class `contract` when non-retryable, else `world` | the workflow (`ending_of`) |
| `_fail` into `flow_close` (`:265`, `:330`), no step at fault | the problem text | engine: `engine.between_steps` | the workflow; read back by `runlog.why` from state |
| `FlowRefused` (`activities/flows.py`) | its message | flow: `flow.refused` | the activity, carried in `details` |
| The run's cost cap at the run level, a stop | `finish(says=…)` | flow: `run.cost_cap`, `run.stopped` | `flow.finish` |
| `_file_kept`'s filing failure (`sfactory/flow.py:764`) | appended to the run's `says` | flow: `run.unfiled`, carried as an `also` of the run's ending | `flow.finish` |

A guard test (#20's file) reads `engine/engine/activities` and fails on an `ApplicationError(...)` raised with no
`details=`, so a new raise cannot fall back unseen.

### Writers and the one reader

`runlog.end(run_id, result, …, cause, ending)`: a step ending `failed` or `interrupted` must bring an `Ending`
(`RunLogError` otherwise), and the step row and the record are written in one transaction. `runlog.add_ending(run_id,
seq, ending)` is the second public writer, for words kept after the step ended (a person's note at an answer, a
handover's line). `output_end` no longer accepts `note`. `finish(run_id, result, says=Ending|None)` stores the run's.
`cause` stays the class word (and a block's reported word): routing is unchanged. The class has one owner per end:
`runlog.end` refuses a `cause` whose class (`causes.class_of`) differs from a record's non-empty `cls`, so the two can
never disagree (test 11).

The reader is `runlog.why(run, seq=None) -> endings.Told`. Its parts:

- the sentence, from the catalogue entry, names, and the class' `whose`;
- what happened next, derived: a later attempt of the step (open: "Started again at 17:28; it is running."; ended ok;
  ended failed again), else the run held or waiting (`wait_of`, `holds_words`), else the run ended (resumable, or
  "start a new run");
- what the person can do, worked out from **this step** and what came next, never from the run alone:
  `flow-resume` only on the step where the run stopped and only where `runlog.resumable`, drawn as the same button task
  788 places ("Resume from this step"; "Resume the run" for an ending at the run level, such as `engine.between_steps`);
  the answer action `wait_of` names when the run is held waiting for this person; "Start a new run." (`[you] ended`)
  when the run ended and cannot be resumed; "Nothing for you to do." only when what came next is a later attempt that is
  running or passed, or a hold no person answers. An earlier step whose later attempt passed offers nothing. The words of
  every action come from the catalogue's `[do.*]`; the reader hands only the action and its fields;
- the quote, labelled by its source (`told.by`), its first line shown and the rest folded on a face; the evidence name
  and its source's link label for the kept-file link.

`runlog.endings_of(run_ids)` is the batch form (the ruler reads a window), `runlog.words_of(run)` gives only a person's
words (what `approval_notes`, `_reasons` and `streak` use). The rules that keep it true:

- **The sentence is built only from facts code holds**, never from parsing the source's words.
- **Nothing decides behaviour from the sentence or the quote.** Routing stays on the class. The repeated-failure keys:
  a step's `_failed_again` is untouched (it keys on `failure_cause`'s text, as now); a run's `flow.run_cause` becomes
  `cause_key(class, said text, facts={"kind": …, **names})`: the same normalised-words identity as today plus the kind
  and the names, so two runs fail "the same way" exactly when they did before and a typed difference also separates
  them. It compares for equality; it never reads meaning.
- **A failure with no entry** is `ending.fallback`: "{step} ended badly, and how was not recorded.", with the quote,
  counted by kind.

### The measure

`runlog.ending_measure(project, since)` counts ended failed or interrupted steps: with a record, complete (the kind is
in the catalogue, its class allowed, every name present, a quote where the kind says one is due), fallback by kind,
legacy. It is the `ending-measure` read of the one table (the CLI's `factory engine get ending-measure`, the API) and a
figure on the overview (rule 12). Its window is the overview's own (`days`, the history the record keeps:
`retention_days`), so `since` is never a chosen number. The figure states its finding as a line, naming each fallback
by its step and the kind's sample sentence, never a kind id ("9 of 12 steps that ended badly had a complete record; 1
fell back (Build: the agent exited); 2 were from before"), and says "No step ended badly in the window." when the count
is 0, never "0%".

### The faces

One UI part, `ui.detail.ending(told)`, reading only `Told`:

1. the mark and word of `told.tone` (from `[tone.*]`, never colour alone) and the sentence;
2. the source's label and the first line of its words (`told.quote_head`), shown, so the fact a person needs (the weekly
   limit) is read without opening anything;
3. `told.also`, one line each, headed "Also:";
4. what happened next and what to do, with each action's button beside it;
5. the rest of the quote in a `details` fold headed by `told.by` (a command's output is never headed "The agent's last
   words"); no fold when the quote is one line long, since it is already shown;
6. the evidence link, labelled by its source (`told.evidence_label`).

The run page, the overview's problem row, the task page's step rows, the inbox and the report's `states` use it; the
CLI prints `told.text()`. Where a row already shows the step's status (the run page's and task page's step rows), the
row's pill is drawn from the same `told.tone`, so the row and the callout never give two verdicts. `/design` draws it for
every catalogue entry from its `sample`. Phone width: it is one column of text blocks; long words wrap
(`overflow-wrap`).

### Transport through Temporal

An activity raises `ApplicationError(message, type=…, details=[endings.plain(e, quote=False)])`; the message stays a
developer's line. No quote travels through Temporal: history holds kind, class, names, the evidence name and `also`,
each bounded by construction, and `flow_end`, the activity that writes the run log, gives the record its quote back
with `endingsources.requote` from the kept evidence file, bounded by `excerpt_lines`. The workflow reads
`e.cause.details` when the cause is an `ApplicationError` with an ending, and otherwise builds the engine's own ending
with `EngineSource` from the failure's **type** (a heartbeat timeout is `TimeoutError.type == TimeoutType.HEARTBEAT` →
`engine.silent`; a schedule-to-close timeout → `engine.out_of_time`; anything else at a step → `ending.fallback` with the
step named, class `contract` when `non_retryable`, else `world`), never from its text. `engine.between_steps` is only
the run-level path (`_fail`).

`FlowStepInput.ending` is added beside `problem`; the workflow change is behind `workflow.patched("ending-record")`.
`workflow.patched` protects commands on replay, not payloads already scheduled: a `flow_end` or `flow_close` scheduled or
retrying across the deploy still carries `problem`. So `problem: str = ""` stays one release as a deprecated field: the
old branch of the patch keeps sending it, and `flow_end` and `flow_close` use `ending` when it is set, else
`endings.legacy(problem, …)` when `problem` is (and `flow_close` decides "failed outside a step" on either). It is
removed in a later change once no open execution can hold it. A history recorded on today's code with a failed step
(#48) replays under the new workflow, and test 20 runs both activities with an old-shape input.

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Store | Envelope in the two existing TEXT columns, no `runs.v6` | A new version deletes v5's history; the ask requires old rows to display |
| Where the core lives | One stdlib file in the plugin plus a checked copy as the runtime's `endings` core | The plugin is stdlib-only and installed without the runtime; a product installs the runtime without the plugin; modules cannot import each other, so the base is the one allowed exception |
| Support's sentences | Catalogue entries; `Kind.says` stays a port the engine fills | Support's core keeps its shape; the sentence has one owner |
| Class | Unchanged, still decides routing | The ask keeps it; `cause` is routing, `cls` is the record's copy of the same fact set at the same place, and `runlog.end` refuses the pair when they differ |
| Bound of the quote | The project's `[logs] excerpt_lines` through `excerpt.excerpt`, a required field of every fact | An existing setting for exactly this; no new number and no default beside it |
| Quote through Temporal | Never: the record crosses without it, `flow_end` gives it back from the kept evidence | Line counts do not bound one long line; history stays small without a chosen byte limit |
| Redaction | `evidence.redact`'s patterns, owned by the core | The quote is the new place a credential could land |
| Old rows | `ending.legacy`, text as recorded, counted, never parsed | Parsing words is what the ask forbids |
| Project kinds | `<sdlc dir>/endings.toml`, a settings kind `endings` changed from every face through `settings.change` (a flow run that opens a PR) | The project's rules folder holds its own data like blocks; rule 12 wants every config changed from the Desk, the API and the CLI, as `ci-settings` and `flow-change` change theirs |
| Agent steps | No new agent step; every part is code | Judgment is not needed to say what happened (`principles.code-over-agent`) |

### Code Examples

```python
# plugins/factory/sfactory/endings.py
"""The record of an ending and the sentence a person reads for it. Standard library only, no I/O: `plugins/factory`
is stdlib only and a product installs the runtime without the plugin, so this file is also the runtime's
`factory_runtime/endings/core/model.py`, byte for byte (tests/test_endings.py holds them equal).

An `Ending` is set by code where something ends, from what that code holds: its kind is never worked out from words.
The catalogue (endings.toml, and a project's) says each kind's sentence; `told` builds what a face shows. The source's
own words ride beside, quoted and labelled, and nothing is decided from them."""

from __future__ import annotations

import json
import re
import string
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol, TypeVar

ENVELOPE = "ending"  # the first key of an encoded record: its format's version
VERSION = 1
LEGACY = "ending.legacy"  # a row written before the record: its text, as recorded
FALLBACK = "ending.fallback"  # a kind the catalogue does not hold
HIDDEN = "[redacted]"
REWORDABLE = ("says", "says_without", "sample", "sample_said")  # what a project's file may change of a factory kind
CALM = ("again_running", "again_passed", "held_by_system")  # what came next when the person has nothing to do


class CatalogueError(ValueError):
    """A catalogue that cannot be used: a duplicate id, a hole its entry does not declare, an unknown class or tone."""


@dataclass(frozen=True)
class Quote:
    """The source's own words: verbatim, redacted and bounded, and who said them (a `[source.*]` of the catalogue)."""

    text: str
    by: str

    @classmethod
    def of(cls, text: str, by: str, shorten: Callable[[str], str], home: str = "") -> Quote | None:
        said = shorten(redact(text.strip(), home)).strip()
        return cls(said, by) if said else None


@dataclass(frozen=True)
class Ending:
    kind: str
    cls: str = ""
    names: Mapping[str, str] = field(default_factory=dict)
    said: Quote | None = None
    evidence: str = ""
    also: tuple[Ending, ...] = ()

    def facts(self) -> dict[str, str]:
        """What two endings are compared by besides their words: the kind and the names, as they are."""
        return {"kind": self.kind, **{f"name {k}": v for k, v in sorted(self.names.items())}}


_SECRETS = (
    re.compile(r"\b[a-z]+_pat_\w{10,}"),
    re.compile(r"gh[pousr]_\w+"),
    re.compile(r"sk-[\w-]{16,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"(?<=\bBearer )\S+", re.I),
    re.compile(r"(?<=\bBasic )[\w+/=.-]+", re.I),
    re.compile(r"(?<=://)[^/\s:@]+:[^/\s@]+(?=@)"),
)
_NAMED = re.compile(r"""(["']?[\w.-]*(?:token|secret|passw(?:or)?d|pwd|apikey|(?:\b|_|-)key)["']?"""
                    r"""\s*[=:]\s*["']?)([^\s"',;}]+)""", re.I)


def redact(text: str, home: str = "") -> str:
    """The text with what looks like a credential taken out, and the home folder (`home`, given by the caller: this
    file does no I/O) written `~`."""
    if home:
        text = text.replace(home.rstrip("/") + "/", "~/")
    for pattern in _SECRETS:
        text = pattern.sub(HIDDEN, text)
    return _NAMED.sub(lambda m: m.group(1) + HIDDEN, text)


def plain(e: Ending, quote: bool = True) -> dict[str, Any]:
    """The record as plain data: the codec's and Temporal's (`quote=False`: what crosses a workflow boundary)."""
    said = None if e.said is None or not quote else {"text": e.said.text, "by": e.said.by}
    return {"kind": e.kind, "cls": e.cls, "names": dict(e.names), "said": said, "evidence": e.evidence,
            "also": [plain(a, quote) for a in e.also]}


def of_plain(data: Mapping[str, Any]) -> Ending:
    said = data.get("said")
    return Ending(str(data["kind"]), str(data.get("cls", "")), {str(k): str(v) for k, v in data.get("names", {}).items()},
                  Quote(str(said["text"]), str(said["by"])) if isinstance(said, dict) else None,
                  str(data.get("evidence", "")), tuple(of_plain(a) for a in data.get("also", ())))


def encode(e: Ending) -> str:
    """The text the run log keeps in the column that held free text."""
    return json.dumps({ENVELOPE: VERSION, **plain(e)}, ensure_ascii=False)


def decode(text: str) -> Ending | None:
    """The record in a stored value; None when it is not one (a row written before the record)."""
    try:
        data = json.loads(text)
        return of_plain(data) if isinstance(data, dict) and data.get(ENVELOPE) == VERSION else None
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def legacy(text: str, cls: str, names: Mapping[str, str], shorten: Callable[[str], str], home: str = "") -> Ending:
    """A row written before the record: its text, as recorded, redacted and bounded like any quote, and never read."""
    return Ending(LEGACY, cls, names, Quote.of(text, "recorded", shorten, home))


@dataclass(frozen=True)
class Entry:
    id: str
    says: str
    source: str
    classes: tuple[str, ...]
    names: tuple[str, ...]
    optional: tuple[str, ...]
    says_without: str
    times: tuple[str, ...]
    tone: str
    quotes: bool
    by: str  # "core" for the kinds the core sets (legacy, fallback); "" for an adapter's
    sample: Mapping[str, str]
    sample_said: str


@dataclass(frozen=True)
class Next:
    """What happened after the ending, as the run log shows it (the reader derives it): a catalogue `[next.*]` id."""

    state: str
    at: str = ""
    what: str = ""
    result: str = ""


@dataclass(frozen=True)
class Do:
    """What a person can do: an action of the one table (engine/api.py) and its fields. Its words are the catalogue's
    `[do.<key>]`; `key` is the action, or the action and a variant (`flow-resume.run`)."""

    key: str
    action: str
    fields: Mapping[str, str]


@dataclass(frozen=True)
class Told:
    """What a face shows for one ending. The same value on every face; `text()` is the terminal's."""

    kind: str
    tone: str
    mark: str
    word: str
    sentence: str
    next: str
    you: str
    can_do: tuple[tuple[Do, str], ...]
    quote_head: str
    quote: str
    by: str
    evidence: str
    evidence_label: str
    also: tuple[str, ...]
    complete: bool
    fell_back: bool

    def as_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "tone": self.tone, "mark": self.mark, "word": self.word, "sentence": self.sentence,
                "next": self.next, "you": self.you,
                "can_do": [{"action": d.action, "fields": dict(d.fields), "says": says} for d, says in self.can_do],
                "quote_head": self.quote_head, "quote": self.quote, "by": self.by, "evidence": self.evidence,
                "evidence_label": self.evidence_label, "also": list(self.also), "complete": self.complete,
                "fell_back": self.fell_back}

    def text(self) -> str:
        """The part's order: the mark and the sentence, the source's words, the also lines, then what next."""
        lines = [f"{self.mark} {self.word}: {self.sentence}".strip()]
        lines += [f"{self.by}: “{self.quote}”"] if self.quote else []
        lines += [f"Also: {a}" for a in self.also]
        lines += [" ".join(x for x in (self.next, self.you) if x)]
        return "\n".join(line for line in lines if line)


class Catalogue:
    """The sentences: the factory's table and a project's beside it (which may add kinds and reword a factory kind's
    sentence). Loaded from parsed TOML by the caller."""

    def __init__(self, tables: Iterable[Mapping[str, Any]]) -> None:
        self.whose: dict[str, str] = {}
        self.source: dict[str, tuple[str, str]] = {}  # id → (its label, its evidence link's label)
        self.tone: dict[str, tuple[str, str]] = {}  # id → (mark, word)
        self.next: dict[str, str] = {}
        self.result: dict[str, str] = {}
        self.do: dict[str, str] = {}
        self.you: dict[str, str] = {}
        self.entries: dict[str, Entry] = {}
        for depth, table in enumerate(tables):
            self.whose.update({k: str(v["whose"]) for k, v in table.get("class", {}).items()})
            self.source.update({k: (str(v["label"]), str(v.get("evidence", ""))) for k, v in table.get("source", {}).items()})
            self.tone.update({k: (str(v["mark"]), str(v["word"])) for k, v in table.get("tone", {}).items()})
            self.next.update({k: str(v["says"]) for k, v in table.get("next", {}).items()})
            self.result.update({k: str(v) for k, v in table.get("result", {}).items()})
            self.do.update({k: str(v["says"]) for k, v in table.get("do", {}).items()})
            self.you.update({k: str(v) for k, v in table.get("you", {}).items()})
            seen: set[str] = set()
            for raw in table.get("kind", ()):
                if str(raw["id"]) in seen:
                    raise CatalogueError(f"kind `{raw['id']}` is declared twice in one file")
                seen.add(str(raw["id"]))
                self._add(raw, reword=depth > 0 and str(raw["id"]) in self.entries)

    def _add(self, raw: Mapping[str, Any], reword: bool) -> None:
        if reword:  # a project's own words for a factory kind: only the words change
            if extra := set(raw) - {"id", *REWORDABLE}:
                raise CatalogueError(f"kind `{raw['id']}` is the factory's: a project may change only "
                                     f"{', '.join(REWORDABLE)}, not {sorted(extra)}")
            raw = {**self._raw(self.entries[str(raw["id"])]), **raw}
        entry = Entry(str(raw["id"]), str(raw["says"]), str(raw["source"]), tuple(raw.get("classes", ())),
                      tuple(raw.get("names", ())), tuple(raw.get("optional", ())), str(raw.get("says_without", "")),
                      tuple(raw.get("times", ())), str(raw.get("tone", "")), bool(raw.get("quotes", False)),
                      str(raw.get("by", "")), {str(k): str(v) for k, v in raw.get("sample", {}).items()},
                      str(raw.get("sample_said", "")))
        declared = {*entry.names, *entry.optional, "whose"}
        for words in filter(None, (entry.says, entry.says_without)):
            holes = {name for _, name, _, _ in string.Formatter().parse(words) if name}
            if unknown := holes - declared:
                raise CatalogueError(f"kind `{entry.id}`: its sentence uses {sorted(unknown)} that it does not declare")
            if "whose" in holes and not entry.classes:
                raise CatalogueError(f"kind `{entry.id}`: `{{whose}}` needs a class the kind declares")
        if entry.optional and not entry.says_without:
            raise CatalogueError(f"kind `{entry.id}`: optional names need `says_without`")
        if unknown := set(entry.classes) - set(self.whose):
            raise CatalogueError(f"kind `{entry.id}`: unknown classes {sorted(unknown)}")
        if entry.tone not in self.tone:
            raise CatalogueError(f"kind `{entry.id}`: unknown tone `{entry.tone}`")
        self.entries[entry.id] = entry

    @staticmethod
    def _raw(entry: Entry) -> dict[str, Any]:
        return {"id": entry.id, "says": entry.says, "source": entry.source, "classes": list(entry.classes),
                "names": list(entry.names), "optional": list(entry.optional), "says_without": entry.says_without,
                "times": list(entry.times), "tone": entry.tone, "quotes": entry.quotes, "by": entry.by,
                "sample": dict(entry.sample), "sample_said": entry.sample_said}

    def sentence(self, e: Ending, when: Callable[[str], str] = str) -> tuple[str, bool, bool]:
        """(the sentence, the kind was not in the catalogue, the record is complete). `when` says an instant as the
        face does, with its day when it is not today."""
        entry = self.entries.get(e.kind)
        if entry is None:
            return self.entries[FALLBACK].says.format(step=e.names.get("step", "A step")), True, False
        names = {**{n: "" for n in (*entry.names, *entry.optional)}, **e.names}
        names.update({t: when(names[t]) for t in entry.times if names.get(t)})
        words = entry.says_without if any(not names[o] for o in entry.optional) else entry.says
        if e.kind == LEGACY:
            names["result"] = self.result.get(names.get("result", ""), names.get("result", ""))
        complete = (set(entry.names) <= {k for k, v in e.names.items() if v} and (not entry.classes or e.cls in entry.classes)
                    and (e.said is not None or not entry.quotes))
        return words.format(whose=self.whose.get(e.cls, ""), **names), False, complete

    def told(self, e: Ending, nxt: Next | None = None, can_do: Iterable[Do] = (),
             when: Callable[[str], str] = str) -> Told:
        """Everything a face shows for `e`; `when` says a time as the face does."""
        words, fell_back, complete = self.sentence(e, when)
        entry = self.entries.get(e.kind) or self.entries[FALLBACK]
        mark, word = self.tone[entry.tone]
        later = ""
        if nxt is not None and nxt.state in self.next:
            later = self.next[nxt.state].format(at=when(nxt.at), what=nxt.what,
                                                result=self.result.get(nxt.result, nxt.result))
        doing = tuple((d, self.do[d.key]) for d in can_do)
        state = nxt.state if nxt is not None else ""
        you = (self.you["can"] + " " + "; ".join(says for _, says in doing) if doing else
               self.you["nothing"] if state in CALM else self.you["ended"] if state == "ended" else "")
        quote = e.said.text if e.said else ""
        by, link = self.source.get(e.said.by, (e.said.by, "")) if e.said else ("", "")
        if e.evidence and not link:
            link = self.source.get(entry.source, ("", ""))[1]
        return Told(e.kind, entry.tone, mark, word, words, later, you, doing, quote.splitlines()[0] if quote else "",
                    quote, by, e.evidence, link, tuple(self.sentence(a, when)[0] for a in e.also), complete, fell_back)


F = TypeVar("F", contravariant=True)


class Source(Protocol[F]):
    """One kind of source of an ending. It takes the typed fact its caller holds where the ending happens, returns the
    record, and never raises. It reads the source's words only to quote them; `requote` gives a record that crossed a
    workflow boundary without its quote its words back from the kept evidence."""

    id: str
    kinds: tuple[str, ...]

    def ending(self, fact: F) -> Ending: ...

    def requote(self, e: Ending, kept: str, lines: int) -> Quote | None: ...
```

```toml
# plugins/factory/sfactory/endings.toml
# The factory's catalogue of sentences: the one list. A project adds its own kinds, or rewords a factory kind's
# sentence, in its SDLC folder's endings.toml (the `endings` settings kind). A sentence is built from the kind's names
# and the class' `whose` only; the source's words are quoted beside it.

[class.world]
whose = "something outside the change"
[class.budget]
whose = "the limit you set"
[class.contract]
whose = "how the step is set up"
[class.change]
whose = "the change itself"

[source.agent]
label = "The agent's last words"
evidence = "Open the agent's whole output"
[source.command]
label = "What the command said"
evidence = "Open the whole output"
[source.client]
label = "What the agent's client reported"
evidence = "Open the agent's whole output"
[source.person]
label = "Your words"
[source.operator]
label = "What the operation said"
[source.recorded]
label = "As recorded"
[source.signal]
label = "What the signal carried"
[source.engine]
label = "What the engine knows"

[tone.stopped]
mark = "▲"
word = "Stopped"
[tone.failed]
mark = "✕"
word = "Failed"
[tone.unmet]
mark = "✕"
word = "Not met"
[tone.cut]
mark = "◐"
word = "Cut short"
[tone.note]
mark = "●"
word = "Noted"

[you]
nothing = "Nothing for you to do."
can = "You can:"
ended = "Start a new run of the flow if it is still wanted."

[result]
failed = "failed"
interrupted = "was cut short"
stopped = "was stopped"
refused = "was refused"

[next.again_running]
says = "Started again at {at}; it is running."
[next.again_passed]
says = "Tried again at {at} and it passed."
[next.again_failed]
says = "Tried again at {at} and it ended badly again."
[next.held_person]
says = "The run waits for you: {what}."
[next.held_by_system]
says = "The run is held: {what}."
[next.resumable]
says = "The run stopped here."
[next.ended]
says = "The run {result}."

[do.flow-resume]
says = "Resume from this step"
[do."flow-resume.run"]
says = "Resume the run"
[do.answer]
says = "Answer"
[do.flow-run]
says = "Start a new run"

[[kind]]
id = "agent.exited"
source = "agent"
classes = ["world"]
names = ["step"]
tone = "stopped"
quotes = true
says = "{step} stopped by {whose}."
sample = { step = "Build" }
sample_said = "You've hit your weekly limit · resets Dec 29 at 11am (Asia/Jerusalem)"

[[kind]]
id = "agent.signalled"
source = "agent"
classes = ["world"]
names = ["step"]
tone = "stopped"
says = "{step} was stopped before it finished, by {whose}."
sample = { step = "Build" }

[[kind]]
id = "agent.over_budget"
source = "agent"
classes = ["budget"]
names = ["step", "minutes"]
tone = "stopped"
says = "{step} used up the time you allowed ({minutes} minutes) and was stopped."
sample = { step = "Report", minutes = "15" }

[[kind]]
id = "agent.no_result"
source = "agent"
classes = ["contract"]
names = ["step"]
tone = "failed"
says = "{step} ended without saying whether it was done."
sample = { step = "Design" }

[[kind]]
id = "agent.refused"
source = "client"
classes = ["contract"]
names = ["step"]
tone = "failed"
quotes = true
says = "{step} was refused commands it needed, so it could not do its work."
sample = { step = "Docs" }
sample_said = "Bash(export FACTORY_RUN=1 *)"

[[kind]]
id = "agent.changed_rules"
source = "client"
classes = ["change"]
names = ["step"]
tone = "failed"
quotes = true
says = "{step} changed the project's rules, which no step may."
sample = { step = "Build" }
sample_said = ".factory.toml"

[[kind]]
id = "agent.missing"
source = "engine"
classes = ["contract"]
names = ["step", "client"]
tone = "failed"
says = "{step} could not start: the agent's program {client} is not on this machine."
sample = { step = "Build", client = "codex" }

[[kind]]
id = "step.missing_file"
source = "command"
classes = ["change"]
names = ["step", "files"]
tone = "failed"
says = "{step} did not leave {files}, which it must make."
sample = { step = "Build", files = "build.md" }

[[kind]]
id = "step.no_worktree"
source = "engine"
classes = ["world"]
names = ["step"]
tone = "stopped"
says = "{step} could not start: its working copy is gone."
sample = { step = "Build" }

[[kind]]
id = "step.unprepared"
source = "command"
classes = ["world", "contract"]
names = ["step"]
tone = "stopped"
quotes = true
says = "{step} could not start: preparing its working copy failed, because of {whose}."
sample = { step = "Build" }
sample_said = "npm ci: lockfile is out of date"

[[kind]]
id = "check.failed"
source = "command"
classes = ["change", "world"]
names = ["step"]
optional = ["check"]
tone = "unmet"
quotes = true
says = "At {step}, the check “{check}” was not met."
says_without = "At {step}, its check was not met."
sample = { step = "Review bar", check = "the review's findings are within the bar" }
sample_said = "2 findings at the review's bar (blocking, major)"

[[kind]]
id = "check.timed_out"
source = "command"
classes = ["change", "world"]
names = ["step"]
optional = ["check"]
tone = "stopped"
says = "At {step}, the check “{check}” did not finish in its time and was stopped."
says_without = "At {step}, its check did not finish in its time and was stopped."
sample = { step = "Verify", check = "the tests of what the change touched pass" }

[[kind]]
id = "check.stopped"
source = "command"
classes = ["world"]
names = ["step"]
optional = ["check"]
tone = "stopped"
says = "At {step}, the check “{check}” was stopped from outside."
says_without = "At {step}, its check was stopped from outside."
sample = { step = "Checks", check = "the pull request's checks pass" }

[[kind]]
id = "check.unavailable"
source = "command"
classes = ["world"]
names = ["step"]
optional = ["check"]
tone = "stopped"
quotes = true
says = "At {step}, the check “{check}” could not run: {whose} kept it from its work."
says_without = "At {step}, its check could not run: {whose} kept it from its work."
sample = { step = "Look again", check = "the pages look right" }
sample_said = "the app exited (1) before it answered"

[[kind]]
id = "check.cost_cap"
source = "command"
classes = ["budget"]
names = ["step"]
tone = "stopped"
quotes = true
says = "At {step}, the work was not done when the run reached the cost you allowed, so it stopped."
sample = { step = "Build" }
sample_said = "the tests of what the change touched do not pass"

[[kind]]
id = "check.sends_back_used"
source = "command"
classes = ["budget"]
names = ["step", "count"]
tone = "stopped"
quotes = true
says = "{step} was sent back {count} times and its check was still not met, so it stopped."
sample = { step = "Build", count = "3" }
sample_said = "2 findings at the review's bar (blocking, major)"

[[kind]]
id = "script.reported"
source = "command"
classes = ["change"]
names = ["step", "word"]
tone = "failed"
quotes = true
says = "{step} reported “{word}”."
sample = { step = "Merge", word = "conflict" }
sample_said = "CONFLICT in docs/BACKLOG.md"

[[kind]]
id = "human.changes"
source = "person"
names = ["step"]
tone = "note"
quotes = true
says = "You asked for changes at {step}."
sample = { step = "Approve the design" }
sample_said = "Split it in two"

[[kind]]
id = "human.rejected"
source = "person"
names = ["step"]
tone = "note"
quotes = true
says = "You turned down {step}."
sample = { step = "Approve the design" }
sample_said = "Not now"

[[kind]]
id = "person.noted"
source = "person"
names = ["step", "outcome"]
tone = "note"
quotes = true
says = "You answered {step}: {outcome}."
sample = { step = "Approve the design", outcome = "approved" }
sample_said = "Go ahead, but keep it small"

[[kind]]
id = "handover.said"
source = "command"
names = ["step"]
tone = "note"
quotes = true
says = "{step} handed work over."
sample = { step = "Hand over" }
sample_said = "started 2 runs, held back 1"

[[kind]]
id = "flow.inner"
source = "command"
classes = ["change", "world", "budget", "contract"]
names = ["step", "flow"]
tone = "failed"
says = "{step} ran {flow}, and that run did not finish: {whose}."
sample = { step = "Deliver", flow = "Feature delivery" }

[[kind]]
id = "flow.refused"
source = "command"
classes = ["contract"]
names = ["step", "flow"]
tone = "failed"
quotes = true
says = "{step} could not start {flow}: it was refused."
sample = { step = "Deliver", flow = "Feature delivery" }
sample_said = "a run of it is already open for this task"

[[kind]]
id = "engine.silent"
source = "engine"
classes = ["world"]
names = ["step"]
tone = "cut"
says = "{step} went silent: the engine heard nothing from it, so it was taken as lost."
sample = { step = "Build" }

[[kind]]
id = "engine.out_of_time"
source = "engine"
classes = ["world"]
names = ["step"]
tone = "stopped"
says = "{step} could not be tried again in the time it had."
sample = { step = "Build" }

[[kind]]
id = "engine.slept"
source = "engine"
names = ["step", "from", "to"]
times = ["from", "to"]
tone = "cut"
says = "The machine slept from {from} to {to} while {step} ran, so it was cut short."
sample = { step = "Build", from = "2026-12-27T00:10:00Z", to = "2026-12-27T05:40:00Z" }

[[kind]]
id = "engine.between_steps"
source = "engine"
classes = ["world"]
names = []
tone = "stopped"
says = "The engine stopped the run between steps; no step is at fault."

[[kind]]
id = "run.stopped"
source = "person"
names = ["who"]
tone = "note"
quotes = true
says = "The run was stopped by {who}."
sample = { who = "you" }
sample_said = "A newer run replaces it"

[[kind]]
id = "run.cost_cap"
source = "engine"
classes = ["budget"]
names = []
tone = "stopped"
says = "The run reached the cost you allowed, so it stopped."

[[kind]]
id = "run.unfiled"
source = "command"
classes = ["world"]
names = ["count"]
tone = "failed"
quotes = true
says = "{count} tasks the run kept could not be filed."
sample = { count = "2" }
sample_said = "the tracker refused the request"

[[kind]]
id = "support.not_done"
source = "operator"
names = ["operation"]
tone = "failed"
quotes = true
says = "{operation} could not be done."
sample = { operation = "Try the run again" }
sample_said = "the run's worktree is gone"

[[kind]]
id = "ending.legacy"
source = "recorded"
names = ["step", "result"]
tone = "failed"
quotes = false
by = "core"
says = "{step} {result}; this was recorded in the old format, as it was written."
sample = { step = "Build", result = "failed" }
sample_said = "AgentFailed: the agent exited with 1"

[[kind]]
id = "ending.fallback"
source = "command"
names = ["step"]
tone = "failed"
quotes = true
by = "core"
says = "{step} ended badly, and how was not recorded."
sample = { step = "Build" }
sample_said = "whatever the source said"

# a signal support raises, keyed by its event: the same catalogue, the engine's composition root fills the names
[[kind]]
id = "run.failed"
source = "signal"
names = ["flow", "on"]
tone = "failed"
says = "{flow} failed{on}"
sample = { flow = "Feature delivery", on = " on #784" }

[[kind]]
id = "run.stuck"
source = "signal"
names = ["flow", "on"]
tone = "stopped"
says = "{flow} is stuck{on}"
sample = { flow = "Feature delivery", on = " on #784" }

[[kind]]
id = "run.again"
source = "signal"
names = ["flow", "on"]
tone = "failed"
says = "{flow} failed the same way again{on}"
sample = { flow = "Feature delivery", on = " on #784" }

[[kind]]
id = "schedule.paused"
source = "signal"
names = ["flow", "on"]
tone = "stopped"
says = "{flow} is paused after repeated failures{on}"
sample = { flow = "Feature delivery", on = " on #784" }

[[kind]]
id = "ci.failed"
source = "signal"
names = ["workflow", "branch"]
tone = "failed"
says = "CI workflow {workflow} failed on {branch}"
sample = { workflow = "ci", branch = "main" }

[[kind]]
id = "ci.branch_failed"
source = "signal"
names = ["workflow", "branch"]
tone = "failed"
says = "CI workflow {workflow} failed on {branch}"
sample = { workflow = "ci", branch = "a branch" }

[[kind]]
id = "pr.conflicted"
source = "signal"
names = ["pr"]
tone = "failed"
says = "Pull request #{pr} conflicts with the default branch"
sample = { pr = "812" }

[[kind]]
id = "pr.behind"
source = "signal"
names = ["pr"]
tone = "note"
says = "Pull request #{pr} is behind the default branch"
sample = { pr = "812" }

[[kind]]
id = "production.down"
source = "signal"
names = ["instance", "environment", "health"]
tone = "failed"
says = "{instance} in {environment} is {health}"
sample = { instance = "api", environment = "production", health = "down" }

[[kind]]
id = "production.degraded"
source = "signal"
names = ["instance", "environment", "health"]
tone = "stopped"
says = "{instance} in {environment} is {health}"
sample = { instance = "api", environment = "production", health = "degraded" }

[[kind]]
id = "rollout.failed"
source = "signal"
names = ["instance", "environment"]
tone = "failed"
says = "A rollout failed on {instance} in {environment}"
sample = { instance = "api", environment = "production" }

[rules]
# Vocabulary no sentence may hold: the engine's own words. tests/test_endings.py reads this list.
banned = ["world", "budget", "contract", "Lost", "cause", "attempt", "activity", "heartbeat", "workflow run", "exit code"]
```

```python
# plugins/factory/sfactory/runlog.py  (the writers and the reader; the rest of the module is as it is)
from . import endings, engine, stores  # `endings` joins the existing imports


def end(run_id: str, result: str, auto: bool = False, who: str = "", person: bool = False, cause: str = "",
        basis: str = "", ending: endings.Ending | None = None) -> StepRow:
    """End the run's open step. A failed one says its class (`cause`) and brings its record (`ending`): a step that
    ended badly always has both, and they are written in one transaction with the row."""
    if result == "failed" and not cause:
        raise RunLogError("a failed step records its class: world, budget, contract or change (causes.py)")
    if result in ("failed", "interrupted") and ending is None:
        raise RunLogError(f"a step that ended {result} records why: an Ending (endings.py)")
    if ending is not None and ending.cls and cause and causes.class_of(cause) != ending.cls:
        raise RunLogError(f"the step's class `{causes.class_of(cause)}` and its record's `{ending.cls}` differ: "
                          "one fact, set at one place")
    run = _need(run_id)
    row = run.open_step
    if row is None:
        raise RunLogError(f"no step is open in run `{run_id}`")
    row.ended, row.result, row.auto, row.who, row.person = now(), result, auto, who, person
    row.cause, row.basis = cause, basis
    con = connect()
    try:
        con.execute("UPDATE steps SET ended=?, result=?, auto=?, who=?, person=?, cause=?, basis=? WHERE run=? AND seq=?",
                    (row.ended, result, int(auto), who, int(person), cause, basis, run_id, row.seq))
        if ending is not None:
            _write_ending(con, run_id, row, ending)
        con.commit()
    finally:
        con.close()
    if run.held == EVENT:  # the step that waited has ended: nothing holds the run now
        _set(run_id, held="", data=json.dumps({k: v for k, v in run.data.items() if k != WAITS}))
    undrive(run_id)
    return row


def _write_ending(con: sqlite3.Connection, run_id: str, row: StepRow, ending: endings.Ending) -> None:
    con.execute("INSERT OR IGNORE INTO outputs(run, seq, step, attempt, base) VALUES(?,?,?,?,?)",
                (run_id, row.seq, row.step, row.attempt, ""))
    con.execute("UPDATE outputs SET note=? WHERE run=? AND seq=?", (endings.encode(ending), run_id, row.seq))


def add_ending(run_id: str, seq: int, ending: endings.Ending) -> None:
    """Words kept with a step after it ended (a person's note at an answer, a handover's line): the record, never a
    string. The step must be on record."""
    row = next((s for s in _need(run_id).steps if s.seq == seq), None)
    if row is None:
        raise RunLogError(f"run `{run_id}` has no step {seq}")
    con = connect()
    try:
        _write_ending(con, run_id, row, ending)
        con.commit()
    finally:
        con.close()


def _read_ending(run: Run, row: StepRow, stored: str) -> endings.Ending | None:
    """The one place a stored value becomes an Ending: the record, else a row written before it (as recorded)."""
    if not stored:
        return None
    return endings.decode(stored) or endings.legacy(
        stored, causes.class_of(row.cause), {"step": row.step, "result": row.result or ""},
        *endingsources.quoting(Path(run.root)))


def endings_of(run_ids: Iterable[str]) -> dict[tuple[str, int], endings.Ending]:
    """The ending kept with each step attempt of these runs: (run id, step seq) → record, only where there is one."""
    con = connect()
    try:
        found = con.execute("SELECT run, seq, note FROM outputs WHERE note != '' AND run IN "
                            "(SELECT value FROM json_each(?))", (json.dumps(list(run_ids)),)).fetchall()
    finally:
        con.close()
    rows = {(r.id, s.seq): s for r in (get(i) for i in {run for run, _, _ in found}) if r for s in r.steps}
    return {(run, seq): e for run, seq, note in found
            if (key := (run, seq)) in rows and (e := _read_ending(_need(run), rows[key], note))}


def why(run: Run, seq: int | None = None) -> endings.Told | None:
    """Why a step (`seq`) or the run ended, told as every face tells it: the sentence, what happened next, what a
    person can do, and the source's words. None when nothing ended badly. The one reader of the stored record."""
    cat = endingsources.catalogue(Path(run.root))  # the factory's table and the project's, found from its config
    row = next((s for s in run.steps if s.seq == seq), None) if seq is not None else _failed_step(run)
    if seq is None and run.says:
        ending: endings.Ending | None = _read_says(run)
    elif row is not None:
        ending = endings_of([run.id]).get((run.id, row.seq))
    elif run.result == "failed":
        ending = endingsources.EngineSource().ending(endingsources.EngineFact("", "between_steps"))
    else:
        return None
    if ending is None:
        return None
    nxt = _next(run, row)
    return cat.told(ending, nxt, _can_do(run, row, nxt), when=_when)


def _failed_step(run: Run) -> StepRow | None:
    return next((s for s in reversed(run.steps) if s.result in ("failed", "interrupted")), None)


def _next(run: Run, row: StepRow | None) -> endings.Next:
    """What came after, from the run log alone."""
    later = next((s for s in run.steps if row and s.seq > row.seq and s.step == row.step), None)
    if later is not None:
        state = "again_running" if not later.ended else "again_passed" if later.result in ("ok", "approved") else "again_failed"
        return endings.Next(state, at=later.begun)
    if not run.ended:
        if not run.held:
            return endings.Next("")
        waits = wait_of(run.held, run.data)  # a decision a person answers, or a hold no person answers
        return endings.Next("held_person" if waits and waits.about else "held_by_system",
                            what=holds_words(run.held, run.data))
    return endings.Next("resumable") if resumable(run) else endings.Next("ended", result=run.result or "")


def _can_do(run: Run, row: StepRow | None, nxt: endings.Next) -> tuple[endings.Do, ...]:
    """What this person can do about this ending, from the step and what came next (the words are the catalogue's)."""
    if nxt.state == "held_person":
        return (endings.Do("answer", "answer", {"run": run.id}),)
    stopped_here = row is None or row.seq == (_failed_step(run) or row).seq
    if nxt.state == "resumable" and stopped_here and run.executor == "engine":
        key = "flow-resume" if row is not None else "flow-resume.run"
        return (endings.Do(key, "flow-resume", {"run": run.id}),)
    if nxt.state == "ended" and run.executor == "engine":
        return (endings.Do("flow-run", "flow-run", {"project": run.project, "process": run.process}),)
    return ()
```

```python
# plugins/factory/sfactory/agentresult.py  (AgentResult and the claude stream's last lines; the rest is as it is)
@dataclass(frozen=True)
class AgentResult:
    message: str  # what the agent finally said: the run's digest
    denials: tuple[Denial, ...] = ()
    failed: bool = False  # the client itself reports the session ended in error
    boxed: tuple[Boxed, ...] = ()
    trail: tuple[str, ...] = ()
    session: str = ""
    answer: Answer | None = None
    last_words: str = ""  # what the agent said last, as the client reports it: the final result's text, else its last text
    stated: str = ""  # the client's own stated reason for an error (claude's `api_error`), "" when it states none


# in _claude_stream, where the final event is read:
    stated = str(final.get("api_error") or final.get("api_error_type") or "")
    return AgentResult(message=last_text if found else str(final.get("result") or last_text), denials=tuple(denials),
                       failed=bool(final.get("is_error")), boxed=tuple(boxed), trail=tuple(trail), session=session,
                       answer=found, last_words=str(final.get("result") or last_text).strip(), stated=stated)
```

```python
# plugins/factory/sfactory/endingsources.py
"""The adapters that give an Ending, one per kind of source, and the loader of the catalogue. Each takes the typed fact
its caller holds where the ending happens; none reads words to find a kind. Redaction and the bound are applied here,
once, as `Quote.of` takes them. No module but this one and `endings.py` constructs an Ending (tests/test_one_reader.py)."""

from __future__ import annotations

import logging
import tomllib
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from . import agentresult, causes, config, endings, excerpt

HERE = Path(__file__).with_name("endings.toml")
PROJECT_FILE = "endings.toml"  # in the project's SDLC folder (`[sdlc] dir`)
log = logging.getLogger(__name__)


def project_file(root: Path) -> Path:
    """Where a project keeps its own kinds: its SDLC folder, as its config names it."""
    return root / config.load(root).sdlc.dir / PROJECT_FILE


def catalogue(root: Path, strict: bool = False) -> endings.Catalogue:
    """The factory's catalogue with the project's beside it. A project file that does not load is `factory sdlc
    check`'s to name (`strict`); every other reader says so once in the log and tells with the factory's table."""
    factory = tomllib.loads(HERE.read_text())
    own = project_file(root)
    if not own.is_file():
        return endings.Catalogue([factory])
    try:
        return endings.Catalogue([factory, tomllib.loads(own.read_text())])
    except (endings.CatalogueError, tomllib.TOMLDecodeError, KeyError, TypeError) as e:
        if strict:
            raise endings.CatalogueError(f"{own}: {e}") from e
        _broken_once(str(own), str(e))
        return endings.Catalogue([factory])


@cache
def _broken_once(where: str, why: str) -> None:
    log.warning("%s cannot be used (%s): endings are told with the factory's catalogue alone", where, why)


def shorten_to(lines: int, name: str):
    """The bound of a quote: the project's `[logs] excerpt_lines`, as the logs are cut; `name` is where the whole is."""
    return lambda text: excerpt.excerpt(text, lines, name)


def quoting(root: Path) -> tuple:
    """How a quote is bounded and tidied for this project: (its shorten, the home folder written `~`)."""
    return shorten_to(config.load(root).logs.excerpt_lines, ""), str(Path.home())


HOME = str(Path.home())


def _name(evidence: str) -> str:
    """A kept file is told by its name (a link on a face), never by its path."""
    return Path(evidence).name if evidence else ""


@dataclass(frozen=True)
class AgentFact:
    step: str
    how: str  # exited | signalled | over_budget | no_result | refused | changed_rules | missing
    lines: int  # the project's [logs] excerpt_lines: required, never a default
    last_words: str = ""
    stated: str = ""
    minutes: str = ""
    listed: str = ""  # the refused commands, or the changed files
    client: str = ""
    fmt: str = ""  # the client's output format (agentresult.read's), so the words can be read again from the evidence
    evidence: str = ""


class AgentSource:
    id = "agent"
    kinds = ("agent.exited", "agent.signalled", "agent.over_budget", "agent.no_result", "agent.refused",
             "agent.changed_rules", "agent.missing")
    CLASS = {"exited": causes.WORLD, "signalled": causes.WORLD, "over_budget": causes.BUDGET,
             "no_result": causes.CONTRACT, "refused": causes.CONTRACT, "changed_rules": causes.CHANGE,
             "missing": causes.CONTRACT}

    def ending(self, fact: AgentFact) -> endings.Ending:
        kind = f"agent.{fact.how}" if f"agent.{fact.how}" in self.kinds else endings.FALLBACK
        shorten = shorten_to(fact.lines, fact.evidence)
        if fact.how in ("refused", "changed_rules"):
            said = endings.Quote.of(fact.listed, "client", shorten, HOME)
        else:
            said = endings.Quote.of(fact.last_words or fact.stated, "agent", shorten, HOME)
        names = {"step": fact.step, **({"minutes": fact.minutes} if fact.how == "over_budget" else {}),
                 **({"client": fact.client} if fact.how == "missing" else {}), **({"format": fact.fmt} if fact.fmt else {})}
        return endings.Ending(kind, self.CLASS.get(fact.how, causes.WORLD), names, said, _name(fact.evidence))

    def requote(self, e: endings.Ending, kept: str, lines: int) -> endings.Quote | None:
        result = agentresult.read(e.names.get("format", "text"), kept)  # the client's own format, as the activity read it
        return endings.Quote.of(result.last_words or result.stated, "agent", shorten_to(lines, e.evidence), HOME)


@dataclass(frozen=True)
class ScriptFact:
    step: str
    word: str  # the outcome word its block reports
    cls: str
    lines: int
    line: str = ""  # flow.cause_line of its output
    evidence: str = ""


class ScriptSource:
    id = "script"
    kinds = ("script.reported",)

    def ending(self, fact: ScriptFact) -> endings.Ending:
        said = endings.Quote.of(fact.line, "command", shorten_to(fact.lines, fact.evidence), HOME)
        return endings.Ending("script.reported", fact.cls, {"step": fact.step, "word": fact.word}, said, _name(fact.evidence))

    def requote(self, e: endings.Ending, kept: str, lines: int) -> endings.Quote | None:
        return endings.Quote.of(excerpt.cause_line(excerpt.failure_lines(kept)), "command", shorten_to(lines, e.evidence), HOME)


@dataclass(frozen=True)
class CheckFact:
    step: str
    check: str  # the action's declared name, "" when it has none: never the step's name, never the command
    code: int
    cls: str
    lines: int
    line: str = ""  # flow.cause_line of its output, or the check's `why`
    how: str = ""  # "" (the exit picks the kind) | cost_cap | sends_back_used
    count: str = ""  # the sends back made, for sends_back_used
    evidence: str = ""


class CheckSource:
    id = "check"
    kinds = ("check.failed", "check.timed_out", "check.stopped", "check.unavailable", "check.cost_cap",
             "check.sends_back_used")

    def ending(self, fact: CheckFact) -> endings.Ending:
        kind = (f"check.{fact.how}" if fact.how else "check.timed_out" if fact.code == causes.TIMED_OUT
                else "check.stopped" if causes.stopped(fact.code) else "check.unavailable" if fact.code == causes.TEMPFAIL
                else "check.failed")
        said = endings.Quote.of(fact.line, "command", shorten_to(fact.lines, fact.evidence), HOME)
        names = {"step": fact.step, **({"check": fact.check} if fact.check else {}),
                 **({"count": fact.count} if fact.how == "sends_back_used" else {})}
        return endings.Ending(kind, causes.BUDGET if fact.how else fact.cls, names, said, _name(fact.evidence))

    def requote(self, e: endings.Ending, kept: str, lines: int) -> endings.Quote | None:
        return endings.Quote.of(excerpt.cause_line(excerpt.failure_lines(kept)), "command", shorten_to(lines, e.evidence), HOME)


@dataclass(frozen=True)
class StepFact:
    step: str
    how: str  # missing_file | unprepared | no_worktree
    cls: str
    lines: int
    files: str = ""
    said: str = ""  # the setup's output, for unprepared
    evidence: str = ""


class StepSource:
    id = "step"
    kinds = ("step.missing_file", "step.unprepared", "step.no_worktree")

    def ending(self, fact: StepFact) -> endings.Ending:
        kind = f"step.{fact.how}" if f"step.{fact.how}" in self.kinds else endings.FALLBACK
        said = endings.Quote.of(fact.said, "command", shorten_to(fact.lines, fact.evidence), HOME)
        names = {"step": fact.step, **({"files": fact.files} if fact.how == "missing_file" else {})}
        return endings.Ending(kind, fact.cls, names, said, _name(fact.evidence))

    def requote(self, e: endings.Ending, kept: str, lines: int) -> endings.Quote | None:
        return endings.Quote.of(excerpt.cause_line(excerpt.failure_lines(kept)), "command", shorten_to(lines, e.evidence), HOME)


@dataclass(frozen=True)
class HumanFact:
    step: str
    outcome: str  # changes | rejected | the outcome of an approval
    lines: int
    note: str = ""


class HumanSource:
    id = "human"
    kinds = ("human.changes", "human.rejected", "person.noted")

    def ending(self, fact: HumanFact) -> endings.Ending:
        kind = {"changes": "human.changes", "rejected": "human.rejected"}.get(fact.outcome, "person.noted")
        said = endings.Quote.of(fact.note, "person", shorten_to(fact.lines, ""), HOME)
        return endings.Ending(kind, "", {"step": fact.step, "outcome": fact.outcome}, said)

    def requote(self, e: endings.Ending, kept: str, lines: int) -> endings.Quote | None:
        return e.said  # a person's note is short and is written in the activity that holds it: it never crosses


@dataclass(frozen=True)
class InnerFact:
    step: str
    flow: str
    inner: endings.Ending


@dataclass(frozen=True)
class RunFact:
    how: str  # refused | handover | stopped | cost_cap | unfiled
    lines: int
    step: str = ""
    flow: str = ""
    who: str = ""
    count: str = ""
    said: str = ""
    cls: str = ""
    also: tuple[endings.Ending, ...] = ()


class FlowSource:
    id = "flow"
    kinds = ("flow.inner", "flow.refused", "handover.said", "run.stopped", "run.cost_cap", "run.unfiled")
    KIND = {"refused": "flow.refused", "handover": "handover.said", "stopped": "run.stopped",
            "cost_cap": "run.cost_cap", "unfiled": "run.unfiled"}
    BY = {"stopped": "person"}

    def ending(self, fact: InnerFact | RunFact) -> endings.Ending:
        if isinstance(fact, InnerFact):
            flat = endings.Ending(fact.inner.kind, fact.inner.cls, fact.inner.names, fact.inner.said, fact.inner.evidence)
            return endings.Ending("flow.inner", fact.inner.cls, {"step": fact.step, "flow": fact.flow}, None,
                                  fact.inner.evidence, (flat,))
        said = endings.Quote.of(fact.said, self.BY.get(fact.how, "command"), shorten_to(fact.lines, ""), HOME)
        names = {k: v for k, v in (("step", fact.step), ("flow", fact.flow), ("who", fact.who), ("count", fact.count)) if v}
        return endings.Ending(self.KIND.get(fact.how, endings.FALLBACK), fact.cls, names, said, "", fact.also)

    def requote(self, e: endings.Ending, kept: str, lines: int) -> endings.Quote | None:
        return endings.Quote.of(excerpt.cause_line(excerpt.failure_lines(kept)), "command", shorten_to(lines, e.evidence), HOME) if kept else None


@dataclass(frozen=True)
class EngineFact:
    step: str
    how: str  # silent | out_of_time | slept | between_steps | anything else: the fallback, with the step named
    permanent: bool = False  # the typed failure's non_retryable
    since: str = ""  # instants, as the run log stores times
    until: str = ""


class EngineSource:
    id = "engine"
    kinds = ("engine.silent", "engine.out_of_time", "engine.slept", "engine.between_steps")

    def ending(self, fact: EngineFact) -> endings.Ending:
        kind = f"engine.{fact.how}" if f"engine.{fact.how}" in self.kinds else endings.FALLBACK
        names = {**({"step": fact.step} if fact.step else {}),
                 **({"from": fact.since, "to": fact.until} if fact.how == "slept" else {})}
        cls = "" if fact.how == "slept" else causes.CONTRACT if fact.permanent else causes.WORLD
        return endings.Ending(kind, cls, names)

    def requote(self, e: endings.Ending, kept: str, lines: int) -> endings.Quote | None:
        return None  # what the engine knows is in the names


@dataclass(frozen=True)
class OperatorFact:
    operation: str
    says: str
    lines: int


class OperatorSource:
    id = "operator"
    kinds = ("support.not_done",)

    def ending(self, fact: OperatorFact) -> endings.Ending:
        said = endings.Quote.of(fact.says, "operator", shorten_to(fact.lines, ""), HOME)
        return endings.Ending("support.not_done", "", {"operation": fact.operation}, said)

    def requote(self, e: endings.Ending, kept: str, lines: int) -> endings.Quote | None:
        return e.said  # support writes its own record where the operator answered: it never crosses


SOURCES = (AgentSource(), ScriptSource(), CheckSource(), StepSource(), HumanSource(), FlowSource(), EngineSource(),
           OperatorSource())
BY_KIND = {kind: source for source in SOURCES for kind in source.kinds}


def requote(e: endings.Ending, kept: str, lines: int) -> endings.Ending:
    """A record that crossed a workflow boundary without its words, with them given back from its kept evidence by the
    source that made it (`flow_end` calls this before `runlog.end`)."""
    source = BY_KIND.get(e.kind)
    said = source.requote(e, kept, lines) if source and kept else e.said
    return endings.Ending(e.kind, e.cls, e.names, said, e.evidence, e.also)
```

```python
# plugins/factory/sfactory/endingscontract.py
"""The suite every source adapter passes (engineering rules §2: the generic interface and its contract tests before the
first implementation). A subclass is a `unittest.TestCase` that sets `core` (the endings module: `sfactory.endings`, or
`factory_runtime.endings.core.model` for a product), `source`, `catalogue` and `cases`, with this as a mixin. It imports
nothing from its own package, so these bytes are also `factory_runtime/endings/testing/conformance.py`
(tests/test_endings.py holds them equal). A case holds a fact, what it must give, the words inside it, how to make the
same fact with other words, and how to place its evidence elsewhere."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

SECRET = "ghp_" + "a1b2c3d4e5f6a7b8c9d0e1f2"
HOME = str(Path.home())


@dataclass(frozen=True)
class Case:
    name: str
    fact: Any
    kind: str
    cls: str
    names: Mapping[str, str]
    words: str
    reword: Callable[[Any, str], Any]
    place: Callable[[Any, str], Any] | None = None  # the same fact with its evidence at this path; None: it has none
    kept: str = ""  # the kept evidence's text the case's words are in, in the source's own format


class SourceContract:
    core: ModuleType
    source: Any  # a core.Source
    catalogue: Any  # a core.Catalogue
    cases: tuple[Case, ...]

    def test_every_case_gives_the_kind_class_and_names_its_code_holds(self) -> None:
        for case in self.cases:
            with self.subTest(case.name):
                got = self.source.ending(case.fact)
                self.assertEqual((got.kind, got.cls), (case.kind, case.cls))
                self.assertEqual({k: got.names[k] for k in case.names}, dict(case.names))

    def test_every_kind_it_declares_is_in_the_catalogue_and_renders(self) -> None:
        for kind in self.source.kinds:
            self.assertIn(kind, self.catalogue.entries)
        for case in self.cases:
            _, fell_back, complete = self.catalogue.sentence(self.source.ending(case.fact))
            self.assertFalse(fell_back, case.name)
            self.assertTrue(complete, case.name)

    def test_the_kind_never_depends_on_the_words(self) -> None:
        for case in self.cases:
            with self.subTest(case.name):
                a, b = self.source.ending(case.fact), self.source.ending(case.reword(case.fact, "anything else entirely"))
                self.assertEqual((a.kind, a.cls, dict(a.names)), (b.kind, b.cls, dict(b.names)))

    def test_its_words_are_the_sources_verbatim_redacted_and_the_home_folder_is_tilde(self) -> None:
        for case in self.cases:
            if not case.words:
                continue
            with self.subTest(case.name):
                got = self.source.ending(case.reword(case.fact, f"{case.words} {SECRET} {HOME}/kept/out.md"))
                self.assertIsNotNone(got.said)
                assert got.said is not None
                self.assertNotIn(SECRET, got.said.text)
                self.assertNotIn(HOME + "/", got.said.text)
                self.assertIn("~/kept/out.md", got.said.text)
                self.assertIn(case.words.strip().splitlines()[0], got.said.text)

    def test_its_evidence_is_a_name_never_a_path(self) -> None:
        for case in self.cases:
            if case.place is None:
                continue
            with self.subTest(case.name):
                got = self.source.ending(case.place(case.fact, f"{HOME}/state/outputs/run/build.agent.md"))
                self.assertEqual(got.evidence, "build.agent.md")

    def test_its_words_come_back_from_the_kept_evidence(self) -> None:
        for case in self.cases:
            if not case.kept:
                continue
            with self.subTest(case.name):
                made = self.source.ending(case.fact)
                bare = self.core.of_plain(self.core.plain(made, quote=False))
                self.assertIsNone(bare.said)
                self.assertEqual(self.source.requote(bare, case.kept, case.fact.lines), made.said)

    def test_it_never_raises_on_empty_or_odd_words(self) -> None:
        for case in self.cases:
            for words in ("", "\x00\n\n", "x" * 100_000):
                self.source.ending(case.reword(case.fact, words))
```

```python
# engine/engine/activities/agent.py  (the raises that carry the agent's own ending; the rest of the function is as it is)
from sfactory import endings, endingsources

def _raise(message: str, type_: str, ending: endings.Ending, non_retryable: bool = False) -> NoReturn:
    """Every ApplicationError this activity raises carries its record, without the quote (no words in history)."""
    raise ApplicationError(message, endings.plain(ending, quote=False), type=type_, non_retryable=non_retryable)

    if stop == "signal":  # not the agent's own failure, worth a retry
        _raise(f"the agent was stopped by signal {-code}", "AgentInterrupted", endingsources.AgentSource().ending(
            endingsources.AgentFact(inp.step_name, "signalled", wcfg.logs_excerpt_lines,
                                    evidence=runner.agent_output_name(log_path))))
    if code != 0:  # the agent crashed (an API error, a limit): the world's, tried again after a pause
        _raise(f"the agent exited with {code}", "AgentFailed", endingsources.AgentSource().ending(
            endingsources.AgentFact(inp.step_name, "exited", wcfg.logs_excerpt_lines, last_words=result.last_words,
                                    stated=result.stated, fmt=client.format,
                                    evidence=runner.agent_output_name(log_path))))
```

```python
# engine/engine/workflows/flow.py  (where the workflow turns an activity's failure into a step's ending)
# `endings` and `endingsources` are imported passed through the sandbox (`workflow.unsafe.imports_passed_through()`):
# neither does I/O at import, and `EngineSource.ending` reads nothing but its fact.
def ending_of(e: ActivityError, step: str) -> dict[str, Any]:
    """The record of a failed activity at a step: the one the activity carried, else the engine's own, told by the
    failure's type, never from its text. `engine.between_steps` is not this path: it is `_fail`'s, at no step."""
    cause = e.cause
    if isinstance(cause, ApplicationError) and cause.details and isinstance(cause.details[0], dict):
        return dict(cause.details[0])
    how = ("silent" if isinstance(cause, TimeoutError) and cause.type == TimeoutType.HEARTBEAT else
           "out_of_time" if isinstance(cause, TimeoutError) else "unknown")  # unknown: the fallback, step named
    permanent = isinstance(cause, ApplicationError) and cause.non_retryable
    return endings.plain(endingsources.EngineSource().ending(endingsources.EngineFact(step, how, permanent)),
                         quote=False)


# in the step loop, replacing `problem, cause = str(e.cause or e)[:500], WORLD`; the old branch keeps `problem`, which
# flow_end still reads (FlowStepInput.problem stays one release):
                        if workflow.patched("ending-record"):
                            ending = ending_of(e, nxt.step)
                            problem, cause = "", ending["cls"] or WORLD
                        else:
                            ending, problem, cause = {}, str(e.cause or e)[:500], WORLD
```

## Principles

- principles.reuse: Reused: `causes.py`'s class, `runlog.wait_of`/`resumable`/`holds_words`, `excerpt.excerpt` and `[logs] excerpt_lines`, `evidence.redact`'s patterns, `support.toml`'s data-file pattern, `flow-resume` and its `confirm_button`, `ui.detail.callout`, the `/design` page, the module shape. New and weighed: the record type (none exists: the note is a string, `causes.py` is one word), the catalogue (support's `Kind.says` holds lambdas keyed by signal and cannot hold a step's; it joins instead of staying beside), the adapters (one per kind of source: no interface exists), the conformance suite (the repo's rule for a new port).
- principles.a-flow: A flow is unchanged and no flow, step or kind of task is named in engine code. Where an ending is set is code a step already runs; what a person can do is the existing `flow-resume` action; a project's own sentences are data in its SDLC folder.
- principles.generic: No project is named; the catalogue's kinds are about sources (an agent, a command, a person, the engine), the agent adapter reads each client's own format in `agentresult.py` and a text client reads as its last line, and nothing knows about a limit. A product gives the same record through the runtime module.
- principles.root-cause: Root cause: the reason is free text written by whichever code failed, so every reader shows what it got. The class of failure is that a typed fact has no type; the fix makes the record the only thing `runlog.end` takes, so a step cannot end badly without one, and a guard refuses a second reader. Every place that ends a step or run badly today is listed with its record (the table "Every place that ends badly"), and a guard fails on an activity's `ApplicationError` raised without one, so the class is covered by construction, not by the instances found. The weekly limit is the first sentence the design shows, not a case it handles.
- principles.simple: Each part traces to a Done-when item: the record (1), the catalogue (2), adapters and suite (3), reader and guard (4), part (5), measure (8), real rows (9), grow (10). Left out: a `v6` store, a rendering service, a translation layer, new agent steps, an alternative to `cause`.
- principles.prior-art: Kubernetes conditions (a machine `reason` beside a human `message`: taken as kind plus catalogue sentence; left: its free-text message as the sentence); Sentry (an issue's group is a fingerprint, never its message: taken for `facts()`/`run_cause`, left: its server-side grouping rules); Temporal's `ApplicationError` (`type` plus `details`: taken as the transport of the record, left: its message text as what a person reads); Rust's error source chains (`also` and `flow.inner` carry the inner cause up; left: the unbounded chain).
- principles.scales: A new kind is a `[[kind]]` in a TOML file with a sample; a new source is one adapter and one subclass of the suite; a project adds its own file, which the one loader finds from its config, so its kinds reach every face. Nothing is a list in code: the catalogue test reads the file, the adapters' `kinds` and the entries' `by`.
- principles.a-setting: The one value that bounds the quote is the existing `[logs] excerpt_lines`, a required field of every fact with no default beside it; no new setting. A project's own kinds and its rewording of the factory's are a settings kind, `endings`, shown by the `endings` read and changed from the Desk, the API and the CLI through `settings.change` (a flow run that opens a PR), held by `engine/tests/test_every_face.py`. The measure's window is the overview's own (`retention_days`).
- principles.one-owner: The record's shape: `sfactory/endings.py` (`plain`/`of_plain` for the codec, the activities and the workflow; the runtime's copy is checked equal, and why a copy cannot be avoided is above). The suite: `sfactory/endingscontract.py`, with its runtime copy checked equal the same way. Building a record: only `endings.py` and `endingsources.py`. The sentence and every action's words: the catalogue. The class: `causes.py`, and `runlog.end` refuses a record whose class differs from the step's. The bound: `[logs] excerpt_lines`. Redaction: `endings.redact`, which `evidence.redact` calls. The stored record: only `runlog.py` decodes it, held by `tests/test_one_reader.py`. Support's sentences: the catalogue.
- principles.one-pattern: One part, `ui.detail.ending`, from the design system's callout, details fold and button; a sample for every kind on `/design`; no page draws its own failure line. The "Lost" words keep naming time only.
- principles.decision-first: The mark and the sentence lead, then the first line of the source's words (the fact a person decides on), then any second fact of the same end, then what happens next and what the person can do with its button, then the rest of the words in a fold headed by their source, then the whole output. Method (kind, class, names) is not shown, nor a kind id on the measure.
- principles.no-magic-values: No new threshold, timer or count. Kinds are chosen by code from typed facts (`causes.stopped`, `causes.TIMED_OUT`, `causes.TEMPFAIL`, `TimeoutError.type`); what happened next is read from the run log; the quote's bound is the existing excerpt setting; the measure counts. Tests drive nothing by time (a recorded history replay, fixed rows).
- principles.code-over-agent: Every part is code: the kinds, the sentences, the next, the measure. No agent step is added or changed; the agent's last words are quoted, never interpreted, and nothing reads them to choose a branch.

## Constraints & Verification

- Names: `endings` (core), `endingsources` (adapters, loader), `endingscontract` (suite); a catalogue kind id is `<area>.<what>`, lower case with dots (the area is what ended: `agent`, `check`, `step`, `run`, …; `source` is a field of its own); a name hole is a lower-case word.
- Imports: `endings.py` and its runtime copy import the standard library only; `endingsources.py` imports `agentresult`, `causes`, `config`, `endings`, `excerpt` (never `flow`); `runlog.py` imports `endings` and `endingsources` (never `flow`); no module outside `runlog.py` calls `endings.decode`, reads `outputs.note` or `runs.says`, or defines `reasons`/`reasons_of`.
- `runlog.output_end(note=…)` is an `unknown output fields` error; `runlog.end` refuses a failed or interrupted step with no `Ending` and a failed one with no class; `add_ending` refuses a step not on record.
- A kind not in the catalogue is `ending.fallback`, never an error; a project catalogue that fails to load is a `CatalogueError` that `factory sdlc check` names (`catalogue(root, strict=True)`), and every other reader falls back to the factory's own file (said once in the engine's log). A project may add kinds and reword a factory kind's `says`, `says_without` and `sample`, nothing else of it.
- The sentence and the quote decide nothing. `flow.run_cause` compares equality only. No code branches on `told.sentence`, `told.quote` or `ending.said`; a person's words reach an agent verbatim (`_reasons`) and never choose a route.
- Redaction is always before the bound; the bound is the project's `excerpt_lines`; in the quote the home folder is written `~` (legacy rows too), and the evidence is a name, never a path. No quote crosses a workflow boundary: `endings.plain(e, quote=False)` there, `endingsources.requote` where the run log is written.
- A sentence holds no path, no backtick, no `exit N`, no error class name and no banned word of `[rules] banned`; a template's holes are declared; every entry has a sample.
- Not to do: no kind named for a limit, a provider or a project; no retry or hold keyed on an ending; no second renderer (a page that wants the sentence calls the reader); no copy of a repo file in the design folder; no new agent step.
- Errors: an adapter never raises (the suite); a decode of a damaged envelope returns None and reads as legacy; the reader returns None for a run that ended well; a run that failed with no step at fault reads `engine.between_steps` derived from state, not stored; a step's activity failure with no record is `ending.fallback` with the step named, never "no step is at fault".
- Versioning: the workflow's new input field `ending` beside the deprecated `problem` (kept one release) and the `workflow.patched("ending-record")` branch; `flow_end` and `flow_close` take `ending`, else `endings.legacy(problem)`, so an execution or a scheduled activity begun before is told as legacy.
- Old rows: they keep displaying (`ending.legacy`), counted as not complete; the measure says how many.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|---|---|---|---|
| 1 | Codec round-trips every field, `also` included; a non-envelope decodes to None | `tests/test_endings.py` | unit | `decode(encode(e)) == e`; `of_plain(plain(e, quote=False))` drops only the quote; legacy text becomes `ending.legacy` with its text as the quote, redacted, bounded and with the home folder as `~` |
| 2 | The catalogue file loads; every hole is declared; every entry has classes and a tone known, a sample that renders | `tests/test_endings.py` | unit | Reads `endings.toml`; a synthetic file with a duplicate id in one file, an undeclared hole, an optional name without `says_without`, an unknown class or tone raises `CatalogueError`; a second table rewording a factory kind's `says` is taken, one changing its `source` or `names` raises |
| 3 | Sentence rules | `tests/test_endings.py` | unit | Every rendered sample sentence, `says` and `says_without`: no `/`, backtick, `exit \d`, `\w+(Error|Failed|Interrupted)` or banned word of the file; a `times` name is said through `when` (a pinned `when` in the test) |
| 4 | Redaction | `tests/test_endings.py` | unit | A token in the words is hidden in the quote, on the shared fixture of `endings.redact`; the home folder given becomes `~` |
| 5 | The runtime copies equal the plugin files | `tests/test_endings.py` | unit | Both pairs: `endings.py` with `core/model.py`, `endingscontract.py` with `testing/conformance.py`; each failure message holds its `cp` command |
| 6 | Each adapter passes the suite | `tests/test_endings_sources.py` | unit | One `unittest.TestCase` per adapter in `SOURCES` with `SourceContract` and its cases (agent: each `how`; script; check: exit 1, 75, -15, timed out, cost cap, sends back used, named and unnamed; step: each `how`; human; flow: inner and each run `how`; engine: each `how`, permanent and not; operator), each with `place` and, where it has words, `kept` |
| 7 | Catalogue and adapters agree | `tests/test_endings_sources.py` | unit | Every kind an adapter declares is in the file; every non-signal kind of the file is declared by an adapter, except the entries whose `by = "core"` (read from the file, never a list in the test) |
| 8 | The weekly limit | `tests/test_endings_sources.py` | unit | A Claude stream whose final event is the limit message reads (`agentresult`) with `last_words`; the agent adapter's record, told with a later attempt running at a pinned 17:28, gives exactly: `▲ Stopped: Build stopped by something outside the change.` / `The agent's last words: “You've hit your weekly limit · resets Dec 29 at 11am (Asia/Jerusalem)”` / `Started again at 17:28; it is running. Nothing for you to do.`. A scan of the Python files under `plugins/` and `engine/` (the catalogue and tests left out) finds no `weekly limit`, `usage limit` or `rate limit`, and no kind id holds `limit` |
| 9 | Per-client last words | `tests/test_agentresult.py` | unit | claude stream and json, codex, a text client, a killed agent: `last_words` and `stated`, never raises (extends the existing format contract) |
| 10 | The real failures | `tests/test_endings_real_failures.py` | unit | Each frozen row's facts through the adapters give the expected kind and sentence; its recorded text reads as legacy without error |
| 11 | The writer takes the record | `tests/test_runlog.py` | integration | `end` refuses a failed step with no ending, and a `cause` whose class differs from the record's; the row and record are one transaction; `output_end(note=…)` is refused; a v5 row with plain text reads as legacy |
| 12 | The reader's next and what to do | `tests/test_runlog.py` | integration | Rows' `begun` and the sleep window set by the test, the expected times worked out from them under a pinned `TZ` (never from `now()`): later attempt running, passed (no action offered on the earlier step), failed again; held for a person (the `answer` action), held by the system ("Nothing for you to do."); resumable (`flow-resume` on the stopped step only); ended and not resumable (`flow-run`, "Start a new run"); a run that failed between steps ("Resume the run"); `engine.slept` across midnight says the day |
| 13 | Only one reader, one builder | `tests/test_one_reader.py` | unit | AST: no module but `runlog.py` calls `decode`, subscripts `"note"` of an outputs row, or reads `.says` of a run; no module but `endings.py` and `endingsources.py` calls `Ending(` |
| 14 | Run cause identity | `tests/test_runlog.py` | unit | Two runs failing the same way with different paths in their words have one `run_cause`; a different kind or name separates them |
| 15 | The module contract on the real package; the suite on an in-memory source | `runtime/tests/test_endings_module.py` | unit | `contract.check` clean with the `SHARED_CORE` exception, and a core importing `endings`' bindings or another module still refused; a fake source passes the copied suite with `core = factory_runtime.endings.core.model`; `evidence.redact` gives the same as the core's `redact` on the shared fixture |
| 16 | One sentence on every face | `engine/tests/test_endings_faces.py` | integration | A failed run through the read, the Desk run page, the task page's step rows, the overview row, the inbox, the CLI text and the report's `states` gives the same sentence once, the step row's pill and the callout the same mark, no "Lost, failed" and no second "Why:"; the first line of the quote is shown outside the fold, which is headed by its source |
| 17 | A sample for every kind | `engine/tests/test_endings_faces.py` | unit | `/design` holds the id of every catalogue entry; the catalogue read lists the same ids |
| 18 | The measure | `engine/tests/test_endings_faces.py` | integration | Complete, fallback by kind and legacy counted over a seeded log in the overview's window; shown by the read and the overview as a finding line naming steps, never a kind id; zero steps says "No step ended badly in the window." |
| 19 | Support reads the record | `engine/tests/test_endings_faces.py` | integration | A case's run line holds the sentence and the quote; support's choice of what to try still follows the class; signal sentences come from the catalogue and equal today's |
| 20 | Transport, every place that ends badly, replay | `engine/tests/test_endings_faces.py` | integration | An activity's `ApplicationError` with details reaches `flow_end` as the same record, its quote given back from the kept evidence; a 100 000-character last word is in no workflow payload; a heartbeat timeout becomes `engine.silent` from its type; a non-retryable `AgentMissing` is `agent.missing`, class `contract`; an untyped failure at a step is `ending.fallback` with the step named; the lost script step, `_fail`, the prepare failure, the cost cap and the sends-back bound each give their row's kind; a guard fails on an `ApplicationError(` in `engine/engine/activities` with no `details`; the history `flow-step-failed.json` (#48) replays with `patched`, and that run's step reads as `ending.legacy` |
| 21 | Real steps set the record where they end | `tests/test_outputs.py`, `tests/test_flow_causes.py`, `tests/test_script_outcomes.py` | integration | Through `tests/test_reentry.py`'s `Session`: a script step, a check step at exit 1, 75 and -15, a step that leaves no file it must make, and one that fails two ways at once; each stored record's kind, class, names and `also` asserted through `runlog.why`, the `check` name the action's declared name and never the command; the old `outputs["note"]` assertions become record assertions |
| 22 | The activities give the record | `engine/tests/test_activities.py` | integration | The agent activity, given a kept stream file, raises `AgentFailed` with the agent's record in `details` and no quote; `flow_end` and `flow_close` with an old-shape input (`problem`, no `ending`) write `ending.legacy`, and `flow_close` still tells a run failed outside a step |
| 23 | The project's catalogue | `tests/test_endings_sources.py`, `engine/tests/test_endings_faces.py` | integration | `factory sdlc check` on a project whose `endings.toml` changes a factory kind's `source`, uses an undeclared hole or does not parse names the file and the kind; `runlog.why` on that project still gives the factory sentence and logs once; a valid project kind renders through `runlog.why`, is in the `endings` read and has its sample on `/design`; the `endings` settings kind is changed through `settings.change` (held by `test_every_face`) |
| 24 | The rest of the readers | `tests/test_flowstats.py`, `tests/test_limits.py`, `tests/test_doctor.py` | unit | A lost part's words carry the reader's sentence and none of `[rules] banned`; `limits` reads `endings_of`; doctor's prepare failure reads `step.unprepared` |

Fixtures reused: `tests/isolation.py` (the state folder), `tests/test_reentry.py`'s `Session` for a run, the existing
runlog helpers in `tests/test_runlog.py`, the engine's Temporal test environment for 20 and 22. No test reads the real
clock: times are set on the rows and said under a pinned timezone.

## Looks

```toml
[[look]]
id = "endings-design"
page = "/design"
widths = [1280, 390]
schemes = ["light", "dark"]
wait = "#endings"
```

## Implementation Checklist

1. [x] Create `plugins/factory/sfactory/endings.py` from the code example.
2. [x] Create `plugins/factory/sfactory/endings.toml` from the code example, with a sample per kind.
3. [x] Create `plugins/factory/sfactory/endingscontract.py` from the code example, importing nothing from its package.
4. [x] Modify `plugins/factory/sfactory/agentresult.py`: add `last_words` and `stated` and read them in the claude stream, claude json, codex and text formats.
5. [x] Modify `plugins/factory/sfactory/excerpt.py`: take `cause_line` and `failure_lines` from `plugins/factory/sfactory/flow.py` unchanged.
6. [x] Create `plugins/factory/sfactory/endingsources.py` with every adapter in `SOURCES`, `requote`, and the loader that finds the project's file from its config and falls back to the factory's table.
7. [x] Modify `plugins/factory/sfactory/runlog.py`: the writers take the record, `end` refuses a class that differs from the record's, `output_end` loses `note`, add `add_ending`, `endings_of`, `why`, `words_of`, `ending_measure`, and what to do from the step and what came next; remove `reasons`, `reasons_of`; document the envelope at `SCHEMA`.
8. [x] Modify `plugins/factory/sfactory/flow.py`: import `cause_line` and `failure_lines` from `excerpt`; build each step's ending through the adapters in `_close_outputs` and `end`, pass it to `runlog.end`; the run's endings (`run.stopped`, `run.cost_cap`, `run.unfiled` as an `also`) in `finish`; write the person's words and the handover through `add_ending`; read through the reader in `_reasons`, `approval_notes`, `run_cause`, `outputs_text`, `_close`.
9. [x] Modify `plugins/factory/sfactory/flowstats.py`: carry the ending, stop telling a failure in the engine's vocabulary.
10. [x] Modify `plugins/factory/sfactory/limits.py`: pass `runlog.endings_of`.
11. [x] Modify `plugins/factory/sfactory/doctor.py`: read through the reader; the prepare failure is `step.unprepared`.
12. [x] Modify `plugins/factory/sfactory/sdlc.py`: validate the project's own catalogue file in the check with `catalogue(root, strict=True)`; print the reader's text.
13. [x] Modify `plugins/factory/sfactory/settingskinds.py`: add the `endings` kind for the project's catalogue file, checked by the same loader.
14. [x] Modify `plugins/factory/sfactory/reports/model.py`: a failed step's word is the reader's sentence.
15. [x] Modify `plugins/factory/sfactory/ui/detail.py`: add `ending(told)` with the parts in the order "The faces" gives.
16. [x] Modify `plugins/factory/sfactory/ui/html.py`: the part's styles from tokens.
17. [x] Create `runtime/factory_runtime/endings/__init__.py`, `runtime/factory_runtime/endings/core/__init__.py`, `runtime/factory_runtime/endings/core/model.py` (a copy of the core), `runtime/factory_runtime/endings/testing/__init__.py` and `runtime/factory_runtime/endings/testing/conformance.py` (a copy of the suite).
18. [x] Modify `runtime/factory_runtime/testing/contract.py` for the `SHARED_CORE` exception and its test, and `docs/designs/modules.md` to say it.
19. [x] Modify `runtime/factory_runtime/support/core/evidence.py` so `redact` is the core's.
20. [x] Modify `engine/engine/models.py`: `FlowStepInput.ending` beside the deprecated `problem`, `StepResult.ending`, `FlowCheck.ending`.
21. [x] Modify `engine/engine/activities/agent.py`: every `ApplicationError` carries its ending in `details` without the quote; a session that is not ok returns its ending.
22. [x] Modify `engine/engine/activities/repo.py`: `PrepareFailed` and `PrepareCrashed` carry `step.unprepared`.
23. [x] Modify `engine/engine/workflows/flow.py`: `ending_of` and every place of the table "Every place that ends badly", behind `workflow.patched("ending-record")`.
24. [x] Modify `engine/engine/activities/flows.py`: `flow_end`, `flow_close` and the handover step write endings, `requote` before `runlog.end`, `endings.legacy(problem)` for an old-shape input; `FlowRefused` carries `flow.refused`; the engine log line says the sentence.
25. [x] Modify `engine/engine/ops.py`: the run read and `resume_preview` carry `why`; `ending_measure` in the overview's window.
26. [x] Modify `engine/engine/api.py`: the `endings` read with `settings=` for the `endings` kind, and the `ending-measure` read; the run reads carry `why`.
27. [x] Modify `engine/engine/desk/pages.py`, `engine/engine/desk/figures.py` and `engine/engine/desk/overview.py`: one part, the step row's pill from the same tone, no second telling, the measure as a finding line.
28. [x] Modify `engine/engine/desk/design_page.py`: a sample for every catalogue entry under `#endings`.
29. [x] Modify `engine/engine/support/catalog.py`, `engine/engine/support/service.py`, `engine/engine/support/steps.py` and `engine/engine/support/adapters.py`: sentences from the catalogue, the record read, the operator's ending through `OperatorSource`.
30. [x] Record `engine/tests/histories/flow-step-failed.json` on today's code (before step 23 lands): a run whose step's activity fails.
31. [x] Create `tests/test_endings.py`, `tests/test_endings_sources.py`, `tests/test_endings_real_failures.py` with `tests/fixtures/endings/real_failures.json`, `tests/test_one_reader.py`, `runtime/tests/test_endings_module.py` and `engine/tests/test_endings_faces.py`.
32. [x] Modify `tests/test_runlog.py`, `tests/test_agentresult.py`, `tests/test_flow_causes.py`, `tests/test_script_outcomes.py`, `tests/test_outputs.py`, `tests/test_doctor.py`, `tests/test_flowstats.py`, `tests/test_limits.py` and `engine/tests/test_activities.py` as the Testing Approach says.
33. [x] Run the tests named in Testing Approach and fix what they report.

## Acceptance Criteria

- [x] `runlog.end` refuses a failed or interrupted step with no `Ending` and a `cause` whose class differs from the record's, `output_end` takes no `note`, and `grep -rn "note=" plugins engine` finds no write of the record as a string (`tests/test_runlog.py`, `tests/test_one_reader.py`).
- [x] `plugins/factory/sfactory/endings.toml` holds every kind an adapter declares and support's signal sentences; `engine/engine/support/catalog.py` has no `says` lambda; a project's `<sdlc dir>/endings.toml` adds a kind that `factory sdlc check` validates and that renders on every face (`tests/test_endings_sources.py`, `tests/test_endings.py`, `engine/tests/test_endings_faces.py`).
- [x] The `endings` settings kind is shown and changed from the Desk, the API and the CLI through `settings.change`, as a flow run that opens a PR (`engine/tests/test_every_face.py`, `engine/tests/test_endings_faces.py`).
- [x] Every adapter in `plugins/factory/sfactory/endingsources.py` is in `SOURCES` and passes `SourceContract`, and the agent's last words are read per client in `plugins/factory/sfactory/agentresult.py` (`tests/test_endings_sources.py`, `tests/test_agentresult.py`).
- [x] Every place of the table "Every place that ends badly" gives its record, no activity raises an `ApplicationError` without one, and no quote is in a workflow payload (`engine/tests/test_endings_faces.py`, `engine/tests/test_activities.py`, `tests/test_outputs.py`).
- [x] `runlog.why` is the only reader of the stored record for a step and a run, and `tests/test_one_reader.py` fails on a second one.
- [x] The run page, overview, task page, inbox, report, API read, CLI text and support's evidence show one sentence, the first line of the source's words, what happened next, what to do and the rest of the words, with no "Lost, failed" telling and no second "Why:" (`engine/tests/test_endings_faces.py`).
- [x] Support's evidence page and case summary read the record and support's choice still follows the class (`engine/tests/test_endings_faces.py`).
- [ ] Every catalogue entry has a sample on `/design`; a sentence holds no path, command, exit code, error class name or banned word (`tests/test_endings.py`, look:endings-design).
- [x] `ending-measure` shows complete records, fallbacks by step and legacy rows on the read and the overview, in the overview's window (`engine/tests/test_endings_faces.py`).
- [x] The frozen real failures replay through the adapters and the reader and match the table above (`tests/test_endings_real_failures.py`).
- [x] A Claude stream ending on the weekly limit reads exactly as test 8 writes it, and no Python code in `plugins/` or `engine/` contains a limit string or kind (`tests/test_endings_sources.py`).
- [x] A row written before the change, and an execution begun before it, display as `ending.legacy` and are counted (`tests/test_runlog.py`, `tests/test_endings.py`, `engine/tests/test_activities.py`).
- [ ] The part has no sideways scroll at phone width, reads in both themes, and every tone has a word or shape beside it (look:endings-design).
- [x] `runtime/factory_runtime/endings/core/model.py` equals `plugins/factory/sfactory/endings.py`, `runtime/factory_runtime/endings/testing/conformance.py` equals `plugins/factory/sfactory/endingscontract.py`, and the module passes the contract (`runtime/tests/test_endings_module.py`, `tests/test_endings.py`).

## Open Questions

- [ ] Split? This is about 56 files and four independent capabilities. Recommended: split into four sub-tasks, in order: (1) the core, catalogue, conformance suite, runlog writers and reader, the guard and the runtime copy (nothing usable on its own beyond the type); (2) the adapters wired into every place that ends badly (agent, script, check, step, human, flow, engine), the transport through Temporal and its replay proof, with the real-failure replay; (3) the faces: API reads, the `endings` settings kind, Desk part, `/design`, CLI, report, the measure; (4) support and the product module. Why: the four gates in the ask (one record, one catalogue, one reader, every face) are four reviews. An unattended run designs the whole task and does not create sub-tasks.
- [ ] Core placement: one file owned by the plugin plus a checked byte-identical runtime copy. Recommended, because the plugin installs without the runtime and a product installs the runtime without the plugin, and support may not import another module. The alternative (the runtime owns it and the plugin loads it by path) breaks on a plugin installed without the repository.
- [ ] Store: keep the record in `outputs.note` and `runs.says` with a versioned envelope. Recommended, because a new `runs.v6.db` deletes v5's history and the ask requires old rows to display. The cost is two misnamed columns, commented at `SCHEMA`; a later `v6` can rename them when history may go.
- [ ] Run key: `run_cause` keeps the normalised words in its key and adds the kind and names. Recommended, because it keeps today's pause and repeat behaviour exactly and adds only typed separation. The alternative (key on kind and names only) would pause a flow earlier for two different failures of one check.
- [ ] Changing the catalogue from a face: the project's `endings.toml` is a settings kind, `endings`, changed through `settings.change` from every face (rule 12), and a project may reword a factory kind's sentence there as well as add kinds. Recommended, because every config is changed from the Desk, the API and the CLI, and rewording is what "every sentence on one page to read and correct" asks; the factory's shipped sentences still change by a pull request to the factory. The alternative (adding kinds only) would leave a wrong factory sentence uncorrectable from any face.
- [ ] The check's plain name: the action's declared `name`, else none, and the kind's `says_without` sentence ("At Review bar, its check was not met."). Recommended, because the factory's blocks declare no name on their commands today (`run_action` keeps `name` as the command), and naming the step twice says nothing. A block's own `name` (`review-bar.toml`: "Hold the change to the review's bar") is a plain sentence that could serve as the check's words; the build confirms whether the run log's hooks record it beside the command, and uses it as the declared name when they do.
- [ ] The count of rows: the ask says 97 failed or interrupted steps and `runs.v5.db` returns 90 for 20 to 27 Dec today. Recommended: freeze whatever the build exports into the fixture and say its count in the test; the table above is by shape, not by count.
- [ ] Product adoption of `get_run_failure`: unchanged now. Recommended, because no product consumes a failure's record yet; the module and its suite are in place for the first one.
- [ ] Which hold waits for a person: the reader offers `answer` when `wait_of` gives a wait a person answers (the code example reads `Wait.about`). Recommended: the build takes the field `wait_of` and task 780 already use to tell "waiting for you" in every face, because one owner already decides it; the example's field name is a placeholder for it.
- [ ] Build: files outside the Files table. Production: `engine/engine/factory.py` (exports `endings` and `endingsources` to the engine), `engine/engine/desk/server.py` (passes the reader's `Told` to the run page), `plugins/factory/sfactory/reports/fill.py` instead of `reports/model.py` (the failed step's word is set where the report's states are filled; `model.py` only holds the shape), and the part's CSS in `ui/detail.py` beside the part instead of `ui/html.py`. Tests that wrote or read the old `note` and plain-string `says` moved to records: `tests/test_flow.py`, `test_reentry`, `test_inputs`, `test_factory_commits`, `test_report_steps`, `test_catch_up`, `test_dispatch`, `test_designscope`, `test_retry_rule`, `test_backlog`, `test_sdlc`, `test_report_fill`, `test_flow_retries`, `test_targets`, `test_run_ids`, `test_ruler`, and `engine/tests/test_every_face.py`, `test_retried.py`, `test_actions.py`, `test_flow_desk.py`, `test_support.py`, `test_flow_engine.py`. Recommended: keep them; each is the same change reaching a caller the table did not list.
- [ ] Build: an ok step no longer says which session a revision ran in, or what it asked a person and was told. Both were free text in `outputs.note` on a step that ended well; the design makes that column the record of a step that ended badly, so they now ride only in a failed step's record (`names["session"]`, `compose(asked=)`). The engine tests that asserted them on ok steps now assert the behaviour (the prompts and the session used). Recommended: accept for this task; if a person needs them on an ok step, a follow-up task shows them as the step's facts, not as an ending.
- [ ] Build: a run that fails between steps (a flow the engine cannot read) keeps the engine's `engine.between_steps` sentence; the developer's line ("the flow cannot be read") stays in the workflow's summary and Temporal's history, as the Transport section says. Recommended: keep it so.
- [ ] Build: a run whose worktree could not be prepared ends at the run level in `flow_close`, which now gives the carried `step.unprepared` record its words back from the run's log, as `flow_end` does for a step (`requote`). Recommended: keep it; without it the run's record had no words.
- [ ] Build: evidence. An agent's evidence is its `.agent.raw` output beside the run's log; the refused and changed-rules records take the client's report from the line the engine logged (`LOGGED`). A command's quote is its cause line, then its bounded output (`output_words`). Recommended: keep these.
- [ ] Build: `why(waiting=)` is given by `ops.waiting_ids` (the one owner of what waits for a person), and `THE_RUN` names records that belong to no step. Recommended: keep them.
- [ ] Build: an over-budget STOP a person answers is recorded as `person.noted`; the support "reported" kind keeps its own title; signal sentences come only from the factory's catalogue. Recommended: keep them.
- [ ] Build: the redaction pattern in the design's example could backtrack badly on long input; the build anchors it so it runs in linear time, with the same matches on the shared fixture. Recommended: keep the anchored pattern.
- [ ] Build: `problem` is kept beside `ending` on `FlowStepInput`, because `failure_cause` keys on its words to tell two tries apart; `_repo_config` records `step.unprepared` with the step named by the workflow (`ending_of`). Recommended: keep them until the deprecated field goes.
- [ ] Build: `check.sends_back_used` is never produced in a once-per-cause execution, so its contract case is written directly. "Two ways at once" is tested by a `compose` unit test plus the head-moved test, because a failed script step is not asked for its `makes` file. Recommended: keep it.
- [ ] Build: the ApplicationError guard reads `activities/agent.py`, `repo.py` and `flows.py`, and skips `poll_events`, which ends no step. Recommended: keep the scope.
- [ ] Build: the measure is counted over the overview's runs. The real-failure fixture holds 115 rows from 20 to 27 Dec (not 90 or 97), with the home folder written `~` and the owner names generalised. The limit-string scan excludes the tracker's HTTP rate-limit code (`sfactory/tasks/`, `atonce.py`), which is not the agent's weekly limit. A capitalised banned word ("Lost") is a label matched as written, because the design's own sentence says "taken as lost". The fallback's quote is labelled "What the engine knows". Recommended: keep all of these.
- [ ] Build: `_answer_again` ended the step without its record when a person said continue (a `RunLogError` under the new rule); the cause line now keeps the record and the answer ends the step with it. A list of lost time ends each sentence once ("met." not "met.."), so the Desk's lede reads "(cause: Not done: 1 finding)". Recommended: keep these fixes.
- [ ] Build: two checks fail on the base commit 89789e1 as well: `engine/tests/test_desk.py` `SafetyTest.test_two_deploys_at_once_start_one`, and engine mypy's `desk/design_page.py` `long_cell` (no-any-return). Recommended: leave them to their own task.
- [ ] Build, second pass (the review's findings): these replace the earlier entries they name. (a) `why` takes no `waiting`: the reader works out the wait itself through `brief.waits(run)`, the same test `brief.waiting` uses, so the CLI, the API and the Desk tell one Told. (b) `why` takes the face's `when` (`ui/fmt.py` `instant`, in the engine's zone on the Desk and the API); `runlog.when` is gone. (c) The reader loads a project's catalogue from `endingsources.home(project, root)`, the project's main checkout or the engine's registered one, never the run's worktree; `outputs.is_repo` says no for a folder that is gone. (d) An over-budget stop a person answers is `person.stopped` (class budget, tone stopped), not `person.noted`. (e) Support's signal sentences are told with the case's project catalogue. (f) `check.sends_back_used` is dropped: only a replaying pre-once execution reaches the bound, and its check result is in its history as `check.failed`. (g) Known places that used the fallback have their own kinds (`step.not_ready`, `step.not_caught_up`, `step.moved_head`, `step.not_committed`, `step.not_done`, `step.said_failed`, `flow.move_refused`, `flow.unreadable`); `StepFact` refuses an unknown `how`. (h) A failure between steps that crossed without words gets the failure's own words back from `problem` in `flow_end`/`flow_close`, and `flow_close` logs `problem` too. (i) The Desk changes a project's endings on `/settings/endings`, linked from its settings page and from a run page's menu; `/design` keeps the factory's samples only. Recommended: keep all of these.
- [ ] Build, second pass: the `ending.legacy` and `flow.inner` sentences read "…; this was written before endings were recorded, shown as it was kept." and "…did not finish, because of {whose}." (the review's wording), not the catalogue example above. Recommended: keep the review's wording.
- [ ] Build, second pass: an agent's evidence is its own attempt's slice of `.agent.raw` (`runner.attempt_evidence`, from the size the raw file had when the attempt began), and a failed preparation's words are kept the same way, so a quote never comes from an earlier step. Recommended: keep it.
- [ ] Build 3 (CI): an agent that runs again reads the kept evidence where? The record keeps its name only (a face's link). Recommended: its feedback ends with the evidence as a path to the attempt's kept file (`flow._evidence_at`), since a path is that face's link, as a URL is the Desk's; built so.
