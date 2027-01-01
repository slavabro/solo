# #926: Every read and action in the engine's list says its topic, its options, what it answers and one example, and a test holds each entry to it

**Design:** approved

## Description

The engine's one table of reads and actions (`engine/engine/api.py`, served as `GET /api/v1/` and
`factory engine get /`) is how every face and every agent learns what the system can tell it. But a read declares
none of its options: `days`, `since`, `per`, `kind=` and the rest exist only inside the sentence in `says`. Nothing
says what a read's answer holds, and the list comes only whole (about 44 KB). So agents read the stores directly:
over 14 days, `sqlite3` ran in 34 sessions and `temporal` in 10, while `factory engine get` ran in only 22.

After this change every entry declares, as data, its topic (from one declared list), one example call, and for a read
its options (as `Field`s) and its answer's top-level keys. A read's handler is handed only the options it declares.
`GET /api/v1/` can be asked for one topic or one entry. `factory doc show api` prints the API's document, generated
from the table. A test holds every entry to all of this, and runs every example against a fixture project.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `engine/engine/api.py` | Modify | The table's facts as data. New: `Topic` with the one `TOPICS` list; `Example` with `SAMPLE` (the ids examples name); the `Options` mapping and `Undeclared`; the shared option fields (`DAYS`, `PER`, `PAGE`, `BACKLOG_OPTIONS`); `keys_of(type)`, an answer's keys derived from a dataclass's fields and their sentences. `Read` gains `topic`, `options`, `answer`, `many` and `example`; `Action` and `Stream` gain `topic` and `example`. `perform` refuses an option a read does not declare, and hands the handler `Options`. `describe(topic, entry)` carries the new facts and narrows to one topic or one entry. Every entry is filled in, and each read's `says` is cut to what it answers. |
| 2 | `plugins/factory/sfactory/board.py` | Modify | Each `Filters` field says what it means (dataclass `metadata["says"]`, with its choices taken from `VIEWS`, `LANES`, `SORTS`, `ALL` and `CURRENT`; its default is read from the field, never written in the sentence). The backlog read's options come from this, the one owner. `CARD_KEYS` and `BOARD_KEYS`, beside `card_json` and `board_json`: each key those functions build, with its sentence. |
| 3 | `plugins/factory/sfactory/runlog.py` | Modify | Each `Run` field says what it is (`metadata["says"]`): the `runs` read's answer keys are derived from it. |
| 4 | `engine/engine/ops.py` | Modify | Each field of `FlowsView`, `FlowView` and `CostsView` says what it is (`metadata["says"]`): the `flows`, `flow-base`, `flow` and `costs` answers are derived from them. |
| 5 | `engine/engine/backlog.py` | Modify | Each `SettingsView` field says what it is (`metadata["says"]`), for the `tasks-settings` answer. |
| 6 | `plugins/factory/sfactory/sdlc.py` | Modify | Each `Block` field the `blocks` read encodes says what it is (`metadata["says"]`). |
| 7 | `plugins/factory/sfactory/ci/model.py` | Modify | Each `Snapshot` field says what it is (`metadata["says"]`), for the `ci` answer. |
| 8 | `plugins/factory/sfactory/apidoc.py` | Create | `render(table)`: the API's document as Markdown, built from the table's own answer (`GET /`): the topics, then per topic each read's options, answer and example, and each action's fields and example. |
| 9 | `plugins/factory/sfactory/cli.py` | Modify | `doc_show` adds generated documents: `api` is rendered from the engine's table on the current build (`factory_engine.get("/")`), never from a file. Its "no document" message names `api` too. |
| 10 | `plugins/factory/sfactory/agent.py` | Modify | `remote` finds an action's path by asking the table for that one entry (`/?entry=<name>`), not by fetching the whole list. |
| 11 | `engine/engine/cli.py` | Modify | The `get` and `do` help texts and the "no read at …" and "no action …" messages point to `get / topic=…`, `get / entry=…` and `factory doc show api`. `run` hands `cmd_table` a connector, not a client: the engine is reached on an entry's first call to `on_engine`, so a read that asks no engine (the table's own `routes`) answers while the engine is off. |
| 12 | `engine/tests/test_every_entry.py` | Create | The table's contract, beside `test_every_face.py`. Every entry has a declared topic and an example that calls it. A read declares its path values and refuses an undeclared option. A handler that reads an undeclared option fails. Every example runs on a fixture world and answers, a read's with only described keys and an action's preview with a value. One topic or one entry gives exactly those entries. The generated document covers every entry. The table answers while the engine is off. |
| 13 | `engine/tests/test_api.py` | Modify | Over HTTP: `GET /api/v1/?topic=runs` and `?entry=spend-on` give exactly those entries, a read given an unknown query option answers 400 `unknown-option`, and a read whose handler asks for an undeclared option answers 500. |
| 14 | `engine/tests/test_fleet.py` | Modify | `agent.remote` asks the table for the one entry it calls (`/?entry=<action>`), and an unknown name reaches the person as the table's 404 words. |
| 15 | `tests/test_apidoc.py` | Create | `apidoc.render` on a small table built in the test: one section per topic in the table's order, each entry's options, answer and example in it, and no colour. `doc_show("api")` prints the rendering of what the engine answers, or the engine's refusal or "not installed" with exit 1. |
| 16 | `docs/designs/platform.md` | Modify | §2 and §3: each entry's topic, options, answer and example are data in the table. The document is `factory doc show api`, generated from it. `GET /api/v1/` takes `topic=` and `entry=`. The hand-written "**Resources:**" list of §3 becomes a pointer: the areas are `TOPICS` in `engine/engine/api.py`, asked with `GET /api/v1/?topic=`. The OpenAPI document stays deferred. |
| 17 | `CLAUDE.md` | Modify | A rules file. One "Adding" line: a read or an action is an entry in `engine/engine/api.py` with its topic, options or fields, answer and example, and `factory engine get / topic=…` and `factory doc show api` are where an agent learns the API. It grants nothing to an agent tier. |

## Technical Design

### The shape

```
                 TOPICS (one list, a sentence each)
                    │ each entry names one
   READS ──── Read(name, path, says, run, …, topic, options, answer, many, example)
   ACTIONS ── Action(name, path, says, run, fields, …, topic, example)
   STREAMS ── Stream(…, topic)
                    │
     perform(read, ctx, sent) ── an unknown option → Refused 400 unknown-option
                    │           otherwise the handler gets Options(declared, sent)
                    │           (asking it for an undeclared name raises Undeclared: a bug)
     describe(topic, entry) ─── GET /api/v1/?topic=&entry=  ·  factory engine get / topic= entry=
                    │
     sfactory.apidoc.render(describe()) ── factory doc show api
```

The faces change little. The HTTP server and the CLI already hand the query values and the `key=value` pairs to
`api.run`. The refusal and `Options` live in `perform`, so the Desk's own `api.perform(api.READS[…])` calls are held
to the same rule. The Desk builds no form from `Action.fields` (`desk/pages.py` keeps its own lists), so nothing on the
Desk changes. The engine CLI's one change of shape is that `get` and `do` reach the engine only when an entry asks it
(see "The engine off").

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Where a read's options live | `Read.options: tuple[Field, ...]`, reusing `Field` (name, says, required). The path's `{placeholders}` come first, each required; query options follow. | The ask says to reuse `Field`. Path values are options the handler reads too, and saying what `{id}` means is exactly what an agent lacks. One list means one rule: the handler gets only what it lists. |
| What an answer declares | `Read.answer: tuple[Field, ...]`: each top-level key with a sentence, `required=True` when it is always there. `Read.many=True` when the answer is a list of such items. | Top-level keys are what the ask names. A full JSON schema is the deferred OpenAPI's job (platform.md §3). `many` tells an object from a list, which 17 reads return. |
| An option the read does not declare, sent by a caller | Refused: 400 `unknown-option`, naming the options it does take and the routes read (`GET / entry=<read>`), in words that name no face. | A typo (`lane=` for `lanes=`) or a guess now says so instead of being ignored. Stripe refuses unknown parameters the same way. The table's words reach every face (the CLI, HTTP, the fleet's `factory fleet get`), so they name the table's own read, not one face's command. |
| A handler asking for an option it did not declare | `Options` raises `Undeclared`, a bug. The server answers 500 "failed" and logs it, the CLI shows the traceback, and the test catches it. | An undeclared option cannot be read on any path that asks for it: `Options` checks the name on every `get`, `[]` and `in`, whether or not a value was sent. The test proves the paths the examples take on the world. A branch no example takes fails at its first real call, loudly, never by reading a value silently. This is the check between the handler (which reads the names) and the table (which declares them). |
| Actions' fields | They stay as they are: no refusal and no `Options`. An action gets `topic` and `example` only. | The ask says so. The forms actions take carry the Desk's own keys (`back`, `then`, `keep`). Several services also read a form whose vocabulary they own (`ops.form_ops`, `tasks_form`). See Open Questions. |
| Topics | A `Topic(id, says)` per area, all in `TOPICS` in `api.py`. Each entry references a `Topic` object, not a string, so a typo fails at import. | The ask: declared once, in one place, with a sentence each. Twelve topics, one per area of the system, listed below. |
| An example | `Example.of({...})`: every value the call gives, its path's among them. `describe` renders it as the CLI line and as the API's path with its query or body. | One value renders both faces, so the CLI and the API can't disagree. The test parses nothing: it runs the values. |
| The ids examples name | `SAMPLE` in `api.py`: one project, flow, step, run, kept file, deploy, task, report and pipeline. Examples take their ids from it, and the test's world builds exactly those. | An example reads as a real call (`owner/repo`, the convention `says` already uses), and the world holds what it names. The project is the one id the world can't choose, because a project's id comes from its origin (`sfactory/identity.py`). So the test swaps `SAMPLE.project` for the fixture's id. |
| Required fields | `topic`, `options`, `answer` and `example` are keyword-only dataclass fields with no default. | An entry without one fails at import. The test then holds what import can't: that the example really calls the entry, and that the answer matches. |
| Asking for part of the list | The `routes` read (`/`) takes `topic=` and `entry=`. Both given means both must match. No option gives the whole list. An unknown topic is refused 400 with the topic ids. An unknown name is refused 404. | The ask. The answer always carries `topics`, so a caller learns the ids from the first answer. `entry=` matches every kind of entry, because a read and an action may share a name (`tasks-settings`). |
| The document | `factory doc show api` renders Markdown in `sfactory/apidoc.py` from `factory_engine.get("/")`, the current build's table. | A face renders (engineering rules §3), so the engine keeps no Markdown. `sfactory` is standard library only and reads the engine through `sfactory/engine.py`, as `factory config history` does. No file is written, so there is no copy to drift. |
| `says` after this | A read's `says` keeps one sentence of what it answers. Option lists and key lists move into `options` and `answer`. An option's default that is a value is read from where the code keeps it (`f.default` for a `Filters` field, `ui_list.Spec.per` for `PER`), never written as a literal in a sentence. An option whose absence means "no bound" (every run, now, every record) says so in words: that is what the option means, not a value to drift. | One owner per fact. The research found `says` wrong against the code in places: ruler's "default 7d" (the code's default is every run), backlog's "lane" (the option is `lanes`), and flow reading `days` without naming it. A default written as a literal is how the ruler's drifted, so no sentence holds one. The data is now the truth, and the test holds the data. |
| An answer key's sentence | Where the answer is a dataclass, each field says itself in its own module (`metadata["says"]`, as `Filters` does) and `keys_of(type)` in `api.py` derives the keys. Where a function builds the answer (`card_json`, `board_json`), a declared `(key, says)` tuple sits beside it in its module. Where a setting's module already words each key (`enginesource.SETTINGS`' labels and questions), that sentence is lent. Only an answer the handler builds itself in `api.py` lists its keys there. | One owner per fact: adding a field to a type changes that type's module only. A field with no sentence fails at import (`metadata["says"]` is read when the table is built). |
| The engine off | `run` hands `cmd_table` a connector: the engine is reached on an entry's first call to `on_engine`, and when nothing answers, that call raises the same "the engine is off (nothing answers at …); start it with `factory engine start`" sentence as an `ops.OpError`, which the face prints as a refusal. | The table and the document need nothing from Temporal. An agent asking how to call the API while the engine is down should get the API, not "the engine is off". The CLI already answers `desk`, `live` and `fleet` without the server; this makes the rule the entry's own (does it ask the engine?), not a list of commands. |
| Streams | `Stream` gains `topic`, not `example`. | Only so `topic=` returns exactly that topic's entries. The ask asks for examples of reads and actions only. The stream's path and `says` already say how it is called. |

### Topics (`TOPICS`, in this order)

Each sentence says the area in general words and names none of its entries: which entries a topic has is each
entry's `topic`, its one owner.

| id | says |
|---|---|
| `engine` | the engine on this machine and how it runs: the code it runs, what it reads from outside, and its own settings |
| `fleet` | the machines that make up the fleet and each one's part in it |
| `projects` | the projects the engine serves and how each one is set up |
| `flows` | the flows a project runs, what they are made of, and what starts them |
| `runs` | flow runs: what they did, where they stand, and steering them |
| `decisions` | what runs wait for from a person, and answering it |
| `tasks` | each project's work: its tasks and what is done to them |
| `ci` | continuous integration and landing on the default branch |
| `production` | what runs in production and how it gets there |
| `measures` | how the line does, in numbers, and the record of what changed |
| `support` | support cases and what support may do |
| `api` | this table itself, and following its reads live |

### Each entry's topic

- **engine**
  - reads: `engine`, `deploy-source`, `feeds`, `readings`, `deploys`, `deploy`, `at-once`, `user-settings`
  - actions: `spend-on`, `spend-off`, `feed-set`, `reading-set`, `reading-again`, `feed-read`, `deploy-source-set`, `at-once-set`, `engine-set`, `deploy`, `reconcile`, `release-waits`, `take-back-release`, `user-set`
- **fleet**
  - reads: `machines`
  - actions: `fleet-set`, `fleet-code`, `fleet-remove`, `machine-report`
- **projects**
  - reads: `projects`, `endings`, `templates`, `settings`, `config-history`, `config-check`, `practices`, `lenses`, `rules`
  - actions: `add-repo`, `remove-repo`, `config-revert`, `template-override`, `settings-set`, `practice-set`, `endings-set`
- **flows**
  - reads: `flows`, `flow-base`, `flow`, `blocks`
  - actions: `pause`, `resume`, `trust-stop`, `flow-change`, `draft-add`, `draft-undo`, `draft-discard`, `draft-publish`, `sdlc-init`, `emit`, `flow-projects`
- **runs**
  - reads: `stuck-runs`, `runs`, `run-kinds`, `run`, `kept`, `causes`, `places`, `flow-watch`
  - actions: `flow-run`, `flow-stop`, `flow-resume`, `flow-pause`, `flow-unpause`
- **decisions**
  - reads: `decisions`
  - actions: `answer`, `discuss`
- **tasks**
  - reads: `report`, `backlog`, `task`, `tasks-settings`
  - actions: `act`, `task-sync`, `tasks-settings`
- **ci**
  - reads: `landing`, `ci`, `tests`, `pipeline`
  - actions: `ci-use`, `ci-tick`, `ci-settings`
- **production**
  - reads: `production`, `production-policy`, `product-production`
  - actions: `production-deploy`, `production-approve`, `production-rollback`, `production-retire`, `production-pause`, `production-resume`, `production-settings`
- **measures**
  - reads: `ruler`, `limits`, `ending-measure`, `waits`, `costs`, `actions`
- **support**
  - reads: `support`
  - actions: `support-close`
- **api**
  - reads: `live`, `routes`
  - streams: `live`

### Each read's options (the handler's keys today; traced through its helpers)

Path values are required. "paged" is `PER, PAGE`. An option's sentence says what the code does, not what `says` says
today.

| Read | Options |
|---|---|
| `engine`, `stuck-runs`, `deploy-source`, `machines`, `feeds`, `readings`, `projects`, `production`, `production-policy`, `causes`, `places`, `at-once`, `decisions`, `rules`, `user-settings`, `live` | none: `()` |
| `flows`, `costs` | `DAYS` |
| `flow-base` | `id` (the library flow's id); `home` (optional: the one project whose own flow it is; none means the library's) |
| `report` | `P`; `subject` (the piece of work, `<kind>-<key>`, e.g. `task-42`) |
| `flow` | `P`; `FLOW_ID` (`process`); `DAYS` |
| `ruler` | `P`; `since` (optional: `30m`, `24h`, `7d`, `2w`, a date, or `all`; none means every run); `until` (optional, the same forms; none means now); `process` (optional: one flow) |
| `limits`, `blocks`, `ci`, `tests`, `endings`, `templates`, `product-production`, `waits`, `support`, `task`'s project, `settings`, `tasks-settings`, `practices`, `lenses` | `P` (and `key` for `task`: the task's key) |
| `landing`, `config-history` | `P`, paged |
| `pipeline` | `P`; `id` (the CI run's id) |
| `ending-measure` | `project` (optional: one project; none means every one); `DAYS` (its sentence says that none means the history the engine keeps) |
| `runs` | `project` (optional), `flow` (optional: one flow's runs), `kind` (optional: a key of `run-kinds`, i.e. one of `runlog.KIND`), paged |
| `run-kinds` | `project` (optional), `flow` (optional) |
| `run`, `flow-watch` | `id` (the run's id) |
| `kept` | `id` (the run's id); `seq` (the step attempt's number, from 1); `name` (a file its outputs list); `offset` (optional: the first line, from 1); `limit` (optional: how many lines; none means to the end) |
| `deploys`, `actions` | paged |
| `deploy` | `id` (the engine deploy's id) |
| `backlog` | `P`, `*BACKLOG_OPTIONS` (the 15 `Filters` fields) |
| `config-check` | `P`; `code` (the code commit the files are laid over); `files` (optional: a JSON object of the config branch's files as text, by path; none means `{}`) |
| `routes` | `topic` (optional: one of the topic ids, listed from `TOPICS`); `entry` (optional: a read's, an action's or a stream's name) |

### Each read's answer (the top-level keys after `encode`; an item's keys when `many`)

The build writes one sentence per key where its type is declared (see "An answer key's sentence" above). The test
checks every key against the real answer on the world, so a key missed here fails there on the paths the world
takes. The world takes the failure branches it can hold cheaply (an unreadable decision); a key that appears only
when a store fails (a read's `error` or `problem` key) is declared not required, and held by review.

| Read | many | Keys |
|---|---|---|
| `engine` | | settings, repos, schedules, builds, current_build, department_names, build_waiters, build_waiters_error |
| `stuck-runs` | | runs, error, says |
| `deploy-source` | | each `enginesource.SETTINGS` key (derived), says |
| `machines` | yes | id, label, roles, joined_at, reported_at, report |
| `feeds` | yes | kind, subject, says, pull_seconds, reconcile_seconds, ok, message, changed, read_at, push, why_not_push, verdict, reason |
| `readings` | yes | kind, source, fresh_seconds, declared_fresh_seconds, stale_seconds, local, kept, failed |
| `projects` | yes | id, name, checkout, problem, flows, schedules |
| `flows` | | `keys_of(ops.FlowsView)` (entries, projects, roots, departments, unreadable, figures_as_of, figures_since, figures_error, figures_unread) |
| `flow-base`, `flow` | | `keys_of(ops.FlowView)` |
| `report` | | report |
| `ruler` | | project, since, until, flows, settings_changes |
| `limits` | | window, tasks, until, figures, over, stops, says, machine, lost, lost_parts, ended |
| `blocks` | yes | `keys_of(sdlc.Block)`, the fields it encodes (ref, kind, name, does, …) |
| `landing` | | held, since, queue, recent, refused_drops |
| `ci` | | `keys_of(ci.model.Snapshot)`, and tip_words (the handler adds it, so its sentence is in `api.py`) |
| `tests` | | project, default_branch, lede, unit, places, places_error, week, settings, refused |
| `pipeline` | | settings, pipeline |
| `endings` | | kinds, tones, sources, classes, file |
| `ending-measure` | | ended, complete, legacy, fallback, says, since, days |
| `runs` | yes | `keys_of(runlog.Run)` |
| `run-kinds` | | kinds, all |
| `run` | | run, why, actions, outputs, heard, lost |
| `kept` | | name, bytes, lines, offset, text, next_offset |
| `deploys` (many), `deploy` | | deploy_id, log, state, exit_code, meta |
| `templates` | yes | name, path, source, purpose, sections, boxes, text, copied, factory_changed, problems |
| `production` | | products, undeclared |
| `production-policy` | yes | key, label, question, levels, default, options, unit (not required) |
| `product-production` | | project, label, deploy, instances, problem, rollouts, releases, ci_gate, next, flows, inventory, silent, live |
| `causes` | yes | class, means |
| `places` | | machine, used, projects |
| `at-once` | yes | count, value, chosen, default |
| `decisions` | yes | run, project, process, name, target, subject, step, step_name, executor, since, kind, says, word, gap, reminded, waits_for, command, offers (required); the keys a kind adds (boxes, case, title, discussion, asks, shows, finding, set, views, files, form, outcomes, answer) and `unread` (why a run's wait can't be read, `brief.unread_item`): not required |
| `flow-watch` | | run, state (required); kind, waits_for, step, says, asks, since, late, command, result (not required: they depend on the state) |
| `waits` | | rows, since, says, settings |
| `costs` | | `keys_of(ops.CostsView)` |
| `actions` | yes | time, who, action, target, before, after |
| `support` | | project, enabled, problems, cases, operations |
| `backlog` | | `board.BOARD_KEYS` (project, source, link, total, counts, read_at, read_error, filters, problems, columns, lanes, tasks) |
| `task` | | `board.CARD_KEYS`, the keys `card_json` builds |
| `settings` | | project, ref, config_ref, moved, settings |
| `config-history` | | project, moved, changes, total, empty, problem, saves_refused |
| `config-check` | | problems |
| `tasks-settings` | | `keys_of(backlog.SettingsView)` |
| `practices` | | project, ref, live, practices, problems, addendum_lines |
| `lenses` | | project, ref, lenses |
| `rules` | | files, changes |
| `user-settings` | | file, settings |
| `live` | | viewers, keys, changes, pushes, polls, lag_last, lag_max, reconnects, since |
| `routes` | | api, topics, reads, actions, streams |

A derived answer is `keys_of(type)`: each field of the dataclass, with the sentence its own module gives it
(`metadata["says"]`). `task`'s keys are `board.CARD_KEYS`, declared beside `card_json`, and `backlog`'s are `board.BOARD_KEYS`,
declared beside `board_json`: each tuple holds the keys its function builds, and a key the handler adds in `api.py`
is declared beside the handler there. `deploy-source` lends each `enginesource.SETTINGS` entry's own
words. A field with no sentence fails at import; a key the world answers that is not declared fails test 6.

### Code Examples

The new types, the shared options and `perform`, in `engine/engine/api.py`. They sit beside `Field`, and
`Topic`/`TOPICS` go before `STREAMS`, which now references them:

```python
# engine/engine/api.py — imports (the two new lines among the existing ones)
import shlex
from collections.abc import Callable, Coroutine, Iterable, Iterator, Mapping
```

```python
# engine/engine/api.py — replaces the Field, Action, Read and Stream dataclasses and adds what they name
@dataclass(frozen=True)
class Field:
    name: str
    says: str  # what it is, in words
    required: bool = True  # an option or a field: it must be given; an answer's key: it is always there


@dataclass(frozen=True)
class Topic:
    """An area of the system every entry of the table belongs to: `GET /api/v1/?topic=<id>` answers its entries."""

    id: str
    says: str


# each sentence says the area in general words: which entries it has is each entry's `topic`
ENGINE = Topic("engine", "the engine on this machine and how it runs: the code it runs, what it reads from outside, "
                         "and its own settings")
FLEET = Topic("fleet", "the machines that make up the fleet and each one's part in it")
PROJECTS = Topic("projects", "the projects the engine serves and how each one is set up")
FLOWS = Topic("flows", "the flows a project runs, what they are made of, and what starts them")
RUNS = Topic("runs", "flow runs: what they did, where they stand, and steering them")
DECISIONS = Topic("decisions", "what runs wait for from a person, and answering it")
TASKS = Topic("tasks", "each project's work: its tasks and what is done to them")
CI = Topic("ci", "continuous integration and landing on the default branch")
PRODUCTION = Topic("production", "what runs in production and how it gets there")
MEASURES = Topic("measures", "how the line does, in numbers, and the record of what changed")
SUPPORT = Topic("support", "support cases and what support may do")
TABLE = Topic("api", "this table itself, and following its reads live")

# The topics, declared once: every entry names one, and `GET /api/v1/` lists them in this order.
TOPICS: dict[str, Topic] = {t.id: t for t in (ENGINE, FLEET, PROJECTS, FLOWS, RUNS, DECISIONS, TASKS, CI, PRODUCTION,
                                              MEASURES, SUPPORT, TABLE)}


@dataclass(frozen=True)
class Sample:
    """The things the table's examples name, one of each, so an example reads as a real call; the table's test builds
    a world that holds exactly these (engine/tests/test_every_entry.py)."""

    project: str = "owner/repo"
    process: str = "feature-delivery"  # a flow of the project
    step: str = "design"  # a step of that flow
    library_flow: str = "feature-delivery"  # a flow of the factory's library
    run: str = "feature-delivery-20270101-090000-mbp-0000"
    seq: str = "1"  # the run's first step attempt
    kept: str = "tiers.md"  # a file that attempt kept
    deploy: str = "20270101-090000"
    task: str = "42"
    report: str = "task-42"
    pipeline: str = "1234"


SAMPLE = Sample()


@dataclass(frozen=True)
class Example:
    """One call of an entry as a person or an agent makes it: every value it gives, its path's among them."""

    values: tuple[tuple[str, str], ...]

    @classmethod
    def of(cls, values: dict[str, str] | None = None) -> "Example":
        return cls(tuple((values or {}).items()))


@dataclass(frozen=True)
class Action:
    name: str  # what the Desk posts and `factory engine do` takes
    path: str  # under /api/v1; {project} is a repository id (owner/repo)
    says: str  # what it does, in words
    run: Callable[[Ctx, dict[str, str]], Any]
    fields: tuple[Field, ...] = ()
    preview: Callable[[Ctx, dict[str, str]], Any] | None = None  # what it would change; None: it says itself
    scope: Scope = "act"
    keeps_answer: bool = True  # False: its answer is a secret shown once (a join code), never kept for a retry
    settings: tuple[str, ...] = ()  # the settings it changes, by name (above P: CLAUDE.md rule 12)
    topic: Topic = field(kw_only=True)
    example: Example = field(kw_only=True)  # one call: its fields, as `factory engine do` takes them


@dataclass(frozen=True)
class Read:
    name: str
    path: str  # under /api/v1
    says: str  # what it answers, in a sentence: its options and its answer's keys are the data below
    run: Callable[[Ctx, Mapping[str, str]], Any]
    scope: Scope = "read"
    settings: tuple[str, ...] = ()  # the settings it shows with their values, by name (above P)
    # what it answers when the face's liveness bound passes before it returns (a long poll: its caller asks again);
    # None for every other read, which answers 504 then
    still: dict[str, Any] | None = None
    desk: bool = False  # answered only by the Desk's process (its live hub): every face outside it asks the Desk's API
    topic: Topic = field(kw_only=True)
    options: tuple[Field, ...] = field(kw_only=True)  # every value it takes: its path's first (required), then its query's
    answer: tuple[Field, ...] = field(kw_only=True)  # its answer's top-level keys (an item's, when `many`)
    example: Example = field(kw_only=True)
    many: bool = field(default=False, kw_only=True)  # the answer is a list of items with those keys


@dataclass(frozen=True)
class Stream:
    """An open stream of the one table: its path under /api/v1, the scope a token needs, and the handler that
    subscribes (raising UnknownRead before any byte is sent) and returns the stream's bytes."""

    name: str
    path: str  # the whole path: the Desk's own route (/live) calls the same `open`
    says: str
    scope: Scope
    open: Callable[[Ctx, list[str], dict[str, str], bool], Iterator[bytes]]
    topic: Topic = field(kw_only=True)


class Undeclared(Exception):
    """A read's handler asked for an option its entry does not declare: a bug in the table, never the caller's."""


class Options(Mapping[str, str]):
    """What a read's handler is handed: the values sent for the options it declares. Asking it for a name the read
    does not declare raises Undeclared, so an option exists only where the table says it does."""

    def __init__(self, read: str, declared: tuple[Field, ...], sent: Mapping[str, str]) -> None:
        self._read, self._names, self._sent = read, frozenset(f.name for f in declared), dict(sent)

    def _declared(self, name: str) -> None:
        if name not in self._names:
            raise Undeclared(f"the {self._read} read asks for {name!r}, which it does not declare: add it to its "
                             "options (engine/api.py)")

    def __getitem__(self, name: str) -> str:
        self._declared(name)
        return self._sent[name]

    def get(self, name: str, default: Any = None) -> Any:
        self._declared(name)
        return self._sent.get(name, default)

    def __contains__(self, name: object) -> bool:
        self._declared(str(name))
        return name in self._sent

    def __iter__(self) -> Iterator[str]:
        return iter(self._sent)

    def __len__(self) -> int:
        return len(self._sent)


def options(read: Read, sent: Mapping[str, str]) -> Options:
    """The values a read's handler is handed; a value that names none of its options is refused in the caller's
    words, with the options it takes."""
    names = [f.name for f in read.options]
    if unknown := sorted(set(sent) - set(names)):
        raise Refused(f"{read.name} has no option {unknown[0]}: it takes {', '.join(names) or 'none'} "
                      f"(GET / with entry={read.name} says each)", 400, "unknown-option")
    return Options(read.name, read.options, sent)


def keys_of(cls: type) -> tuple[Field, ...]:
    """An answer's keys when the answer is the dataclass `cls`, encoded: each field with the sentence its own module
    gives it (`metadata["says"]`). A field with no sentence fails here, when the table is built."""
    return tuple(Field(f.name, f.metadata["says"]) for f in dataclasses.fields(cls))
```

The shared options, defined once beside the helpers that parse them (`_window` reads `DAYS`, `_page` reads
`PER`/`PAGE`). They replace nothing. `P`, `FLOW` and `STEP` stay as they are:

```python
# engine/engine/api.py — after P, FLOW and STEP
DAYS = Field("days", f"a whole number of days back, or {ui_list.ALL}; none: every record", False)
PER = Field("per", f"how many a page holds, a whole number (none: {ui_list.Spec.per})", False)
PAGE = Field("page", "which page, from 1 (none: the first)", False)
PAGED = (PER, PAGE)
RUN_ID = Field("id", "the run's id (GET /runs lists them)")


def _filter_option(f: dataclasses.Field[Any]) -> Field:
    """A backlog filter as an option: what it means (board.Filters, its one owner) and, when its default is a value,
    that value as the field holds it: a blank default ("", False, ()) filters nothing and says no more."""
    default = "" if f.default in ("", False, ()) else f" (none: {f.default})"
    return Field(f.name, f.metadata["says"] + default, False)


BACKLOG_OPTIONS = tuple(_filter_option(f) for f in dataclasses.fields(factory_board.Filters))
```

The helpers that take a read's values now type them as `Mapping[str, str]`, so `Options` passes: `_need`,
`_project`, `_window`, `_page`, `_paged`, `_runs_of`, `_runs_read`, `_run_kinds`, `_flow`, `_ruler`, `_limits`,
`_config_check`, `_landing`, `_flows`, `_pipeline`, `_run`, `_ending_measure`, `_kept`, `_deploy`, `_projects`,
`_task`, `_support`, `_base_flow`, `_work_report`, `_live` and `_stuck_runs`' caller. `_need` keeps its body, and its
signature becomes:

```python
# engine/engine/api.py
def _need(fields: Mapping[str, str], *names: str) -> list[str]:
    missing = [n for n in names if not fields.get(n, "").strip()]
    if missing:
        raise Refused("give " + " and ".join(f"the {n}" for n in missing))
    return [fields[n].strip() for n in names]
```

`perform` hands a read its `Options`:

```python
# engine/engine/api.py
def perform(entry: Read | Action, ctx: Ctx, values: dict[str, str], preview: bool = False) -> Any:
    """Do a read, an action or an action's preview: its result as the service returns it (the Desk renders it), or
    Refused with the reader's words when it can't be done. A read is handed only the options it declares."""
    try:
        if isinstance(entry, Action) and preview:
            assert entry.preview is not None
            return entry.preview(ctx, values)
        if isinstance(entry, Read):
            return entry.run(ctx, options(entry, values))
        return entry.run(ctx, values)
    except Refused:
        raise
    except (ops.OpError, registry.RegistryError, ValueError) as e:
        raise Refused(str(e) or type(e).__name__) from e
```

Three complete entries show the shape every entry takes: a read with options and a paged list answer, the table's
own read, and an action:

```python
# engine/engine/api.py — in READS
    Read("runs", "/runs", "every flow run, newest first, a page at a time", _runs_read, topic=RUNS,
         options=(Field("project", "only this project's runs, e.g. owner/repo", False),
                  Field("flow", "only this flow's runs, e.g. feature-delivery", False),
                  Field("kind", "only runs of this kind: " + ", ".join(factory_runlog.KIND) + " (GET /runs/kinds "
                                "counts them)", False), *PAGED),
         answer=keys_of(factory_runlog.Run), many=True,
         example=Example.of({"project": SAMPLE.project, "kind": "waiting", "per": "20"})),
```

```python
# engine/engine/api.py — in READS, the last entry
    Read("routes", "/", "this table: every read, action and stream, each with its topic, what it takes, what a read "
         "answers and one example", lambda ctx, p: describe(p.get("topic", ""), p.get("entry", "")), topic=TABLE,
         options=(Field("topic", "only this topic's entries: one of " + ", ".join(TOPICS), False),
                  Field("entry", "only the entries of this name (a read and an action may share one)", False)),
         answer=(Field("api", "the API's version"),
                 Field("topics", "each topic asked for: its id and what it covers"),
                 Field("reads", "each read asked for: name, topic, path, says, scope, desk, options, answer (many, "
                                "keys) and example (cli, path, values)"),
                 Field("actions", "each action asked for: name, topic, path, says, scope, preview, fields and example"),
                 Field("streams", "each stream asked for: name, topic, path, says and scope")),
         example=Example.of({"topic": RUNS.id})),
```

```python
# engine/engine/api.py — in ACTIONS
    Action("ci-use", "/projects/{project}/ci/use", "set where CI runs, now (a live order), or back to the file's",
           _ci_use, (P, Field("order", "targets in order, comma-separated, or default")),
           preview=lambda ctx, f: {"order": {"now": list(ops.ci_snapshot(ctx.settings, _project(ctx, f)).order),
                                             "after": f.get("order", "")}},
           topic=CI, example=Example.of({"project": SAMPLE.project, "order": "default"})),
```

Each `runlog.Run` field says itself where it is declared, as every dataclass an answer derives from does
(`FlowsView`, `FlowView`, `CostsView`, the CI `Snapshot`, `SettingsView`, `sdlc.Block`):

```python
# plugins/factory/sfactory/runlog.py — in Run, each field gains its sentence (its type and default stay as they are)
    id: str = field(metadata={"says": "the run's id"})
```

A function-built answer declares its keys beside the function:

```python
# plugins/factory/sfactory/board.py — beside card_json and board_json
CARD_KEYS: tuple[tuple[str, str], ...] = (("key", "the task's key"), …)  # what card_json builds, in its order
BOARD_KEYS: tuple[tuple[str, str], ...] = (("project", "the project's id"), …)  # what board_json builds
```

`api.py` turns each into `Field`s (`tuple(Field(k, s) for k, s in factory_board.CARD_KEYS)`).

The table's own answer and the example as each face calls it:

```python
# engine/engine/api.py — replaces describe()
def _fields(fields: tuple[Field, ...]) -> list[dict[str, Any]]:
    return [{"name": f.name, "says": f.says, "required": f.required} for f in fields]


def shown(entry: Read | Action) -> dict[str, Any]:
    """An entry's example as each face makes it: the CLI's line, and the API's path with the values it sends (a
    read's query, an action's body)."""
    values = dict(entry.example.values)
    sent = dict(values)
    path = entry.path
    for key in re.findall(r"\{(\w+)\}", entry.path):
        path = path.replace("{" + key + "}", sent.pop(key))
    if isinstance(entry, Read):
        cli = ["factory", "engine", "get", path, *(f"{k}={v}" for k, v in sent.items())]
    else:
        cli = ["factory", "engine", "do", entry.name, *(f"{k}={v}" for k, v in values.items())]
    return {"cli": shlex.join(cli), "path": "/api/v1" + path, "values": sent}


def describe(topic: str = "", entry: str = "") -> dict[str, Any]:
    """The API as data: what `factory engine get /` and GET /api/v1/ answer. `topic` narrows it to one topic's
    entries, `entry` to the entries of that name; none: every one."""
    if topic and topic not in TOPICS:
        raise Refused(f"no topic {topic}: one of {', '.join(TOPICS)}", 400, "unknown-topic")

    def asked(x: Read | Action | Stream) -> bool:
        return (not topic or x.topic.id == topic) and (not entry or x.name == entry)

    reads = [r for r in READS.values() if asked(r)]
    actions = [a for a in ACTIONS.values() if asked(a)]
    streams = [x for x in STREAMS if asked(x)]
    if entry and not (reads or actions or streams):
        raise Refused(f"no read, action or stream named {entry}" + (f" in {topic}" if topic else "")
                      + " (GET / lists them)", 404, "not-found")
    return {"api": VERSION,
            "topics": [{"id": t.id, "says": t.says} for t in TOPICS.values() if not topic or t.id == topic],
            "reads": [{"name": r.name, "topic": r.topic.id, "method": "GET", "path": "/api/v1" + r.path,
                       "says": r.says, "scope": r.scope, "desk": r.desk, "options": _fields(r.options),
                       "answer": {"many": r.many, "keys": _fields(r.answer)}, "example": shown(r)} for r in reads],
            "actions": [{"name": a.name, "topic": a.topic.id, "method": "POST", "path": "/api/v1" + a.path,
                         "says": a.says, "scope": a.scope, "preview": a.preview is not None,
                         "fields": _fields(a.fields), "example": shown(a)} for a in actions],
            "streams": [{"name": x.name, "topic": x.topic.id, "method": "GET", "path": x.path, "says": x.says,
                         "scope": x.scope} for x in streams]}
```

```python
# engine/engine/api.py — STREAMS, after TOPICS
STREAMS = (Stream("live", "/api/v1/live", "the live stream of the reads named (read=kind or kind:scope, repeated; "
                  "seen=key@version for what is held; resume=1 on a stream opened again): a beat while nothing changes, a read's new version as it "
                  "changes (Server-Sent Events)", "read", _stream, topic=TABLE),)
```

The backlog's filters say themselves where they are declared:

```python
# plugins/factory/sfactory/board.py — replaces the Filters fields (its methods stay as they are)
@dataclass(frozen=True)
class Filters:
    """A backlog view's filters; each field's `says` is what the backlog read takes it as (engine/api.py), its meaning
    only: the read adds the field's default itself, so no sentence restates one."""

    view: str = field(default="board", metadata={"says": f"one of {', '.join(VIEWS)}"})
    q: str = field(default="", metadata={"says": "words a task's key, title or text holds"})
    kind: str = field(default="", metadata={"says": "only tasks of this kind"})
    department: str = field(default="", metadata={"says": "only tasks of this department"})
    bucket: str = field(default="", metadata={"says": "only tasks in this bucket"})
    priority: str = field(default="", metadata={"says": "only tasks of this priority, e.g. P1"})
    size: str = field(default="", metadata={"says": "only tasks of this size, e.g. M"})
    column: str = field(default="", metadata={"says": "only tasks in this column"})
    blocked: bool = field(default=False, metadata={"says": "1: only blocked tasks"})
    in_flow: bool = field(default=False, metadata={"says": "1: only tasks a run works on"})
    has_pr: bool = field(default=False, metadata={"says": "1: only tasks with a pull request"})
    # Done and Dropped: the open work's (CURRENT), the last N days, or None: every one
    days: int | str | None = field(default=CURRENT, metadata={
        "says": f"how far back Done and Dropped reach: a whole number of days, {ALL} for every one, or {CURRENT} for "
                "the open work's"})  # ALL: already imported from .ui.listview
    lanes: str = field(default="bucket", metadata={"says": f"the lanes, one of {', '.join(LANES)}"})
    sort: str = field(default="key", metadata={"says": f"one of {', '.join(SORTS)}, a leading - for the other way"})
    fold: tuple[str, ...] = field(default=(), metadata={"says": "lanes folded to their header, comma-separated"})
```

The document, rendered by the CLI face from the table's answer:

```python
# plugins/factory/sfactory/apidoc.py
"""The engine's API as a document: rendered from the table's own answer (`GET /api/v1/`, engine/api.py), never
written by hand. `factory doc show api` prints it."""

from __future__ import annotations

from typing import Any


def _table(rows: list[dict[str, Any]], first: str) -> list[str]:
    if not rows:
        return ["None.", ""]
    out = [f"| {first} | Required | What it is |", "|---|---|---|"]
    out += [f"| `{r['name']}` | {'yes' if r['required'] else 'no'} | {r['says']} |" for r in rows]
    return out + [""]


def render(table: dict[str, Any]) -> str:
    """The table as Markdown: its topics, then each topic's reads (options, answer, example) and actions (fields,
    example), in the table's order."""
    out = ["# The engine's API", "",
           "Generated from the engine's one table (engine/api.py). `factory engine get / topic=<id>` or "
           "`entry=<name>` answers the same as data; every read is `factory engine get PATH key=value`, every action "
           "`factory engine do ACTION key=value [--preview]`, or the API at `/api/v1` with a token.", "",
           "| Topic | What it covers |", "|---|---|"]
    out += [f"| [{t['id']}](#{t['id']}) | {t['says']} |" for t in table["topics"]]
    out.append("")
    for t in table["topics"]:
        out += [f"## {t['id']}", "", t["says"], ""]
        for r in (r for r in table["reads"] if r["topic"] == t["id"]):
            answer = r["answer"]
            out += [f"### `{r['name']}`: GET {r['path']}", "", r["says"], "", "Options:", ""]
            out += _table(r["options"], "Option")
            out += ["Answer" + (", a list of items with these keys:" if answer["many"] else ":"), ""]
            out += _table(answer["keys"], "Key")
            out += ["Example:", "", f"    {r['example']['cli']}", ""]
        for a in (a for a in table["actions"] if a["topic"] == t["id"]):
            out += [f"### `{a['name']}`: POST {a['path']}", "",
                    a["says"] + (" It previews first (POST …/preview)." if a["preview"] else ""), "", "Fields:", ""]
            out += _table(a["fields"], "Field")
            out += ["Example:", "", f"    {a['example']['cli']}", ""]
        for x in (x for x in table["streams"] if x["topic"] == t["id"]):
            out += [f"### stream `{x['name']}`: GET {x['path']}", "", x["says"], ""]
    return "\n".join(out)
```

```python
# plugins/factory/sfactory/cli.py — replaces doc_show
def doc_show(name: str) -> int:
    """Print the factory's own document `name`: a generated one (`api`, the engine's table on the current build), or
    its docs folder's, without .md; 1 with the names there are."""
    from . import apidoc, org
    from . import engine as factory_engine

    if name == "api":
        answer = factory_engine.get("/")
        if "data" not in answer:
            print(f"factory doc show: {answer['error']['message']}", file=sys.stderr)
            return 1
        print(apidoc.render(answer["data"]))
        return 0
    folder = (org.FACTORY_ROOT / "docs").resolve()
    path = (folder / f"{name}.md").resolve()
    if not path.is_relative_to(folder) or not path.is_file():
        names = sorted(["api", *(str(p.relative_to(folder).with_suffix("")) for p in folder.glob("*.md"))])
        print(f"factory doc show: no document `{name}` (there are {', '.join(names)}; and tasks/<id> under tasks)",
              file=sys.stderr)
        return 1
    print(path.read_text(), end="")
    return 0
```

The remote CLI asks for the one entry it needs:

```python
# plugins/factory/sfactory/agent.py — in remote(), the lookup of the action
    table = _call(str(url), "/?" + urllib.parse.urlencode({"entry": target}), None, token)
    action = next((a for a in table["actions"] if a["name"] == target), None)
```

The first of those two lines replaces `table = _call(str(url), "/", None, token)`. A name the table doesn't have is
refused 404 by the table. `_call` raises `AgentError` with the table's message, which names the table's own read
(`GET / lists them`), never a face's command, so it holds for the fleet's `factory fleet get` too. The
`action is None` branch stays for a name that is only a read's, and keeps its own words.

The engine CLI's words:

```python
# engine/engine/cli.py — the get and do parsers
    gt = sub.add_parser("get", help="any read of the one table, as JSON (`get /` lists every read and action; "
                                    "`get / topic=runs` one topic's, `get / entry=ruler` one entry; "
                                    "`factory doc show api` the document)")
    gt.add_argument("path")
    gt.add_argument("values", nargs="*", help="key=value: the read's options (`get / entry=<read>` names them)")
    do = sub.add_parser("do", help="any action of the one table, as JSON (--preview: what it would change)")
    do.add_argument("action")
    do.add_argument("values", nargs="*", help="key=value: the action's fields (`get / entry=<action>` names them)")
    do.add_argument("--preview", action="store_true")
```

In `cmd_table`, the two messages become `f"factory engine: no read at {a.path} (`factory engine get /` lists them,
`factory doc show api` says each)"` and `f"factory engine: no action {a.action} (`factory engine get /` lists them,
`factory doc show api` says each)"`.

The table answers while the engine is off: `run` no longer connects before `get` and `do`, and `cmd_table` reaches
the engine on an entry's first call to `on_engine`:

```python
# engine/engine/cli.py — in run(), before the connect every other command still makes
        if a.command in ("get", "do"):  # the table: the engine is reached only by an entry that asks it
            return await cmd_table(Connect(settings), settings, a)
```

```python
# engine/engine/cli.py — beside cmd_table
class Connect:
    """The engine's client, reached on first use: an entry that asks no engine (the table's own `routes`) answers
    while it is off; one that asks is refused in the same words `run` gives when nothing answers."""

    def __init__(self, settings: EngineSettings) -> None:
        self._settings, self._client = settings, None

    async def __call__(self) -> Client:
        if self._client is None:
            try:
                self._client = await get_client(self._settings.temporal)
            except Exception:  # noqa: BLE001 — refused, unreachable or not up yet: one sentence, never a traceback
                raise ops.OpError(f"the engine is off (nothing answers at {self._settings.temporal.server_url}); "
                                  "start it with `factory engine start`") from None
        return self._client
```

`cmd_table` takes `connect: Connect` in place of `client`, and its `on_engine` becomes
`asyncio.run_coroutine_threadsafe(_on(op), loop).result()` with `async def _on(op): return await op(await connect())`.
The `OpError` reaches `api.perform`, which turns it into `Refused`, so the CLI prints the refusal as JSON and exits 1,
as it does for every refusal.

### What the test's world holds

`engine/tests/test_every_entry.py` builds one world per test class (in `setUpClass`, torn down in
`tearDownClass`). It builds everything from existing fixtures and fakes; nothing reaches the network:

- **The project.** `repo_fixture.make_repo` with a `[deploy]` block (as `test_production.py` writes it), so
  `product-production` answers an object. It adds a flow `SAMPLE.process` with a step `SAMPLE.step`, written into
  `.factory/processes/` before the commit.
- **The engine.** One Temporal dev server (`tests.devserver.local_env`, as `test_flows_desk.EngineFlowsTest` starts
  it) gives `on_engine` a real client, so `engine`, `stuck-runs`, `feeds`, `projects`, `reconcile`'s preview and the
  rest read a real server. No worker is needed: no example starts a run.
- **The run.** An ended run `SAMPLE.run` in the run log, with step attempt `SAMPLE.seq` keeping `SAMPLE.kept`. Because
  the run has ended, `flow-watch` answers `ended` at once.
- **The waiting runs.** Two more runs of `SAMPLE.process` in the run log, written through `runlog`'s own writer as
  `brief.waiting` reads them: one waiting at a person step with a readable wait (a decision `decisions` lists), and
  one whose wait can't be read, so `decisions` answers an item with `unread` too.
- **The other records.** An engine deploy `SAMPLE.deploy`, a task `SAMPLE.task` in the project's tracker, a report
  `SAMPLE.report`, a CI pipeline `SAMPLE.pipeline` in the copy the CI feed keeps, one recorded change in the actions
  log, and one fleet machine in the registry. Each goes through the module that writes that record, as the existing
  tests do (the change log's writer; the fleet registry, as `test_fleet.py` joins one).
- **What the previews read.** Each action's preview reads state; the world holds what each reads (a draft of
  `SAMPLE.process` for the draft actions, a rollout of the project for the production actions, and so on), written
  through its owning module. The build lists them as it fills the examples: a preview that refuses on the world means
  the world lacks a record, and the record is added.

Which record gives each `many` read its item (test 6 requires at least one):

| Read | Its item on the world |
|---|---|
| `machines` | the fleet machine |
| `feeds`, `readings` | the feeds and readings the engine declares itself (`engine.live.build`'s readings) |
| `projects` | the project |
| `blocks` | the shipped library's blocks |
| `runs` | `SAMPLE.run` and the two waiting runs |
| `deploys` | `SAMPLE.deploy` |
| `templates` | the factory's shipped templates |
| `production-policy` | the policy's declared settings (`deploy/policy.SETTINGS`) |
| `causes` | the endings' declared classes |
| `at-once` | the declared concurrency settings |
| `decisions` | the two waiting runs |
| `actions` | the recorded change |
- **GitHub.** `test_flows_desk.no_github(case, [])` and `ci_fulltests.read` patched to `samples.ci_tests()`.
- **The hub.** `engine.live.build(readings, …)`, so `live` answers its measures.
- **The project's id.** The world swaps `SAMPLE.project` for its own project's id in every example's values (its id
  comes from its origin, `sfactory/identity.py`).

When an example can't answer on the world, the world is extended: no entry is exempt by name.

## Principles

- principles.reuse: Reuses `Field` for options and answer keys, the `routes` read for narrowing (no new path), `perform` as the one place every face passes through, `sfactory/engine.py` `get` for the document (as `factory config history` reads the table), `doc_show` for showing it, and the existing fixtures (`make_repo`, `local_env`, `no_github`, `live.build`). New things, each weighed: `Topic` (weighed against a string tag, which has no sentence and no import-time check), `Example` (against a plain CLI string, which needs parsing to run and to render as an HTTP call), `Options` (against filtering the dict, which hides a handler's undeclared read instead of failing it), `apidoc.py` (against a `docs/api.md` file, which would be a hand-kept copy; `taskfiles`' marker blocks render into a committed file, and that is the copy the ask rules out), `keys_of` (against a dict of sentences in `api.py`, a second owner of each type's fields), and `Connect` (against a per-entry "needs the engine" flag, a second fact beside what the handler does, or a list of commands that skip the connect).
- principles.a-flow: No behaviour a person tunes. This is the table's contract and a read-only document. No flow, step or engine path is added, and no state changes: `describe` and `render` only read.
- principles.generic: Names no project. The samples are the conventional `owner/repo` and a shipped flow's id, and the fixture's project is substituted for them. It holds for every client of the API (CLI, HTTP, the remote fleet CLI, any agent client).
- principles.root-cause: The root cause is that a read's options and answer were prose in `says`, so nothing could check them, and the ruler, flow and backlog `says` had already drifted from the code. They become data the handler is bound to (`Options`), and a test runs each example. The next read is held by construction: it can't be declared without them (required keyword fields), and it can't read an option it doesn't declare. The class of drift is closed for defaults too: no sentence holds a default as a literal; a default that is a value is read from the field or constant the code uses.
- principles.simple: Each part traces to one of the ask's bullets: topic and `TOPICS` (the topics), options and `Options` (the handler gets only what it declares), answer and many (what it answers), `Example` and `SAMPLE` (one example, run on a fixture), `describe(topic, entry)` (one topic or entry), `apidoc` and `Connect` (the generated document, there whenever the engine is installed). Streams get only `topic`, and actions only `topic` and `example`. There is no JSON schema, no OpenAPI and no per-key types.
- principles.prior-art: OpenAPI, taken: operation tags (topics), described parameters and response properties, and one example per operation; left: full schemas, still deferred (platform.md §3). kubectl `api-resources` and `explain`, taken: asking for one resource's description rather than the whole spec. GitHub's REST docs, taken: grouped by category and generated from the description, never by hand. Stripe, taken: refusing an unknown parameter by name.
- principles.scales: A new read, action or topic is one entry of data. Narrowing by topic or entry keeps the answer small at any number of entries. The document and the test iterate the table, and neither lists an entry by name.
- principles.a-setting: No setting. The topics and the samples describe; they decide no behaviour a person would tune.
- principles.one-owner: The table owns every entry's facts. `says` loses the option and key lists it duplicated. The backlog's options are owned by `board.Filters` (metadata) and derived, their defaults read from the fields. An answer key's sentence lives where its type is declared: a dataclass field's `metadata["says"]` (derived by `keys_of`), or a `(key, says)` tuple beside the function that builds the answer (`CARD_KEYS`, `BOARD_KEYS`); `api.py` lists keys only for an answer its own handler builds. A topic's sentence names its area, not its entries, which each entry's `topic` owns. The document is rendered from the table on each ask and never stored. Where a handler names an option that the table declares, `Options` is the check between the two.
- principles.one-pattern: No page: the Desk is unchanged. The document is Markdown tables in the same form `factory doc show` prints for any document.
- principles.decision-first: The document opens with the topics and what each covers. An agent asks one topic (`factory engine get / topic=runs`) and reads the entry it needs: what it answers first, then its options and example.
- principles.no-magic-values: No value decides behaviour. The page size in `PER`'s sentence is `ui_list.Spec.per`, read rather than restated, and a backlog filter's default is its field's `default`. The test holds a sentence to being there (not empty), never to a chosen length. The world's test waits on no timer: the sample run has ended, so `flow-watch` answers at once, and the dev server is asked, never slept on.
- principles.code-over-agent: No agent step or skill changes. An agent gets the facts from code (`get / topic=`, `factory doc show api`) instead of guessing from prose or reading the stores.

## Constraints & Verification

- **Names.** `Topic`, `TOPICS`, `Sample`, `SAMPLE`, `Example`, `Options`, `Undeclared`, `options()`, `shown()`,
  `describe(topic, entry)`, `keys_of`, `DAYS`, `PER`, `PAGE`, `PAGED`, `RUN_ID`, `BACKLOG_OPTIONS` in
  `engine/engine/api.py`. `CARD_KEYS` and `BOARD_KEYS` in `plugins/factory/sfactory/board.py`. `Connect` in
  `engine/engine/cli.py`. `render` in `plugins/factory/sfactory/apidoc.py`. The test file is `engine/tests/test_every_entry.py`, with
  `unittest` classes named for what they promise, as in `test_every_face.py`.
- **Imports.** `sfactory/apidoc.py` is standard library only and imports nothing of the engine. `doc_show` reaches
  the engine only through `sfactory.engine.get`. `api.py` reaches `board.Filters` as `factory_board.Filters` (already
  imported).
- **Errors.**
  - An option a read does not declare: `Refused` 400 `unknown-option`, naming one such option, the read's options
    and the routes read (`GET / with entry=<read> says each`). The table's words name no face's command.
  - A handler asking for an undeclared option: `Undeclared`, never caught as a refusal. `perform` lets it through,
    the server answers 500 "failed" and logs the kind, and the test fails (test 10 holds the 500).
  - An unknown topic: 400 `unknown-topic`, listing the ids.
  - An unknown entry: 404 `not-found`, "no read, action or stream named <name> (GET / lists them)".
  - The engine installed but off: `get /` (with or without `topic=`/`entry=`) and `factory doc show api` answer, as
    the routes read asks no engine. An entry that asks the engine is refused: "the engine is off (nothing answers at
    <address>); start it with `factory engine start`", exit 1 (test 14).
  - `factory doc show api` with no engine installed: the "not installed" exit that `factory_engine.get` already
    gives, its message and exit 1. With the table refusing: its message, and exit 1 (test 12 holds both).
- **Values.** The HTTP server drops blank query values (`parse_qs` without `keep_blank_values`). A blank option
  therefore reaches a read as absent, as today. `Options` doesn't change that.
- **Keep.**
  - The answer's existing keys (`api`, `reads`, `actions`, `streams`, and each entry's `name`, `method`, `path`,
    `says`, `scope`, `desk`, `preview`, `fields`): `agent.remote`, `test_api.py` and `test_fleet.py` read them.
  - `Action.fields`, as they are.
  - `Read.settings` and `Action.settings`, which `test_every_face.py` holds.
- **Don't.**
  - Don't write `docs/api.md`.
  - Don't list an entry by name in the test, or exempt one.
  - Don't put option lists or key lists back into `says`, and don't write a default as a literal in any sentence.
  - Don't keep an answer key's sentence in `api.py` when its type is declared elsewhere.
  - Don't wrap an action's values in `Options`.
  - Don't catch `Undeclared` as a refusal.
  - Don't add a cap or a cut to `describe`: narrowing is by topic and entry only.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | `test_every_entry_names_a_declared_topic_and_every_topic_has_entries` | `engine/tests/test_every_entry.py` | unit | Every read, action and stream's `topic` is in `TOPICS`. Every topic has at least one entry and a sentence that is not empty. |
| 2 | `test_every_read_declares_its_path_values_as_required_options` | `engine/tests/test_every_entry.py` | unit | Each `{placeholder}` of a read's path is one of its options with `required=True`. Option names are unique, and each option says something. |
| 3 | `test_every_example_calls_its_own_entry_with_what_it_takes` | `engine/tests/test_every_entry.py` | unit | A read's example fills its path (`api.match("GET", shown(r)["path"] minus /api/v1)` is that read), gives only declared options, and gives every required one. An action's example gives only its fields (a field named with `<…>` matches its prefix family, e.g. `in.<input>` takes `in.title`) and every required one. |
| 4 | `test_a_read_refuses_an_option_it_does_not_declare` | `engine/tests/test_every_entry.py` | unit | For every read, `perform` with its example plus `nonsense=1` raises `Refused` with status 400 and code `unknown-option`, and its words name `nonsense`. It is refused before the handler runs, so no world is needed. |
| 5 | `test_a_handler_that_asks_for_an_undeclared_option_fails` | `engine/tests/test_every_entry.py` | unit | A `Read` built in the test, whose handler calls `p.get("hidden")` with `options=()`, raises `Undeclared` through `perform`. `Options` answers `get`, `[]` and `in` for a declared name, and iterates only what was sent. |
| 6 | `test_every_read_example_answers_with_the_keys_it_describes` | `engine/tests/test_every_entry.py` | integration (Temporal dev server, the world above) | For every read, `api.run` of its example on the world returns a value and no `Refused`. The answer is a list exactly when `many`. Every top-level key (every item's, when `many`) is one the read describes, and every key it describes as required is present. For a `many` read, the world holds at least one item (the world's table says which record gives it). `decisions` answers the unreadable run's item with `unread`. The keys and option reads are proven on the paths the world takes; a key only a failing store gives is declared not required and held by review. |
| 7 | `test_every_action_example_answers` | `engine/tests/test_every_entry.py` | integration (the same world) | For every action with a preview, the preview of its example on the world returns a value, never a `Refused` nor another exception: a preview that refuses on the world means the world lacks a record, and the world is extended. For an action with no preview, test 3 is its check and it is not run, because running it acts on the engine (see Open Questions). |
| 8 | `test_one_topic_or_one_entry_is_exactly_those_entries` | `engine/tests/test_every_entry.py` | unit | Through `api.perform(api.READS["routes"], …)`: for each topic, every answered entry has that topic and every entry of that topic is answered. For each entry name, exactly the entries of that name; for every name shared by a read and an action (`set(api.READS) & set(api.ACTIONS)`, derived, never listed), `entry=<name>` gives exactly that read and that action. No option gives every entry of the table. An unknown topic gives 400 `unknown-topic`, an unknown name 404. |
| 9 | `test_the_api_document_is_the_table` | `engine/tests/test_every_entry.py` | unit | `apidoc.render(api.describe())` has a `## <id>` per topic in `TOPICS` order, and under it every entry of that topic with its example's `cli` line. (`doc_show` is test 12's.) |
| 10 | `test_a_preview_changes_nothing_and_the_table_describes_itself` (extended) | `engine/tests/test_api.py` | integration (served Desk, HTTP) | `GET /api/v1/?topic=runs` answers only `runs` entries, and `?entry=spend-on` exactly one action. `GET /api/v1/runs?nonsense=1` answers 400 `unknown-option`. A read added to `api.READS` for the test (`patch.dict`), whose handler calls `p.get("hidden")` with `options=()`, answers 500 over HTTP, never a 4xx refusal. |
| 11 | `test_render_groups_each_entry_under_its_topic` | `tests/test_apidoc.py` | unit | A two-topic table built in the test: one section per topic in its order, a read's options, answer ("a list of items" when many) and example, an action's fields and example, a stream's line, and no ANSI colour. |
| 12 | `test_doc_show_api_prints_the_engine_table_and_its_refusal` | `tests/test_apidoc.py` | unit | `doc_show("api")` with `sfactory.engine.get` patched: prints `render(data)` and returns 0; prints the table's refusal and returns 1; with `get` answering the engine's "not installed" error, prints that message and returns 1. An unknown name lists `api` among the documents. |
| 13 | `test_remote_asks_the_table_for_the_one_action` | `engine/tests/test_fleet.py` | integration (served Desk, as the file's remote tests) | With `agent._call` wrapped to record its paths, `agent.remote("do", "fleet-set", …)` asks the table at `/?entry=fleet-set`, not `/`. `agent.remote("do", "nonsense", [])` raises `AgentError` carrying the table's 404 words ("no read, action or stream named nonsense"). |
| 14 | `test_the_table_answers_while_the_engine_is_off` | `engine/tests/test_every_entry.py` | unit | With `cli.get_client` patched to raise, `cli.run(["get", "/", "entry=ruler"])` prints that one entry and returns 0, and `cli.run(["get", "/engine"])` prints the "the engine is off" refusal and returns 1. |

Existing fixtures to reuse:

- `engine/tests/repo_fixture.py` `make_repo`.
- `engine/tests/devserver.py` `local_env`, and its setup as `test_flows_desk.EngineFlowsTest` does it.
- `engine/tests/test_flows_desk.py` `no_github`.
- `engine/desk/samples.ci_tests()`.
- `engine/live.py` `build`.
- `test_desk.Isolated` for temp install paths.
- `test_api.ServedApiTest.call` for HTTP.

The existing tests that call reads through `perform`, and must keep passing with `Options`:

- `engine/tests/test_every_face.py`
- `engine/tests/test_api.py`
- `engine/tests/test_fleet.py`
- `engine/tests/test_production.py`
- `engine/tests/test_backlog_engine.py`
- `engine/tests/test_flows_desk.py`
- `engine/tests/test_support.py`
- `engine/tests/test_endings_faces.py`
- `engine/tests/test_desk.py`

## Implementation Checklist

1. [x] Add `metadata["says"]` to each field of `Filters` in `plugins/factory/sfactory/board.py`, as shown (its meaning
   only, no default), and declare `CARD_KEYS` and `BOARD_KEYS` beside `card_json` and `board_json`.
2. [x] Add `metadata["says"]` to each field of `Run` in `plugins/factory/sfactory/runlog.py`, of `FlowsView`, `FlowView`
   and `CostsView` in `engine/engine/ops.py`, of `SettingsView` in `engine/engine/backlog.py`, of `Block` in
   `plugins/factory/sfactory/sdlc.py` and of `Snapshot` in `plugins/factory/sfactory/ci/model.py`.
3. [x] Add `Topic`, `TOPICS`, `Sample`, `SAMPLE`, `Example`, `Undeclared`, `Options`, `options()` and `keys_of` to
   `engine/engine/api.py`. Give `Read`, `Action` and `Stream` their new keyword-only fields. Add `DAYS`, `PER`,
   `PAGE`, `PAGED`, `RUN_ID` and `BACKLOG_OPTIONS` (with `_filter_option`).
4. [x] Type every read handler and the helpers it calls in `engine/engine/api.py` as taking `Mapping[str, str]`, and make
   `perform` hand a read `options(entry, values)`.
5. [x] Fill in every entry of `READS`, `ACTIONS` and `STREAMS` in `engine/engine/api.py`: its topic per the topic table,
   its options per the options table, its answer and `many` per the answer table (`keys_of` for a dataclass answer,
   `CARD_KEYS`/`BOARD_KEYS` for the board's, a list beside the handler only for what the handler builds itself), and
   its example from `SAMPLE`. Cut each read's `says` to what it answers, with no default written as a literal.
6. [x] Replace `describe` with `describe(topic, entry)` and `shown` in `engine/engine/api.py`, and make the `routes` read
   pass its options.
7. [x] Update the `get` and `do` help texts and the two "no read / no action" messages in `engine/engine/cli.py`, add
   `Connect`, and make `run` hand `cmd_table` a `Connect` before it connects for any other command.
8. [x] Make `remote` in `plugins/factory/sfactory/agent.py` ask for `/?entry=<action>`.
9. [x] Create `plugins/factory/sfactory/apidoc.py` with `render`.
10. [x] Replace `doc_show` in `plugins/factory/sfactory/cli.py` so it serves the generated `api` document.
11. [x] Update `docs/designs/platform.md` §2 and §3 (the entry's facts as data, narrowing, the generated document; the
    "**Resources:**" list becomes a pointer to `TOPICS` and `GET /api/v1/?topic=`; OpenAPI still deferred).
12. [x] Add the "A read or an action" line to the "Adding" list in `CLAUDE.md`.
13. [x] Create `engine/tests/test_every_entry.py` with the world (its waiting runs, change, fleet machine and what the
    previews read) and tests 1–9 and 14.
14. [x] Extend `test_a_preview_changes_nothing_and_the_table_describes_itself` in `engine/tests/test_api.py` (test 10).
15. [x] Add test 13 to `engine/tests/test_fleet.py`.
16. [x] Create `tests/test_apidoc.py` (tests 11–12).
17. [x] Run the tests named in Testing Approach (the new files, the extended tests, and the existing perform-calling
    tests listed there) and fix what they report. Then run `(cd engine && python -m mypy engine)`.

## Acceptance Criteria

- [x] `engine/engine/api.py` declares `TOPICS` once, each `Topic` with a sentence. Every `Read`, `Action` and `Stream` names one, and an entry without a topic or an example can't be constructed (required keyword fields). Test 1.
- [x] Every `Read` declares `options` (its path values as required options) and `answer` (top-level keys with a sentence, `many` for a list). Tests 2 and 6.
- [x] `api.perform` refuses a read given an option it does not declare (400 `unknown-option`, naming the read's options) and hands its handler an `Options`. Asking that for an undeclared name raises `Undeclared`. Tests 4, 5 and 10.
- [x] Every read's example answers on the fixture world with only described keys and every required one. Every action's preview example answers with a value, never a refusal or an exception. Every example calls its own entry with only what it takes. Tests 3, 6 and 7.
- [x] Every answer key's sentence is declared where its type is: a dataclass field's `metadata["says"]` (`keys_of`), or `CARD_KEYS`/`BOARD_KEYS` in `board.py`; no sentence holds a default as a literal. Reading the modules named in the Files table; a field with no sentence fails at import (test 6 runs the import).
- [x] With the engine installed but off, `factory engine get /` (and `topic=`/`entry=`) and `factory doc show api` answer the table; a read that asks the engine says the engine is off. Test 14.
- [x] `GET /api/v1/` and `factory engine get /` take `topic=` and `entry=` and answer exactly those entries. With neither, they answer the whole table, with `topics` and, per entry, `topic`, `example`, and for a read `options` and `answer`. Tests 8 and 10.
- [x] `factory doc show api` prints the API's document rendered from the current build's table by `sfactory/apidoc.py`, and the repository holds no hand-written API document. Tests 9, 11 and 12, and reading `docs/`.
- [x] A read's `says` no longer lists its options or its answer's keys. The ruler's `since` says that none means every run, as the code does. Reading `engine/engine/api.py`.
- [x] `plugins/factory/sfactory/agent.py` `remote` asks the table for the one action it calls, and an unknown name reaches the person in the table's words, which name no face. Test 13.
- [x] `docs/designs/platform.md` and `CLAUDE.md` say where a read's or an action's facts live and how an agent asks for them. Reading both.

## Open Questions

- [ ] Should an action's handler also be held to its declared fields (refused when it gets an undeclared one, and
  `Options` for actions)? Recommended: not in this task. The ask keeps actions' fields as they are, and the Desk's
  forms carry page keys (`back`, `then`, `keep`). The flow editor's vocabulary (`op`, `block`, `stage`, `f.<key>`, …,
  read in `ops.form_ops`/`form_changes`) and the tasks form's (`tasks_form`) are owned by the service that reads them.
  Holding actions to their fields means those services declare their forms as `Field` tuples the table takes. That
  is its own change of the service's form contract, best folded into the task that next changes those forms rather
  than filed now.
- [ ] Is a refusal in words an answer for an action's preview example (test 7)? Recommended: no (changed at review).
  A refusal also passes when the example itself is broken (a wrong id's 404, a blank field's "give the …"), so it
  proves only that the preview does not crash. A preview is held to a value, as a read is, and the world holds what
  each preview reads (a draft, a rollout at a wave, and so on): the rule "the world is extended, no entry is exempt"
  then holds for actions too.
- [ ] Should an action with no preview have its example run? Recommended: no, checked by test 3 only. Running it acts
  on the engine, and many such actions wait for the engine's record (read your writes, engineering rules §4), which a
  world with no worker never writes. That would be a wait the test can't end by an event. The check is by property
  (`preview is None`), not a list of names.
- [ ] Should the document be written to `docs/api.md` and kept fresh by a check, as `factory task render --check`
  does for `docs/BACKLOG.md`? Recommended: no. The ask says generated and never written by hand. Rendering on each ask
  from the current build has no copy to drift and needs no check. It follows the build the person runs, which is the
  API they call.
- [ ] Should `Read.settings` also appear in the table's answer? Recommended: not in this task. The ask names topic,
  options, answer and example, and `test_every_face.py` already holds the settings in code.
- [ ] Should this be split (reads' data; narrowing and document)? Recommended: no. It is one cohesive change of about
  seventeen files, the entries' data and the test that holds them land together, and a table half declared would fail
  its own test.
- [ ] The build: what the world's ids can't be. Recommended, and built: `SAMPLE` also holds an open, a waiting and a
  failed run, a machine, a checkout and a commit, and `deploy` takes the deploy id's own form (`%Y%m%dT%H%M%SZ`). The
  world swaps into each example what it can't choose (the run log's ids, the checkout, the config branch's commit), as
  it does the project's id.
- [ ] The build: `flow-change` had no field its preview example could change. Recommended, and built: the field
  `f.<setting>` (a step's setting), the one the flow editor's form already sends, is declared on the action. This is
  the one change to an action's fields. The handler is still not held to them (the first question).
- [ ] The build: answers built outside the Files table's modules. Recommended, and built (build 5, sent back by the
  review's bar): the design's rule holds for every one, so `api.py` lists only the keys its own handlers build.
  A dataclass answer says itself in its module (`metadata["says"]`, `keys_of`): `ops.EngineSnapshot`, `ops.Change`,
  `ops.RunPlaces`, `registry.Machine`, `feeds.FeedView`, `enginedeploy.Run`, `atonce.Shown`, `templates.Template`,
  `production.Production` and `ProductView`, and the live hub's `Measures` (`runtime/factory_runtime/live/core/hub.py`).
  A function-built answer has its `(key, says)` tuple beside the function (`api.said`): `brief.WAIT_KEYS` and
  `WAIT_KIND_KEYS` beside `waiting`, `ops.INBOX_KEYS` beside `inbox` (what its `extra` adds), the `ops` views'
  (`LANDING_KEYS`, `WATCH_KEYS`, `SETTINGS_KEYS`, `CONFIG_HISTORY_KEYS`, …), `flow.RULER_KEYS`, `limits.READING_KEYS`,
  `practices.RULES_KEYS` and `SHOWN_KEYS`, `usersettings.SHOWN_KEYS`, `ci/fulltests.SUMMARY_KEYS`,
  `health.STUCK_KEYS`, `support/service.AS_DATA_KEYS` and `readings.OVERVIEW_KEYS`. A key an answer gives only
  sometimes is in a second tuple, declared not required. Each of those files changes by these declarations only.
- [ ] The build: what `Run.as_dict` leaves out. Recommended, and built: `runlog.LEFT_OUT` (`root`, `says`) is the one
  list. `as_dict` drops those fields, and the `runs` read's answer is `keys_of(Run)` without them.
- [ ] The build: the world. Recommended, and built: a moved project (`test_flow_pin.Remote`) with its config branch in
  place of `repo_fixture.make_repo`, because the config branch's changes, the tracker and `config-revert` read that
  branch. Also: the CI provider's answers (`test_ci.FakeProvider`) and a rollout workflow that holds only its memo,
  waiting at its first wave. Then the world's own usage store and transcripts, so the spend reads never scan the
  laptop's, and feeds that answer as before their first read, since no worker answers a query. Last, a `gh` on the
  world's PATH that answers as GitHub does when it can't be reached.
- [ ] The build: `factory doc show api` when the engine isn't installed. `sfactory.engine.get` raises `SystemExit` with
  the message, so `doc_show` as the design writes it exits 1 with that message rather than returning 1 itself. Test 12
  holds that (the message and exit 1). Recommended: keep it. It is what the person sees either way.
- [ ] The build, sent back by the tests step (1 Jan, build 2): the engine's tests fail under Pants, and this change
  did not cause it. The tests tier's `changed` command is `pants --changed-since … --changed-dependents=direct`, so
  it runs the engine's tests when any engine module changes. This is the first change since #899 that touches
  `engine/engine/`. 280 of 3,348 tests failed, all in `engine/tests/`, and every failure is a file the Pants sandbox
  doesn't hold. No target in `engine/BUILD` brings `engine/infra/docker-compose.yml`, which `tests/devserver.py`
  reads for the pinned Temporal server, so every test against Temporal fails. Nor does one bring
  `engine/tests/histories/*.json` (the replay tests) or `docs/designs/design-system.md` (`test_desk_design`), or the
  plugin manifest (`test_desk.GitHubReadTest`: `''` for `solo`). A subprocess a test starts (`test_flow_desk`
  `test_figures_imports_no_page`, the desk in `DeskRestartTest`) can't import `factory_runtime`. `/costs` answers 500,
  which breaks `test_live_reads` (`overview.plan` on `/`), and a reading comes back `None` in
  `test_live_desk.ClockTest`. Run by unittest in the worktree's venv (the engine's own way, CLAUDE.md), each of these
  passes, apart from two the build's box refuses (binding a socket). CI runs the engine's suite by unittest in its own
  job, never by Pants. Pants itself is refused in the build's box, so no fix can be tried there. Answered since:
  #935 (the engine's tests pass under Pants) landed on main after this branch's last merge. It fixes each of these
  causes where it arises (`engine/BUILD` resources `infra` and `histories`, `//:docs`, the `.claude-plugin/` folder
  let back in `pants.toml`, absolute import roots for a child in `tests/isolation.py`, and a fixture source with
  its own origin in `test_desk.py`). So this build is done as built, and the tests step passes once the factory
  merges main into the branch again. Nothing of #935 is copied here. Under Pants, the missing compose file hid one real
  fault of this build, now fixed. The world made its two engine builds at the clock's time, against a deploy fixed at
  `20270101T090000Z`. After 09:00 UTC on 1 Jan the old build sorted newer than the deploy, and `production-rollback`
  had nothing to go back to. The world now dates each build from the deploy's id (`test_every_entry.py`), so the
  test passes at any hour.
- [ ] The build, sent back by the tests step again (1 Jan, build 3), with 282 failures of the same classes. That run
  tested `04b18f6`, which does not hold #935. Its log was written at 14:59:08, and the merge of main that brings #935
  (`6b0efae`) came at 14:59:09. Every failure is one of #935's causes: the compose file or the histories missing from
  the sandbox, `docs/`, the manifest, a child's import roots, the recorded install source, and the Desk's scan of
  this machine's transcripts. This build's own test failed only on the compose file, which `tests/devserver.py` now
  declares (`:infra`). Recommended: change nothing. The next tests step runs on `6b0efae`.
- [ ] The build, sent back by the review's bar (build 5): the engine off, as the CLI's table refuses it. Recommended,
  and built: `Connect` refuses it as `api.Refused(…, 503, "engine-down")`, the code and status the API gives for the
  same condition (`desk/server.py`), not as an `ops.OpError`, which would be a plain 400 `refused`. Its sentence is
  `cli.engine_off(settings)`, the one `run` also gives when it connects for every other command. Test 14 holds both:
  the code and the one sentence.
- [ ] The build, sent back by the review's bar (build 8): `feeds.py`, the kind-agnostic registry, imported `rescue`
  to word `FeedView.reason`. Recommended, and built: a kind owns its reasons (`Kind.reasons`, which delivery's
  `register` fills from `rescue.Reason`), `verdict` and `reason` say themselves in no one kind's words, and the
  `feeds` read gains one key, `reasons`: the words the feed's kind gives a verdict's reason, from its `Kind`. That
  key is one more than the `feeds` row of the answer table above lists (it now ends `verdict, reason, reasons`).
  It is how each kind's reasons are shown where the kinds are read, so no face or document names delivery's
  values in the registry.
