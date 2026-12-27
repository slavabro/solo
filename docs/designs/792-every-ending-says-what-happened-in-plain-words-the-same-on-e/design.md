# #792: Every ending says what happened in plain words, the same on every face: one record of why a step or run ended, one catalogue of sentences, one reader

**Design:** drafting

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
design only reads `sfactory/causes.py` (the class, kept as it is), `sfactory/excerpt.py`, `sfactory/outputs.py` and
`sfactory/agentsession.py`.

| # | File | Action | Description |
|---|---|---|---|
| 1 | `plugins/factory/sfactory/endings.py` | Create | The core, standard library only and no I/O: `Ending`, `Quote`, the codec, `Catalogue`, `Told`, `Source`. The one owner of the record's shape and of how a sentence is built from it |
| 2 | `plugins/factory/sfactory/endings.toml` | Create | The factory's catalogue as data: classes' words, sources' labels, the "what next" phrases, every kind's sentence with its names, allowed classes and a sample; support's signal sentences too |
| 3 | `plugins/factory/sfactory/endingsources.py` | Create | The adapters (agent, script, check, human, flow, engine) and the one loader of the catalogue (the factory's file plus the project's `endings.toml` in its SDLC folder); wires redaction and the bound |
| 4 | `plugins/factory/sfactory/endingscontract.py` | Create | The conformance suite every source adapter passes (a mixin for `unittest.TestCase`); owner of the suite |
| 5 | `runtime/factory_runtime/endings/__init__.py` | Create | The runtime module a product's workflows use to give the same record (the module shape, `docs/designs/modules.md` §3) |
| 6 | `runtime/factory_runtime/endings/core/__init__.py` | Create | Marks the module's core |
| 7 | `runtime/factory_runtime/endings/core/model.py` | Create | Byte-identical copy of #1 (a product installs the runtime and never the plugin); `tests/test_endings.py` holds the two equal |
| 8 | `runtime/factory_runtime/endings/testing/__init__.py` | Create | The module's test kit |
| 9 | `runtime/factory_runtime/endings/testing/conformance.py` | Create | Byte-identical copy of #4: a product's adapter runs the same suite |
| 10 | `runtime/factory_runtime/support/core/evidence.py` | Modify | `redact` becomes the one in `endings` core (it keeps its name for support's callers, with no patterns of its own) |
| 11 | `runtime/factory_runtime/testing/contract.py` | Modify | A module's core may import `factory_runtime.endings.core` (the record every module tells an ending with), as `temporal` is the one other exception |
| 12 | `docs/designs/modules.md` | Modify | Section 3 and 9 name `endings` and the one cross-import it allows |
| 13 | `plugins/factory/sfactory/runlog.py` | Modify | `end` and `finish` take the `Ending`; `output_end` loses `note`; `add_ending`; `endings_of`, `why`, `words_of`, `ending_measure` are the one reader; `reasons`/`reasons_of` go |
| 14 | `plugins/factory/sfactory/flow.py` | Modify | `_close_outputs` and `end` build the step's `Ending` through the adapters instead of joining notes; `_close`, `answer`, `_keep_words`, `_reasons`, `approval_notes`, `run_cause`, `outputs_text` read through the reader |
| 15 | `plugins/factory/sfactory/agentresult.py` | Modify | `AgentResult.last_words` and `.stated`: the client's last words and its own stated reason, read per format (claude stream and json, codex, text) |
| 16 | `plugins/factory/sfactory/flowstats.py` | Modify | `Why.reason` becomes the ending; `part_words` no longer tells the failure in the engine's vocabulary |
| 17 | `plugins/factory/sfactory/limits.py` | Modify | Passes the endings (`runlog.endings_of`) where it passed `reasons_of` |
| 18 | `plugins/factory/sfactory/doctor.py` | Modify | `checks` reads the step's ending through the reader; the prepare failure becomes a `check.failed` ending |
| 19 | `plugins/factory/sfactory/sdlc.py` | Modify | `factory sdlc check` validates the project's `endings.toml` with the same loader; `factory sdlc run` prints the ending's text |
| 20 | `plugins/factory/sfactory/reports/model.py` | Modify | A failed step's word in the task report's `states` is the reader's sentence |
| 21 | `plugins/factory/sfactory/ui/detail.py` | Modify | `ending(told)`: the one UI part (sentence, what next and what to do with its action, the source's words folded, the evidence link) |
| 22 | `plugins/factory/sfactory/ui/html.py` | Modify | The part's styles, from tokens only |
| 23 | `engine/engine/models.py` | Modify | `FlowStepInput.problem` becomes `ending` (a plain dict of the record); `StepResult` carries `ending` |
| 24 | `engine/engine/workflows/flow.py` | Modify | The workflow builds the engine's own endings from the typed Temporal failure (never its text) and passes the record on; versioned with `workflow.patched` |
| 25 | `engine/engine/activities/agent.py` | Modify | A non-zero exit, a signal, a budget stop raise `ApplicationError` carrying the agent's ending in `details` |
| 26 | `engine/engine/activities/flows.py` | Modify | `flow_end`, `flow_close`, the handover step write endings; the engine log line says the sentence |
| 27 | `engine/engine/ops.py` | Modify | `run_outputs`, the run read and `resume_preview` carry `why` (the reader's value) and drop the raw note; `ending_measure` |
| 28 | `engine/engine/api.py` | Modify | A read `endings` (the catalogue, with each kind's sample) and a read `ending-measure`; the run reads carry `why` |
| 29 | `engine/engine/desk/pages.py` | Modify | The run page's "Why:" line and its `output_html` note become the one part |
| 30 | `engine/engine/desk/figures.py` | Modify | `attempt_lost` no longer says a failure; the "Lost" words keep naming time only |
| 31 | `engine/engine/desk/overview.py` | Modify | A failed run's problem row is the one part; the measure shows as a figure |
| 32 | `engine/engine/desk/design_page.py` | Modify | A sample of the part for every kind of the catalogue |
| 33 | `engine/engine/support/catalog.py` | Modify | `READS` loses its `says` lambdas: each kind's sentence is a catalogue entry |
| 34 | `engine/engine/support/service.py` | Modify | A run's line in the case's evidence is the reader's sentence and its quote |
| 35 | `engine/engine/support/steps.py` | Modify | `answer` reads the person's words through the reader |
| 36 | `engine/engine/support/adapters.py` | Modify | `EngineOperator` returns the `support.not_done` ending when an operation cannot be done |
| 37 | `tests/test_endings.py` | Create | The core: codec, catalogue loading, sentence rules, legacy rows, the copy check |
| 38 | `tests/test_endings_sources.py` | Create | Every adapter passes the conformance suite; the catalogue and the adapters agree |
| 39 | `tests/test_endings_real_failures.py` | Create | Replays the real failures through the adapters and the reader |
| 40 | `tests/fixtures/endings/real_failures.json` | Create | The frozen rows: facts, today's text, the expected kind and sentence |
| 41 | `tests/test_one_reader.py` | Create | Guard: only `runlog.py` reads the stored record |
| 42 | `tests/test_runlog.py` | Modify | The writer takes the record; a failed step without one is refused; a row written before it reads as legacy |
| 43 | `runtime/tests/test_endings_module.py` | Create | The module contract on the real package, the conformance suite on an in-memory source |
| 44 | `engine/tests/test_endings_faces.py` | Create | One sentence on every face; one sample for every kind; the measure; support reads the record |
| 45 | `tests/test_agentresult.py` | Modify | `last_words` and `stated` in every format; never raises |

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
| `flow.cause_line` and `failure_lines` | Unchanged: the script adapter's `line` fact is `cause_line`'s output |
| `causes.py` | Unchanged: the class still decides routing |

### Where it lives (the point 2 question)

`plugins/factory` is standard library only and installed with no runtime; a product installs `factory-runtime` and never
the plugin; the engine imports both. So one pure file has to be importable from both, and the module rule forbids
support importing another module. The core is therefore one standard-library file, owned by
`plugins/factory/sfactory/endings.py`, and the runtime holds a byte-identical copy as the core of a new module
`factory_runtime.endings`, with a test that fails, with the `cp` command in its message, when they differ. That copy is
the one a reviewer is asked to accept (`principles.one-owner`: a copy that cannot be avoided, with its check). Support's
core does not import it as a sibling module: the contract allows the one exception (#11), because the record every
module tells an ending with is not a second module of its own kind but the shared base, as `temporal` is. Support's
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
  said      the source's own words, redacted and bounded, with `by`: who said them (agent, command, person, …)
  evidence  the NAME of a kept file of the step attempt holding the whole of it (a link on a face, never a path)
  also      the other facts of the same end, each a full Ending without its own `also` (a step can fail to commit
            and to make a file)
```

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
[source.agent]   label = "The agent's last words"
[next.again_running]  says = "Started again at {at}; it is running."
[[kind]] id = "agent.exited"  source = "agent"  classes = ["world"]  names = ["step"]  quotes = true
         says = "{step} stopped by {whose}."
```

The factory's `endings.toml` ships every kind below; a project's `<sdlc dir>/endings.toml` adds kinds of its own (an id
not taken, the same fields) and is validated by `factory sdlc check` with the loader the engine uses. A kind a project
adds is data and gets its sample on `/design` like the factory's. A sentence is built only from `names`, the class'
`whose` and the catalogue: never from the source's words.

### The kinds in the real record

The 90 steps of 20 to 27 Dec that `runs.v5.db` holds as failed or interrupted today (97 when the ask was written; the
fixture freezes the rows it is built from, #40) fall into these shapes. "Today" is the recorded text; the sentence is
what the catalogue says for the record the adapter would have set.

| Kind | Today | Sentence (the source's words quoted below it) | Rows |
|---|---|---|---|
| `check.failed` | `` `factory step bar` failed (exit 1): factory step bar: 2 findings … `` | At Review bar, this check was not met: the review's findings stand at the bar. Command's words: "2 findings at the review's bar (blocking, major)…" | most, in the 20+12+10+7+… rows of a script step's check |
| `check.unavailable` | `` `factory look …` failed (exit 75): factory look: the app exited (1) before it answered `` | At Look again, the check "the page looks right" could not run: something outside the change kept it from its work. | 3 |
| `check.stopped` | `` `factory pr checks …` failed (exit -15) `` | At Checks, the check "the pull request's checks pass" was stopped from outside. | 2 |
| `step.missing_file` | `did not make build.md` | Build did not leave build.md, which it must make. | 9 |
| `agent.exited` | `AgentFailed: the agent exited with 1; output /Users/…` | Build stopped by something outside the change. Agent's last words: "You've hit your weekly limit · resets Dec 29 at 11am (Asia/Jerusalem)" | 4 |
| `agent.over_budget` | `AgentOverBudget: the agent ran past its 15-minute budget and was stopped; what it did is in /Users/…` | Report used up the time you allowed (15 minutes) and was stopped. | 3 |
| `agent.refused` | `the agent was refused 1 command it needed, so the step cannot have done its work; to allow them add …` | Docs was refused commands it needed, so it could not do its work. Client's words: the refused commands | 1 |
| `agent.changed_rules` | `the step changed the project's rules, which no step may: .factory.toml` | Build changed the project's rules, which no step may. Files: .factory.toml | 1 |
| `engine.silent` | `activity Heartbeat timeout` | Build went silent: the engine heard nothing from it, so it was taken as lost. | 3 |
| `engine.slept` (interrupted) | no class, an empty or Temporal note | The machine slept from 02:10 to 07:40 while Build ran, so it was cut short. | in the 22 with no class |
| `engine.between_steps` | `no step failed: the engine failed the run between steps` | The engine stopped the run between steps; no step is at fault. | 1 |
| `engine.out_of_time` | `Not enough time to schedule next retry before activity ScheduleToClose timeout` | Build could not be tried again in the time it had. | seen in the run notes |
| `ending.legacy` | any row written before this change | Build ended failed; it was recorded before endings had sentences. As recorded: "…" | every old row |

A row for each remaining kind (`script.reported`, `human.changes`, `human.rejected`, `person.noted`, `handover.said`,
`flow.inner`, `run.stopped`, `support.not_done`, the signal kinds, `ending.fallback`) is in `endings.toml` with its
sample and appears on `/design`.

### The adapters (point 3)

Each adapter is `Source[Fact]`: `ending(fact) -> Ending`, declares `id` and `kinds`, never raises, takes its own typed
fact that the caller builds from what it holds.

| Source | Fact (set by code at the failure) | Kinds | The source's words |
|---|---|---|---|
| agent | `AgentFact(step, how, code, last_words, stated, minutes, files, evidence)`; `how` is one of exited, signalled, over_budget, no_result, refused, changed_rules, set by `activities/agent.py` where each is raised | `agent.*` | `AgentResult.last_words` (what the client's final `result` event says; its `api_error` text when the text is empty), read per format in `agentresult.py`; the refused commands; the changed files |
| script | `ScriptFact(step, word, cls, line, evidence)` | `script.reported` | the output line `flow.cause_line` names |
| check | `CheckFact(step, check, code, cls, line, evidence)`; `check` is the action's declared `name` when it has one, else the step's name; never the command | `check.failed`, `check.timed_out`, `check.stopped`, `check.unavailable` (`causes.stopped`, `causes.TIMED_OUT`, `causes.TEMPFAIL` pick the kind) | the same line |
| human | `HumanFact(step, outcome, note)` | `human.changes`, `human.rejected`, `person.noted` | the person's own note |
| flow | `InnerFact(step, flow, inner: Ending)` | `flow.inner` with `also=(inner,)` | the inner run's own record, carried up |
| engine | `EngineFact(step, how, since, until, run)`; `how` from the typed Temporal failure (`TimeoutError.type`, `ApplicationError.type`), `since` and `until` from `sleeps` | `engine.*` | none: what the engine knows is in `names` |
| support | `OperatorFact(operation, says)` | `support.not_done` | what the operator says |

The step's end composes them: `flow._close_outputs` builds the primary ending by the precedence the code has today
(the script's check, then the missing file, then the commit) and puts the rest in `also`; the session note
(`agentsession.how`) rides in `names["session"]` and is shown in the folded detail, not in the sentence.

### Writers and the one reader

`runlog.end(run_id, result, …, cause, ending)`: a step ending `failed` or `interrupted` must bring an `Ending`
(`RunLogError` otherwise), and the step row and the record are written in one transaction. `runlog.add_ending(run_id,
seq, ending)` is the second public writer, for words kept after the step ended (a person's note at an answer, a
handover's line). `output_end` no longer accepts `note`. `finish(run_id, result, says=Ending|None)` stores the run's.
`cause` stays the class word (and a block's reported word): routing is unchanged.

The reader is `runlog.why(run, seq=None) -> endings.Told`. Its parts:

- the sentence, from the catalogue entry, names, and the class' `whose`;
- what happened next, derived: a later attempt of the step (open: "Started again at 17:28; it is running."; ended ok;
  ended failed again), else the run held or waiting (`wait_of`, `holds_words`), else the run ended (resumable, or
  "start a new run");
- what the person can do: `flow-resume` where `runlog.resumable`, with its run id, drawn as the same button task 788
  places; "Nothing for you to do." only when the run is going on by itself;
- the quote, labelled by its source, folded on a face; the evidence name for the kept-file link.

`runlog.endings_of(run_ids)` is the batch form (the ruler reads a window), `runlog.words_of(run)` gives only a person's
words (what `approval_notes`, `_reasons` and `streak` use). The rules that keep it true:

- **The sentence is built only from facts code holds**, never from parsing the source's words.
- **Nothing decides behaviour from the sentence or the quote.** Routing stays on the class. The repeated-failure keys:
  a step's `_failed_again` is untouched (it keys on `failure_cause`'s text, as now); a run's `flow.run_cause` becomes
  `cause_key(class, said text, facts={"kind": …, **names})`: the same normalised-words identity as today plus the kind
  and the names, so two runs fail "the same way" exactly when they did before and a typed difference also separates
  them. It compares for equality; it never reads meaning.
- **A failure with no entry** is `ending.fallback`: "{step} ended, and the system has no sentence for how", with the
  quote, counted by kind.

### The measure

`runlog.ending_measure(project, since)` counts ended failed or interrupted steps: with a record, complete (the kind is
in the catalogue, its class allowed, every name present, a quote where the kind says one is due), fallback by kind,
legacy. It is the `ending-measure` read of the one table (the CLI's `factory engine get ending-measure`, the API) and a
figure on the overview (rule 12).

### The faces

One UI part, `ui.detail.ending(told)`: a callout with the sentence first (the status mark carries the tone, never
colour alone), then the next and what to do with the action's button beside it, then the quote in a `details` fold
labelled "The agent's last words", then the evidence link. The run page, the overview's problem row, the task page's
step rows and the report's `states` use it; the CLI prints `told.text()`. `/design` draws it for every catalogue entry
from its `sample`. Phone width: it is one column of text blocks; the fold keeps a long quote from widening the page.

### Transport through Temporal

An activity raises `ApplicationError(message, type=…, details=[ending_dict])`; the message stays a developer's line.
The workflow reads `e.cause.details` when the cause is an `ApplicationError` with an ending, and otherwise builds the
engine's own ending from the failure's **type** (a heartbeat timeout is `TimeoutError.type ==
TimeoutType.HEARTBEAT` → `engine.silent`; a schedule-to-close timeout → `engine.out_of_time`), never from its text.
`FlowStepInput.ending` replaces `problem`; the workflow change is behind `workflow.patched("ending-record")`, an
execution begun before keeps its histories' `problem` and is told as legacy, and a replay of a recorded history is in
the test plan.

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Store | Envelope in the two existing TEXT columns, no `runs.v6` | A new version deletes v5's history; the ask requires old rows to display |
| Where the core lives | One stdlib file in the plugin plus a checked copy as the runtime's `endings` core | The plugin is stdlib-only and installed without the runtime; a product installs the runtime without the plugin; modules cannot import each other, so the base is the one allowed exception |
| Support's sentences | Catalogue entries; `Kind.says` stays a port the engine fills | Support's core keeps its shape; the sentence has one owner |
| Class | Unchanged, still decides routing | The ask keeps it; `cause` is routing, `cls` is the record's copy of the same fact set at the same place |
| Bound of the quote | The project's `[logs] excerpt_lines` through `excerpt.excerpt` | An existing setting for exactly this; no new number |
| Redaction | `evidence.redact`'s patterns, owned by the core | The quote is the new place a credential could land |
| Old rows | `ending.legacy`, text as recorded, counted, never parsed | Parsing words is what the ask forbids |
| Project kinds | `<sdlc dir>/endings.toml` | The project's rules folder holds its own data like blocks; a settings key would need a face change per `test_every_face` |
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


class CatalogueError(ValueError):
    """A catalogue that cannot be used: a duplicate id, a hole its entry does not declare, an unknown class."""


@dataclass(frozen=True)
class Quote:
    """The source's own words: verbatim, redacted and bounded, and who said them (a `[source.*]` of the catalogue)."""

    text: str
    by: str

    @classmethod
    def of(cls, text: str, by: str, shorten: Callable[[str], str]) -> Quote | None:
        said = shorten(redact(text.strip())).strip()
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


def redact(text: str) -> str:
    """The text with what looks like a credential taken out."""
    for pattern in _SECRETS:
        text = pattern.sub(HIDDEN, text)
    return _NAMED.sub(lambda m: m.group(1) + HIDDEN, text)


def _plain(e: Ending) -> dict[str, Any]:
    return {"kind": e.kind, "cls": e.cls, "names": dict(e.names),
            "said": None if e.said is None else {"text": e.said.text, "by": e.said.by},
            "evidence": e.evidence, "also": [_plain(a) for a in e.also]}


def encode(e: Ending) -> str:
    """The text the run log keeps in the column that held free text."""
    return json.dumps({ENVELOPE: VERSION, **_plain(e)}, ensure_ascii=False)


def _of(data: Mapping[str, Any]) -> Ending:
    said = data.get("said")
    return Ending(str(data["kind"]), str(data.get("cls", "")), {str(k): str(v) for k, v in data.get("names", {}).items()},
                  Quote(str(said["text"]), str(said["by"])) if isinstance(said, dict) else None,
                  str(data.get("evidence", "")), tuple(_of(a) for a in data.get("also", ())))


def decode(text: str) -> Ending | None:
    """The record in a stored value; None when it is not one (a row written before the record)."""
    try:
        data = json.loads(text)
        return _of(data) if isinstance(data, dict) and data.get(ENVELOPE) == VERSION else None
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def legacy(text: str, cls: str, names: Mapping[str, str]) -> Ending:
    """A row written before the record: its text, as recorded, quoted and never read."""
    return Ending(LEGACY, cls, names, Quote(text.strip(), "recorded") if text.strip() else None)


@dataclass(frozen=True)
class Entry:
    id: str
    says: str
    source: str
    classes: tuple[str, ...]
    names: tuple[str, ...]
    quotes: bool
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
    """What a person can do: an action of the one table (engine/api.py) with its fields, and its words."""

    action: str
    fields: Mapping[str, str]
    says: str


@dataclass(frozen=True)
class Told:
    """What a face shows for one ending. The same value on every face; `text()` is the terminal's."""

    kind: str
    sentence: str
    next: str
    you: str
    can_do: tuple[Do, ...]
    quote: str
    by: str
    evidence: str
    also: tuple[str, ...]
    complete: bool
    fell_back: bool

    def as_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "sentence": self.sentence, "next": self.next, "you": self.you,
                "can_do": [{"action": d.action, "fields": dict(d.fields), "says": d.says} for d in self.can_do],
                "quote": self.quote, "by": self.by, "evidence": self.evidence, "also": list(self.also),
                "complete": self.complete, "fell_back": self.fell_back}

    def text(self) -> str:
        lines = [self.sentence, " ".join(x for x in (self.next, self.you) if x)]
        lines += [f"{self.by}: “{self.quote}”"] if self.quote else []
        lines += [f"Also: {a}" for a in self.also]
        return "\n".join(line for line in lines if line)


class Catalogue:
    """The sentences: the factory's table and a project's beside it. Loaded from parsed TOML by the caller."""

    def __init__(self, tables: Iterable[Mapping[str, Any]]) -> None:
        self.whose: dict[str, str] = {}
        self.source: dict[str, str] = {}
        self.next: dict[str, str] = {}
        self.do: dict[str, str] = {}
        self.you: dict[str, str] = {}
        self.entries: dict[str, Entry] = {}
        for table in tables:
            self.whose.update({k: str(v["whose"]) for k, v in table.get("class", {}).items()})
            self.source.update({k: str(v["label"]) for k, v in table.get("source", {}).items()})
            self.next.update({k: str(v["says"]) for k, v in table.get("next", {}).items()})
            self.do.update({k: str(v["says"]) for k, v in table.get("do", {}).items()})
            self.you.update({k: str(v) for k, v in table.get("you", {}).items()})
            for raw in table.get("kind", ()):
                self._add(raw)

    def _add(self, raw: Mapping[str, Any]) -> None:
        entry = Entry(str(raw["id"]), str(raw["says"]), str(raw["source"]), tuple(raw.get("classes", ())),
                      tuple(raw.get("names", ())), bool(raw.get("quotes", False)),
                      {str(k): str(v) for k, v in raw.get("sample", {}).items()}, str(raw.get("sample_said", "")))
        if entry.id in self.entries:
            raise CatalogueError(f"kind `{entry.id}` is declared twice")
        holes = {name for _, name, _, _ in string.Formatter().parse(entry.says) if name}
        if unknown := holes - {*entry.names, "whose"}:
            raise CatalogueError(f"kind `{entry.id}`: its sentence uses {sorted(unknown)} that it does not declare")
        if "whose" in holes and not entry.classes:
            raise CatalogueError(f"kind `{entry.id}`: `{{whose}}` needs a class the kind declares")
        if unknown := set(entry.classes) - set(self.whose):
            raise CatalogueError(f"kind `{entry.id}`: unknown classes {sorted(unknown)}")
        self.entries[entry.id] = entry

    def sentence(self, e: Ending, fill: Mapping[str, str] | None = None) -> tuple[str, bool, bool]:
        """(the sentence, the kind was not in the catalogue, the record is complete)."""
        entry = self.entries.get(e.kind)
        if entry is None:
            return self.entries[FALLBACK].says.format(step=e.names.get("step", "A step"), whose=""), True, False
        names = {**{n: "" for n in entry.names}, **e.names, **(fill or {})}
        words = entry.says.format(whose=self.whose.get(e.cls, ""), **names)
        complete = (set(entry.names) <= {k for k, v in e.names.items() if v} and (not entry.classes or e.cls in entry.classes)
                    and (e.said is not None or not entry.quotes))
        return words, False, complete

    def told(self, e: Ending, nxt: Next | None = None, can_do: Iterable[Do] = (),
             when: Callable[[str], str] = str) -> Told:
        """Everything a face shows for `e`; `when` says a time as the face does."""
        words, fell_back, complete = self.sentence(e)
        later = ""
        if nxt is not None and nxt.state in self.next:
            later = self.next[nxt.state].format(at=when(nxt.at), what=nxt.what, result=nxt.result)
        doing = tuple(can_do)
        you = (self.you["can"] + " " + "; ".join(d.says for d in doing)) if doing else self.you.get("nothing", "")
        quote = e.said.text if e.said else ""
        by = self.source.get(e.said.by, e.said.by) if e.said else ""
        return Told(e.kind, words, later, you, doing, quote, by, e.evidence,
                    tuple(self.sentence(a)[0] for a in e.also), complete, fell_back)


F = TypeVar("F", contravariant=True)


class Source(Protocol[F]):
    """One kind of source of an ending. It takes the typed fact its caller holds where the ending happens, returns the
    record, and never raises. It reads the source's words only to quote them."""

    id: str
    kinds: tuple[str, ...]

    def ending(self, fact: F) -> Ending: ...
```

```toml
# plugins/factory/sfactory/endings.toml
# The factory's catalogue of sentences: the one list. A project adds its own kinds in its SDLC folder's endings.toml.
# A sentence is built from the kind's names and the class' `whose` only; the source's words are quoted beside it.

[class.world]
whose = "something outside the change"
[class.budget]
whose = "the time you allowed"
[class.contract]
whose = "how the step is set up"
[class.change]
whose = "the change itself"

[source.agent]
label = "The agent's last words"
[source.command]
label = "What the command said"
[source.client]
label = "What the agent's client reported"
[source.person]
label = "Your words"
[source.operator]
label = "What the operation said"
[source.recorded]
label = "As recorded"
[source.signal]
label = "What the signal carried"

[you]
nothing = "Nothing for you to do."
can = "You can:"

[next.again_running]
says = "Started again at {at}; it is running."
[next.again_passed]
says = "Tried again at {at} and it passed."
[next.again_failed]
says = "Tried again at {at} and it ended badly again."
[next.held]
says = "The run is held: {what}."
[next.resumable]
says = "The run stopped here."
[next.ended]
says = "The run ended {result}."

[do.flow-resume]
says = "Resume from this step"

[[kind]]
id = "agent.exited"
source = "agent"
classes = ["world"]
names = ["step"]
quotes = true
says = "{step} stopped by {whose}."
sample = { step = "Build" }
sample_said = "You've hit your weekly limit · resets Dec 29 at 11am (Asia/Jerusalem)"

[[kind]]
id = "agent.signalled"
source = "agent"
classes = ["world"]
names = ["step"]
says = "{step} was stopped before it finished, by {whose}."
sample = { step = "Build" }

[[kind]]
id = "agent.over_budget"
source = "agent"
classes = ["budget"]
names = ["step", "minutes"]
says = "{step} used up the time you allowed ({minutes} minutes) and was stopped."
sample = { step = "Report", minutes = "15" }

[[kind]]
id = "agent.no_result"
source = "agent"
classes = ["contract"]
names = ["step"]
says = "{step} ended without saying whether it was done."
sample = { step = "Design" }

[[kind]]
id = "agent.refused"
source = "client"
classes = ["contract"]
names = ["step"]
quotes = true
says = "{step} was refused commands it needed, so it could not do its work."
sample = { step = "Docs" }
sample_said = "Bash(export FACTORY_RUN=1 *)"

[[kind]]
id = "agent.changed_rules"
source = "client"
classes = ["change"]
names = ["step"]
quotes = true
says = "{step} changed the project's rules, which no step may."
sample = { step = "Build" }
sample_said = ".factory.toml"

[[kind]]
id = "step.missing_file"
source = "command"
classes = ["change"]
names = ["step", "files"]
says = "{step} did not leave {files}, which it must make."
sample = { step = "Build", files = "build.md" }

[[kind]]
id = "check.failed"
source = "command"
classes = ["change", "world"]
names = ["step", "check"]
quotes = true
says = "At {step}, this check was not met: {check}."
sample = { step = "Review bar", check = "the review's findings are within the bar" }
sample_said = "2 findings at the review's bar (blocking, major)"

[[kind]]
id = "check.timed_out"
source = "command"
classes = ["change", "world"]
names = ["step", "check"]
says = "At {step}, the check “{check}” did not finish in its time and was stopped."
sample = { step = "Verify", check = "the tests of what the change touched pass" }

[[kind]]
id = "check.stopped"
source = "command"
classes = ["world"]
names = ["step", "check"]
says = "At {step}, the check “{check}” was stopped from outside."
sample = { step = "Checks", check = "the pull request's checks pass" }

[[kind]]
id = "check.unavailable"
source = "command"
classes = ["world"]
names = ["step", "check"]
quotes = true
says = "At {step}, the check “{check}” could not run: {whose} kept it from its work."
sample = { step = "Look again", check = "the pages look right" }
sample_said = "the app exited (1) before it answered"

[[kind]]
id = "script.reported"
source = "command"
classes = ["change"]
names = ["step", "word"]
quotes = true
says = "{step} reported “{word}”."
sample = { step = "Merge", word = "conflict" }
sample_said = "CONFLICT in docs/BACKLOG.md"

[[kind]]
id = "human.changes"
source = "person"
names = ["step"]
quotes = true
says = "You asked for changes at {step}."
sample = { step = "Approve the design" }
sample_said = "Split it in two"

[[kind]]
id = "human.rejected"
source = "person"
names = ["step"]
quotes = true
says = "You turned down {step}."
sample = { step = "Approve the design" }
sample_said = "Not now"

[[kind]]
id = "person.noted"
source = "person"
names = ["step", "outcome"]
quotes = true
says = "You answered {step}: {outcome}."
sample = { step = "Approve the design", outcome = "approved" }
sample_said = "Go ahead, but keep it small"

[[kind]]
id = "handover.said"
source = "command"
names = ["step"]
quotes = true
says = "{step} handed work over."
sample = { step = "Hand over" }
sample_said = "started 2 runs, held back 1"

[[kind]]
id = "flow.inner"
source = "command"
classes = ["change", "world", "budget", "contract"]
names = ["step", "flow"]
says = "{step} ran {flow}, and that run did not finish: {whose}."
sample = { step = "Deliver", flow = "Feature delivery" }

[[kind]]
id = "engine.silent"
source = "command"
classes = ["world"]
names = ["step"]
says = "{step} went silent: the engine heard nothing from it, so it was taken as lost."
sample = { step = "Build" }

[[kind]]
id = "engine.out_of_time"
source = "command"
classes = ["world"]
names = ["step"]
says = "{step} could not be tried again in the time it had."
sample = { step = "Build" }

[[kind]]
id = "engine.slept"
source = "command"
names = ["step", "from", "to"]
says = "The machine slept from {from} to {to} while {step} ran, so it was cut short."
sample = { step = "Build", from = "02:10", to = "07:40" }

[[kind]]
id = "engine.between_steps"
source = "command"
classes = ["world"]
names = []
says = "The engine stopped the run between steps; no step is at fault."

[[kind]]
id = "run.stopped"
source = "person"
names = ["who"]
quotes = true
says = "The run was stopped by {who}."
sample = { who = "you" }
sample_said = "A newer run replaces it"

[[kind]]
id = "support.not_done"
source = "operator"
names = ["operation"]
quotes = true
says = "{operation} could not be done."
sample = { operation = "Try the run again" }
sample_said = "the run's worktree is gone"

[[kind]]
id = "ending.legacy"
source = "recorded"
names = ["step", "result"]
quotes = false
says = "{step} ended {result}; it was recorded before endings had sentences."
sample = { step = "Build", result = "failed" }
sample_said = "AgentFailed: the agent exited with 1"

[[kind]]
id = "ending.fallback"
source = "command"
names = ["step"]
quotes = true
says = "{step} ended, and the system has no sentence for how."
sample = { step = "Build" }
sample_said = "whatever the source said"

# a signal support raises, keyed by its event: the same catalogue, the engine's composition root fills the names
[[kind]]
id = "run.failed"
source = "signal"
names = ["flow", "on"]
says = "{flow} failed{on}"
sample = { flow = "Feature delivery", on = " on #784" }

[[kind]]
id = "run.stuck"
source = "signal"
names = ["flow", "on"]
says = "{flow} is stuck{on}"
sample = { flow = "Feature delivery", on = " on #784" }

[[kind]]
id = "run.again"
source = "signal"
names = ["flow", "on"]
says = "{flow} failed the same way again{on}"
sample = { flow = "Feature delivery", on = " on #784" }

[[kind]]
id = "schedule.paused"
source = "signal"
names = ["flow", "on"]
says = "{flow} is paused after repeated failures{on}"
sample = { flow = "Feature delivery", on = " on #784" }

[[kind]]
id = "ci.failed"
source = "signal"
names = ["workflow", "branch"]
says = "CI workflow {workflow} failed on {branch}"
sample = { workflow = "ci", branch = "main" }

[[kind]]
id = "ci.branch_failed"
source = "signal"
names = ["workflow", "branch"]
says = "CI workflow {workflow} failed on {branch}"
sample = { workflow = "ci", branch = "a branch" }

[[kind]]
id = "pr.conflicted"
source = "signal"
names = ["pr"]
says = "Pull request #{pr} conflicts with the default branch"
sample = { pr = "812" }

[[kind]]
id = "pr.behind"
source = "signal"
names = ["pr"]
says = "Pull request #{pr} is behind the default branch"
sample = { pr = "812" }

[[kind]]
id = "production.down"
source = "signal"
names = ["instance", "environment", "health"]
says = "{instance} in {environment} is {health}"
sample = { instance = "api", environment = "production", health = "down" }

[[kind]]
id = "production.degraded"
source = "signal"
names = ["instance", "environment", "health"]
says = "{instance} in {environment} is {health}"
sample = { instance = "api", environment = "production", health = "degraded" }

[[kind]]
id = "rollout.failed"
source = "signal"
names = ["instance", "environment"]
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
    return endings.decode(stored) or endings.legacy(stored, causes.class_of(row.cause),
                                                    {"step": row.step, "result": row.result or ""})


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
    cat = endingsources.catalogue(Path(run.root))
    row = next((s for s in run.steps if s.seq == seq), None) if seq is not None else _failed_step(run)
    if seq is None and run.says:
        ending: endings.Ending | None = _read_says(run)
    elif row is not None:
        ending = endings_of([run.id]).get((run.id, row.seq))
    elif run.result == "failed":
        ending = endings.Ending("engine.between_steps", WORLD)
    else:
        return None
    if ending is None:
        return None
    return cat.told(ending, _next(run, row), _can_do(run), when=_when)


def _failed_step(run: Run) -> StepRow | None:
    return next((s for s in reversed(run.steps) if s.result in ("failed", "interrupted")), None)


def _next(run: Run, row: StepRow | None) -> endings.Next:
    """What came after, from the run log alone."""
    later = next((s for s in run.steps if row and s.seq > row.seq and s.step == row.step), None)
    if later is not None:
        state = "again_running" if not later.ended else "again_passed" if later.result in ("ok", "approved") else "again_failed"
        return endings.Next(state, at=later.begun)
    if not run.ended:
        return endings.Next("held", what=holds_words(run.held, run.data)) if run.held else endings.Next("")
    return endings.Next("resumable") if resumable(run) else endings.Next("ended", result=run.result or "")


def _can_do(run: Run) -> tuple[endings.Do, ...]:
    return (endings.Do("flow-resume", {"run": run.id}, "Resume from this step"),) if run.executor == "engine" and resumable(run) else ()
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
once, as `Quote.of` takes them."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from . import causes, endings, excerpt

HERE = Path(__file__).with_name("endings.toml")
PROJECT_FILE = "endings.toml"  # in the project's SDLC folder


def catalogue(root: Path, sdlc_dir: Path | None = None) -> endings.Catalogue:
    """The factory's catalogue with the project's beside it (`sdlc_dir`: its SDLC folder, when it has one)."""
    tables = [tomllib.loads(HERE.read_text())]
    if sdlc_dir is not None and (own := sdlc_dir / PROJECT_FILE).is_file():
        tables.append(tomllib.loads(own.read_text()))
    return endings.Catalogue(tables)


def shorten_to(lines: int, name: str):
    """The bound of a quote: the project's `[logs] excerpt_lines`, as the logs are cut; `name` is where the whole is."""
    return lambda text: excerpt.excerpt(text, lines, name)


@dataclass(frozen=True)
class AgentFact:
    step: str
    how: str  # exited | signalled | over_budget | no_result | refused | changed_rules
    last_words: str = ""
    stated: str = ""
    minutes: str = ""
    listed: str = ""  # the refused commands, or the changed files
    lines: int = 40
    evidence: str = ""


class AgentSource:
    id = "agent"
    kinds = ("agent.exited", "agent.signalled", "agent.over_budget", "agent.no_result", "agent.refused",
             "agent.changed_rules")
    CLASS = {"exited": causes.WORLD, "signalled": causes.WORLD, "over_budget": causes.BUDGET,
             "no_result": causes.CONTRACT, "refused": causes.CONTRACT, "changed_rules": causes.CHANGE}

    def ending(self, fact: AgentFact) -> endings.Ending:
        kind = f"agent.{fact.how}" if f"agent.{fact.how}" in self.kinds else endings.FALLBACK
        shorten = shorten_to(fact.lines, fact.evidence)
        if fact.how in ("refused", "changed_rules"):
            said = endings.Quote.of(fact.listed, "client", shorten)
        else:
            said = endings.Quote.of(fact.last_words or fact.stated, "agent", shorten)
        names = {"step": fact.step, **({"minutes": fact.minutes} if fact.how == "over_budget" else {})}
        return endings.Ending(kind, self.CLASS.get(fact.how, causes.WORLD), names, said, fact.evidence)


@dataclass(frozen=True)
class CheckFact:
    step: str
    check: str  # the action's declared name when it has one, else the step's name: never the command
    code: int
    cls: str
    line: str = ""  # flow.cause_line of its output
    lines: int = 40
    evidence: str = ""


class CheckSource:
    id = "check"
    kinds = ("check.failed", "check.timed_out", "check.stopped", "check.unavailable")

    def ending(self, fact: CheckFact) -> endings.Ending:
        kind = ("check.timed_out" if fact.code == causes.TIMED_OUT else "check.stopped" if causes.stopped(fact.code)
                else "check.unavailable" if fact.code == causes.TEMPFAIL else "check.failed")
        said = endings.Quote.of(fact.line, "command", shorten_to(fact.lines, fact.evidence))
        return endings.Ending(kind, fact.cls, {"step": fact.step, "check": fact.check}, said, fact.evidence)


@dataclass(frozen=True)
class HumanFact:
    step: str
    outcome: str  # changes | rejected | the outcome of an approval
    note: str = ""
    lines: int = 40


class HumanSource:
    id = "human"
    kinds = ("human.changes", "human.rejected", "person.noted")

    def ending(self, fact: HumanFact) -> endings.Ending:
        kind = {"changes": "human.changes", "rejected": "human.rejected"}.get(fact.outcome, "person.noted")
        said = endings.Quote.of(fact.note, "person", shorten_to(fact.lines, ""))
        return endings.Ending(kind, "", {"step": fact.step, "outcome": fact.outcome}, said)


@dataclass(frozen=True)
class InnerFact:
    step: str
    flow: str
    inner: endings.Ending


class FlowSource:
    id = "flow"
    kinds = ("flow.inner",)

    def ending(self, fact: InnerFact) -> endings.Ending:
        flat = endings.Ending(fact.inner.kind, fact.inner.cls, fact.inner.names, fact.inner.said, fact.inner.evidence)
        return endings.Ending("flow.inner", fact.inner.cls, {"step": fact.step, "flow": fact.flow}, None,
                              fact.inner.evidence, (flat,))


@dataclass(frozen=True)
class EngineFact:
    step: str
    how: str  # silent | out_of_time | slept | between_steps
    since: str = ""
    until: str = ""


class EngineSource:
    id = "engine"
    kinds = ("engine.silent", "engine.out_of_time", "engine.slept", "engine.between_steps")

    def ending(self, fact: EngineFact) -> endings.Ending:
        kind = f"engine.{fact.how}" if f"engine.{fact.how}" in self.kinds else endings.FALLBACK
        names = {"step": fact.step, **({"from": fact.since, "to": fact.until} if fact.how == "slept" else {})}
        return endings.Ending(kind, "" if fact.how == "slept" else causes.WORLD, names)


SOURCES = (AgentSource(), CheckSource(), HumanSource(), FlowSource(), EngineSource())
```

```python
# plugins/factory/sfactory/endingscontract.py
"""The suite every source adapter passes (engineering rules §2: the generic interface and its contract tests before the
first implementation). A subclass is a `unittest.TestCase` that sets `source`, `catalogue` and `cases`, with this as a
mixin. A case holds a fact, what it must give, the words inside it, and how to make the same fact with other words."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from . import endings

SECRET = "ghp_" + "a1b2c3d4e5f6a7b8c9d0e1f2"


@dataclass(frozen=True)
class Case:
    name: str
    fact: Any
    kind: str
    cls: str
    names: Mapping[str, str]
    words: str
    reword: Callable[[Any, str], Any]


class SourceContract:
    source: endings.Source[Any]
    catalogue: endings.Catalogue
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

    def test_its_words_are_the_sources_verbatim_redacted_and_never_a_path(self) -> None:
        for case in self.cases:
            if not case.words:
                continue
            with self.subTest(case.name):
                got = self.source.ending(case.reword(case.fact, f"{case.words} {SECRET}"))
                self.assertIsNotNone(got.said)
                assert got.said is not None
                self.assertNotIn(SECRET, got.said.text)
                self.assertIn(case.words.strip().splitlines()[0], got.said.text)
                self.assertNotIn("/", got.evidence)

    def test_it_never_raises_on_empty_or_odd_words(self) -> None:
        for case in self.cases:
            for words in ("", "\x00\n\n", "x" * 100_000):
                self.source.ending(case.reword(case.fact, words))
```

```python
# engine/engine/activities/agent.py  (the two raises that carry the agent's own ending; the rest of the function is as it is)
from sfactory import endingsources

    if stop == "signal":  # not the agent's own failure, worth a retry
        said = endingsources.AgentSource().ending(endingsources.AgentFact(
            inp.step_name, "signalled", evidence=runner.agent_output_name(log_path)))
        raise ApplicationError(f"the agent was stopped by signal {-code}", type="AgentInterrupted",
                               details=[endings_plain(said)])
    if code != 0:  # the agent crashed (an API error, a limit): the world's, tried again after a pause
        said = endingsources.AgentSource().ending(endingsources.AgentFact(
            inp.step_name, "exited", last_words=result.last_words, stated=result.stated, lines=wcfg.logs_excerpt_lines,
            evidence=runner.agent_output_name(log_path)))
        raise ApplicationError(f"the agent exited with {code}", type="AgentFailed", details=[endings_plain(said)])
```

```python
# engine/engine/workflows/flow.py  (where the workflow turns an activity's failure into a step's ending)
def ending_of(e: ActivityError, step: str) -> dict[str, Any]:
    """The record of a failed activity: the one the activity carried, else the engine's own, told by the failure's
    type. Never from its text."""
    cause = e.cause
    if isinstance(cause, ApplicationError) and cause.details and isinstance(cause.details[0], dict):
        return dict(cause.details[0])
    how = "silent" if isinstance(cause, TimeoutError) and cause.type == TimeoutType.HEARTBEAT else \
        "out_of_time" if isinstance(cause, TimeoutError) else "between_steps"
    return {"kind": f"engine.{how}", "cls": WORLD, "names": {"step": step}, "said": None, "evidence": "", "also": []}


# in the step loop, replacing `problem, cause = str(e.cause or e)[:500], WORLD`:
                        ending, cause = (ending_of(e, nxt.step), WORLD) if workflow.patched("ending-record") else \
                            ({}, WORLD)
```

## Principles

- principles.reuse: Reused: `causes.py`'s class, `runlog.wait_of`/`resumable`/`holds_words`, `excerpt.excerpt` and `[logs] excerpt_lines`, `evidence.redact`'s patterns, `support.toml`'s data-file pattern, `flow-resume` and its `confirm_button`, `ui.detail.callout`, the `/design` page, the module shape. New and weighed: the record type (none exists: the note is a string, `causes.py` is one word), the catalogue (support's `Kind.says` holds lambdas keyed by signal and cannot hold a step's; it joins instead of staying beside), the adapters (one per kind of source: no interface exists), the conformance suite (the repo's rule for a new port).
- principles.a-flow: A flow is unchanged and no flow, step or kind of task is named in engine code. Where an ending is set is code a step already runs; what a person can do is the existing `flow-resume` action; a project's own sentences are data in its SDLC folder.
- principles.generic: No project is named; the catalogue's kinds are about sources (an agent, a command, a person, the engine), the agent adapter reads each client's own format in `agentresult.py` and a text client reads as its last line, and nothing knows about a limit. A product gives the same record through the runtime module.
- principles.root-cause: Root cause: the reason is free text written by whichever code failed, so every reader shows what it got. The class of failure is that a typed fact has no type; the fix makes the record the only thing `runlog.end` takes, so a step cannot end badly without one, and a guard refuses a second reader. The weekly limit is the first sentence the design shows, not a case it handles.
- principles.simple: Each part traces to a Done-when item: the record (1), the catalogue (2), adapters and suite (3), reader and guard (4), part (5), measure (8), real rows (9), grow (10). Left out: a `v6` store, a rendering service, a translation layer, new agent steps, an alternative to `cause`.
- principles.prior-art: Kubernetes conditions (a machine `reason` beside a human `message`: taken as kind plus catalogue sentence; left: its free-text message as the sentence); Sentry (an issue's group is a fingerprint, never its message: taken for `facts()`/`run_cause`, left: its server-side grouping rules); Temporal's `ApplicationError` (`type` plus `details`: taken as the transport of the record, left: its message text as what a person reads); Rust's error source chains (`also` and `flow.inner` carry the inner cause up; left: the unbounded chain).
- principles.scales: A new kind is a `[[kind]]` in a TOML file with a sample; a new source is one adapter and one subclass of the suite; a project adds its own file. Nothing is a list in code: the catalogue test reads the file and the adapters' `kinds`.
- principles.a-setting: The one value that bounds the quote is the existing `[logs] excerpt_lines`; no new setting. A project's own kinds are a file, not a settings key (a key would need a face under `engine/tests/test_every_face.py`).
- principles.one-owner: The record's shape: `sfactory/endings.py` (the runtime's copy is checked equal, and why a copy cannot be avoided is above). The sentence: the catalogue. The class: `causes.py`. Redaction: `endings.redact`, which `evidence.redact` calls. The stored record: only `runlog.py` decodes it, held by `tests/test_one_reader.py`. Support's sentences: the catalogue.
- principles.one-pattern: One part, `ui.detail.ending`, from the design system's callout, details fold and button; a sample for every kind on `/design`; no page draws its own failure line. The "Lost" words keep naming time only.
- principles.decision-first: The sentence leads, then what happens next and what the person can do with its button, then the source's words in a fold, then the whole output. Method (kind, class, names) is not shown.
- principles.no-magic-values: No new threshold, timer or count. Kinds are chosen by code from typed facts (`causes.stopped`, `causes.TIMED_OUT`, `causes.TEMPFAIL`, `TimeoutError.type`); what happened next is read from the run log; the quote's bound is the existing excerpt setting; the measure counts. Tests drive nothing by time (a recorded history replay, fixed rows).
- principles.code-over-agent: Every part is code: the kinds, the sentences, the next, the measure. No agent step is added or changed; the agent's last words are quoted, never interpreted, and nothing reads them to choose a branch.

## Constraints & Verification

- Names: `endings` (core), `endingsources` (adapters, loader), `endingscontract` (suite); a catalogue kind id is `<source>.<what>` lower case with dots; a name hole is a lower-case word.
- Imports: `endings.py` and its runtime copy import the standard library only; `endingsources.py` imports `causes`, `endings`, `excerpt`; `runlog.py` imports `endings` and `endingsources` (never `flow`); no module outside `runlog.py` calls `endings.decode`, reads `outputs.note` or `runs.says`, or defines `reasons`/`reasons_of`.
- `runlog.output_end(note=…)` is an `unknown output fields` error; `runlog.end` refuses a failed or interrupted step with no `Ending` and a failed one with no class; `add_ending` refuses a step not on record.
- A kind not in the catalogue is `ending.fallback`, never an error; a catalogue that fails to load is a `CatalogueError` that `factory sdlc check` names, and the engine falls back to the factory's own file for a project whose file is broken (said once in the engine's log).
- The sentence and the quote decide nothing. `flow.run_cause` compares equality only. No code branches on `told.sentence`, `told.quote` or `ending.said`; a person's words reach an agent verbatim (`_reasons`) and never choose a route.
- Redaction is always before the bound; the bound is the project's `excerpt_lines`; the quote holds no path (the evidence is a name).
- A sentence holds no path, no backtick, no `exit N`, no error class name and no banned word of `[rules] banned`; a template's holes are declared; every entry has a sample.
- Not to do: no kind named for a limit, a provider or a project; no retry or hold keyed on an ending; no second renderer (a page that wants the sentence calls the reader); no copy of a repo file in the design folder; no new agent step.
- Errors: an adapter never raises (the suite); a decode of a damaged envelope returns None and reads as legacy; the reader returns None for a run that ended well; a run that failed with no step at fault reads `engine.between_steps` derived from state, not stored.
- Versioning: the workflow's new input field and the `workflow.patched("ending-record")` branch; an execution begun before is told as legacy.
- Old rows: they keep displaying (`ending.legacy`), counted as not complete; the measure says how many.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|---|---|---|---|
| 1 | Codec round-trips every field, `also` included; a non-envelope decodes to None | `tests/test_endings.py` | unit | `decode(encode(e)) == e`; legacy text becomes `ending.legacy` with its text as the quote |
| 2 | The catalogue file loads; every hole is declared; every entry has classes known, a sample that renders | `tests/test_endings.py` | unit | Reads `endings.toml`; a synthetic file with a duplicate id, an undeclared hole or an unknown class raises `CatalogueError` |
| 3 | Sentence rules | `tests/test_endings.py` | unit | Every rendered sample sentence: no `/`, backtick, `exit \d`, `\w+(Error|Failed|Interrupted)` or banned word of the file |
| 4 | Redaction | `tests/test_endings.py` | unit | A token in the words is hidden in the quote; `evidence.redact` gives the same as `endings.redact` on a shared fixture |
| 5 | The runtime copy equals the plugin file | `tests/test_endings.py` | unit | Reads both files; the failure message holds the `cp` command |
| 6 | Each adapter passes the suite | `tests/test_endings_sources.py` | unit | One `unittest.TestCase` per adapter with `SourceContract` and its cases (agent: each `how`; check: exit 1, 75, -15, timed out; human; flow; engine) |
| 7 | Catalogue and adapters agree | `tests/test_endings_sources.py` | unit | Every kind an adapter declares is in the file, and every non-signal kind of the file is declared by an adapter |
| 8 | The weekly limit | `tests/test_endings_sources.py` | unit | A Claude stream whose final event is the limit message reads (`agentresult`) with `last_words`; the agent adapter's told text is exactly the Outcome of the task; no limit string exists in `plugins/` or `engine/` code |
| 9 | Per-client last words | `tests/test_agentresult.py` | unit | claude stream and json, codex, a text client, a killed agent: `last_words` and `stated`, never raises (extends the existing format contract) |
| 10 | The real failures | `tests/test_endings_real_failures.py` | unit | Each frozen row's facts through the adapters give the expected kind and sentence; its recorded text reads as legacy without error |
| 11 | The writer takes the record | `tests/test_runlog.py` | integration | `end` refuses a failed step with no ending; the row and record are one transaction; `output_end(note=…)` is refused; a v5 row with plain text reads as legacy |
| 12 | The reader's next and what to do | `tests/test_runlog.py` | integration | Later attempt running, passed, failed again; held run; resumable (`flow-resume`); ended; a run that failed between steps |
| 13 | Only one reader | `tests/test_one_reader.py` | unit | AST: no module but `runlog.py` calls `decode`, subscripts `"note"` of an outputs row, or reads `.says` of a run |
| 14 | Run cause identity | `tests/test_runlog.py` | unit | Two runs failing the same way with different paths in their words have one `run_cause`; a different kind or name separates them |
| 15 | The module contract on the real package; the suite on an in-memory source | `runtime/tests/test_endings_module.py` | unit | `contract.check` clean with the exception; a fake source passes the copied suite |
| 16 | One sentence on every face | `engine/tests/test_endings_faces.py` | integration | A failed run through the read, the Desk run page, the overview row, the CLI text and the report's `states` gives the same sentence once, no "Lost, failed" and no second "Why:" |
| 17 | A sample for every kind | `engine/tests/test_endings_faces.py` | unit | `/design` holds the id of every catalogue entry; the catalogue read lists the same ids |
| 18 | The measure | `engine/tests/test_endings_faces.py` | integration | Complete, fallback by kind and legacy counted over a seeded log; shown by the read and the overview |
| 19 | Support reads the record | `engine/tests/test_endings_faces.py` | integration | A case's run line holds the sentence and the quote; support's choice of what to try still follows the class; signal sentences come from the catalogue and equal today's |
| 20 | Transport and replay | `engine/tests/test_endings_faces.py` | integration | An activity's `ApplicationError` with details reaches `flow_end` as the same record; a heartbeat timeout becomes `engine.silent` from its type; a recorded history replays with `patched` |

Fixtures reused: `tests/isolation.py` (the state folder), `tests/test_reentry.py`'s `Session` for a run, the existing
runlog helpers in `tests/test_runlog.py`, the engine's Temporal test environment for 20.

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

1. Create `plugins/factory/sfactory/endings.py` from the code example.
2. Create `plugins/factory/sfactory/endings.toml` from the code example, with a sample per kind.
3. Create `plugins/factory/sfactory/endingscontract.py` from the code example.
4. Modify `plugins/factory/sfactory/agentresult.py`: add `last_words` and `stated` and read them in the claude stream, claude json, codex and text formats.
5. Create `plugins/factory/sfactory/endingsources.py` with the adapters and the loader.
6. Modify `plugins/factory/sfactory/runlog.py`: the writers take the record, `output_end` loses `note`, add `add_ending`, `endings_of`, `why`, `words_of`, `ending_measure`; remove `reasons`, `reasons_of`; document the envelope at `SCHEMA`.
7. Modify `plugins/factory/sfactory/flow.py`: build each step's ending through the adapters in `_close_outputs` and `end`, pass it to `runlog.end`; write the person's words and the handover through `add_ending`; read through the reader in `_reasons`, `approval_notes`, `run_cause`, `outputs_text`, `_close`.
8. Modify `plugins/factory/sfactory/flowstats.py`: carry the ending, stop telling a failure in the engine's vocabulary.
9. Modify `plugins/factory/sfactory/limits.py`: pass `runlog.endings_of`.
10. Modify `plugins/factory/sfactory/doctor.py`: read through the reader.
11. Modify `plugins/factory/sfactory/sdlc.py`: validate the project's own catalogue file in the check; print the reader's text.
12. Modify `plugins/factory/sfactory/reports/model.py`: a failed step's word is the reader's sentence.
13. Modify `plugins/factory/sfactory/ui/detail.py`: add `ending(told)`.
14. Modify `plugins/factory/sfactory/ui/html.py`: the part's styles from tokens.
15. Create `runtime/factory_runtime/endings/__init__.py`, `runtime/factory_runtime/endings/core/__init__.py`, `runtime/factory_runtime/endings/core/model.py` (a copy of the core), `runtime/factory_runtime/endings/testing/__init__.py` and `runtime/factory_runtime/endings/testing/conformance.py` (a copy of the suite).
16. Modify `runtime/factory_runtime/support/core/evidence.py` so `redact` is the core's.
17. Modify `runtime/factory_runtime/testing/contract.py` for the one allowed import, and `docs/designs/modules.md` to say it.
18. Modify `engine/engine/models.py`: `FlowStepInput.ending`, `StepResult.ending`.
19. Modify `engine/engine/activities/agent.py`: raise with the agent's ending in `details`.
20. Modify `engine/engine/workflows/flow.py`: `ending_of`, behind `workflow.patched("ending-record")`.
21. Modify `engine/engine/activities/flows.py`: `flow_end`, `flow_close` and the handover step write endings; the engine log line says the sentence.
22. Modify `engine/engine/ops.py`: the run read and `resume_preview` carry `why`; `ending_measure`.
23. Modify `engine/engine/api.py`: the `endings` and `ending-measure` reads; the run reads carry `why`.
24. Modify `engine/engine/desk/pages.py`, `engine/engine/desk/figures.py` and `engine/engine/desk/overview.py`: one part, no second telling, the measure figure.
25. Modify `engine/engine/desk/design_page.py`: a sample for every catalogue entry under `#endings`.
26. Modify `engine/engine/support/catalog.py`, `engine/engine/support/service.py`, `engine/engine/support/steps.py` and `engine/engine/support/adapters.py`: sentences from the catalogue, the record read, the operator's ending.
27. Create `tests/test_endings.py`, `tests/test_endings_sources.py`, `tests/test_endings_real_failures.py` with `tests/fixtures/endings/real_failures.json`, `tests/test_one_reader.py`, `runtime/tests/test_endings_module.py` and `engine/tests/test_endings_faces.py`; modify `tests/test_runlog.py` and `tests/test_agentresult.py`.
28. Run the tests named in Testing Approach and fix what they report.

## Acceptance Criteria

- [ ] `runlog.end` refuses a failed or interrupted step with no `Ending`, `output_end` takes no `note`, and `grep -rn "note=" plugins engine` finds no write of the record as a string (`tests/test_runlog.py`, `tests/test_one_reader.py`).
- [ ] `plugins/factory/sfactory/endings.toml` holds every kind an adapter declares and support's signal sentences; `engine/engine/support/catalog.py` has no `says` lambda; a project's `<sdlc dir>/endings.toml` adds a kind that `factory sdlc check` validates (`tests/test_endings_sources.py`, `tests/test_endings.py`).
- [ ] Every adapter in `plugins/factory/sfactory/endingsources.py` passes `SourceContract`, and the agent's last words are read per client in `plugins/factory/sfactory/agentresult.py` (`tests/test_endings_sources.py`, `tests/test_agentresult.py`).
- [ ] `runlog.why` is the only reader of the stored record for a step and a run, and `tests/test_one_reader.py` fails on a second one.
- [ ] The run page, overview, task page, report, API read, CLI text and support's evidence show one sentence, what happened next, what to do and the source's words, with no "Lost, failed" telling and no second "Why:" (`engine/tests/test_endings_faces.py`).
- [ ] Support's evidence page and case summary read the record and support's choice still follows the class (`engine/tests/test_endings_faces.py`).
- [ ] Every catalogue entry has a sample on `/design`; a sentence holds no path, command, exit code, error class name or banned word (`tests/test_endings.py`, look:endings-design).
- [ ] `ending-measure` shows complete records, fallbacks by kind and legacy rows on the read and the overview (`engine/tests/test_endings_faces.py`).
- [ ] The frozen real failures replay through the adapters and the reader and match the table above (`tests/test_endings_real_failures.py`).
- [ ] A Claude stream ending on the weekly limit reads as the Outcome of the task, and no code in `plugins/` or `engine/` contains a limit string or kind (`tests/test_endings_sources.py`).
- [ ] A row written before the change displays as `ending.legacy` and is counted (`tests/test_runlog.py`, `tests/test_endings.py`).
- [ ] The part has no sideways scroll at phone width, reads in both themes, and every tone has a word or shape beside it (look:endings-design).
- [ ] `runtime/factory_runtime/endings/core/model.py` equals `plugins/factory/sfactory/endings.py` and the module passes the contract (`runtime/tests/test_endings_module.py`, `tests/test_endings.py`).

## Open Questions

- [ ] Split? This is about 44 files and four independent capabilities. Recommended: split into four sub-tasks, in order: (1) the core, catalogue, conformance suite, runlog writers and reader, the guard and the runtime copy (nothing usable on its own beyond the type); (2) the adapters wired into the agent, script, check, human, flow and engine endings, with the real-failure replay; (3) the faces: API reads, Desk part, `/design`, CLI, report, the measure; (4) support and the product module. Why: the four gates in the ask (one record, one catalogue, one reader, every face) are four reviews. An unattended run designs the whole task and does not create sub-tasks.
- [ ] Core placement: one file owned by the plugin plus a checked byte-identical runtime copy. Recommended, because the plugin installs without the runtime and a product installs the runtime without the plugin, and support may not import another module. The alternative (the runtime owns it and the plugin loads it by path) breaks on a plugin installed without the repository.
- [ ] Store: keep the record in `outputs.note` and `runs.says` with a versioned envelope. Recommended, because a new `runs.v6.db` deletes v5's history and the ask requires old rows to display. The cost is two misnamed columns, commented at `SCHEMA`; a later `v6` can rename them when history may go.
- [ ] Run key: `run_cause` keeps the normalised words in its key and adds the kind and names. Recommended, because it keeps today's pause and repeat behaviour exactly and adds only typed separation. The alternative (key on kind and names only) would pause a flow earlier for two different failures of one check.
- [ ] Changing the catalogue from a face: sentences are files a project's pull request changes, like flows and blocks. Recommended for now; every face shows them (the `endings` read, `/design`). If the principal wants an editing action in the table, it is a settings-kind change of its own.
- [ ] The check's plain name: the action's declared `name`, else the step's name. Recommended, because the ask says each check has a plain name recorded beside it, but `run_action` keeps `name` as the command when the flow declares none; the build confirms by reading the flow files, and a flow with no declared name falls back to its step's name, which is plain.
- [ ] The count of rows: the ask says 97 failed or interrupted steps and `runs.v5.db` returns 90 for 20 to 27 Dec today. Recommended: freeze whatever the build exports into the fixture and say its count in the test; the table above is by shape, not by count.
- [ ] Product adoption of `get_run_failure`: unchanged now. Recommended, because no product consumes a failure's record yet; the module and its suite are in place for the first one.
