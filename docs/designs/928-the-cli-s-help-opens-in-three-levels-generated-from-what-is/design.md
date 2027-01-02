# #928: The CLI's help opens in three levels generated from what is declared, finds a command by words, and answers a wrong command with the nearest ones: today it hides commands and a guess gets the whole usage

**Design:** approved

## Description

An agent cannot find a command it does not already know. `factory --help` leaves out eight commands (`engine`, `cost`,
`rules`, `gh`, `flows`, `page`, `notify`, `dispatch`), because the top-level commands are dispatched by a hand-written
`if` chain in `sfactory/cli.py`. Placeholder subparsers and a usage docstring that nobody ever sees stand in for their
help. `factory engine get --help` never says that `get /` lists every read. A guess such as `factory engine log`,
`factory task list` or `factory run` gets argparse's whole usage and its list of choices.

After this change the CLI's commands are declared once, in one table (`cli.COMMANDS`): each has its topic, its sentence
and one example. Dispatch, help and search all read that table. The topics are one list (`sfactory/topics.py`), and
the engine's table of reads and actions names its topics from the same list. The help has three levels:

1. `factory` alone shows the topics.
2. `factory TOPIC` shows a topic's commands plus the engine's reads, actions and streams in it.
3. `factory COMMAND --help` shows a command's options and its example. `factory engine get PATH --help` and
   `factory engine do NAME --help` show one entry's options, answer and example.

`factory find WORDS` searches the topics and the CLI's commands, and the engine's entries through the `/` read's new
`words` option: the search of the table is a read of the table, so the API and the Desk answer it too (CLAUDE.md rule
12). Every parser is one shared class, so a
subcommand that does not exist answers with the nearest ones and the `find` line. A skill in the factory plugin
carries a one-line pointer to `factory find` into every session of every project, and Solo's `CLAUDE.md` carries the
same pointer.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/topics.py` | Create | The areas of the system, declared once: `Topic` and `TOPICS`. It holds the twelve topics moved from `engine/engine/api.py` and two new ones: `checks` (rules, practices, reviewers, lints; it also holds the engine's `rules`, `practices` and `lenses` reads and the `practice-set` action) and `docs` (documents and pages, which only the CLI has). Both the engine's table and the CLI's commands name a topic from it. |
| 2 | `plugins/factory/sfactory/cliparse.py` | Create | The one parser class every `factory` command builds (`Parser`), and the CLI's spelling of what the search finds: `command` (an item's command line), `spelled`, `nearest`, `unknown` and `rows`; the search itself is `search.py`'s (row 43). A subcommand that does not exist answers with its nearest siblings and the `factory find` line on stderr, exit 2, and never with the whole usage. `spelled` is the factory's one "a name spelled like this one" matcher. |
| 3 | `plugins/factory/sfactory/clihelp.py` | Create | The help and the search, drawn from the declarations. `Command` is the shape of one entry of the table. `command_item` and `topic_items` turn the CLI's commands and topics into the search's items, `overview` is level 1, `topic_page` level 2, and `found` is `factory find`: the CLI's topics and commands ranked here, then the entries the `/` read found (the table's items and its `words` answer are `search.py`'s, row 43). |
| 4 | `plugins/factory/sfactory/cli.py` | Modify | The dispatch becomes one table, `COMMANDS`, plus `BY_NAME`, in place of the `if` chain, the hand-written usage docstring and the placeholder subparsers. `main` answers `factory` alone (level 1) and `factory TOPIC` (level 2). It adds the example after `--help`, and answers an unknown command with the nearest ones. Three further changes: the new `find` command; `rules`, `notify` and `flows` parsed by `cliparse.Parser`; and the commands this module parses itself move into `local`. |
| 5 | `plugins/factory/sfactory/apidoc.py` | Modify | `entry(item, kind)`: one read, action or stream as the document says it. `render` builds the whole document from it, and `factory engine get PATH --help` prints it. Every topic is in the document; one with no entry of the table yet (`docs`) says so and names `factory TOPIC` for its commands. |
| 6 | `plugins/factory/sfactory/engine.py` | Modify | `HOST_COMMANDS` now declares each host command's sentence and options (`Host`), and `_options` reads them from there. `usage()` and `own_help()` generate `factory engine --help`: the host commands, then the engine CLI's own parser help. The hand-written usage block leaves the docstring. New `table_of(*values)` asks the `/` read (whole, or with `words=…` for `find`) and returns its answer, or why it is not there, without stopping the command. |
| 7 | `engine/engine/api.py` | Modify | `Topic`, the topic constants and `TOPICS` leave this file. Every entry names `factory_topics.<TOPIC>` from `sfactory/topics.py`, the one list. `describe` and the routes read list its topics. The routes read (`/`) gains the option `words`: the entries the words find, by what they weigh, best first (`search.searched`), with the answer keys `found` and `missing`. So `GET /api/v1/?words=…`, the Desk and `factory find` search the table by one code. |
| 8 | `engine/engine/factory.py` | Modify | Loads `apidoc`, `cliparse`, `search` and `topics` from `sfactory` for the engine's modules. |
| 9 | `engine/engine/cli.py` | Modify | The engine CLI's parser becomes `cliparse.Parser` with `nearby`: the host commands and every entry of the table. So `factory engine log` answers with the reads whose sentence has the word. `get` and `do` say in their own help that `get /` lists everything and that `factory find` searches it. `get PATH --help` and `do NAME --help` print that one entry (`entry_help`). |
| 10 | `engine/engine/worker.py` | Modify | Its parser is `cliparse.Parser` (the one parser class). |
| 11 | `plugins/factory/sfactory/tasks/cli.py` | Modify | Its parser is `cliparse.Parser`: `factory task list` answers `factory task board` (its help says "board, list or plan") and the `find` line. |
| 12 | `plugins/factory/sfactory/taskfiles.py` | Modify | Its parser is `cliparse.Parser`. |
| 13 | `plugins/factory/sfactory/merge/cli.py` | Modify | Its parser is `cliparse.Parser`. |
| 14 | `plugins/factory/sfactory/ci/cli.py` | Modify | Its parser is `cliparse.Parser`. |
| 15 | `plugins/factory/sfactory/practices.py` | Modify | Its parser is `cliparse.Parser`. |
| 16 | `plugins/factory/sfactory/sdlc.py` | Modify | Its parser is `cliparse.Parser`. |
| 17 | `plugins/factory/sfactory/machine/cli.py` | Modify | Its parser is `cliparse.Parser`. `--help` prints the parser's own help instead of the package docstring, and each subcommand carries its help line. `factory machine` alone prints that help. |
| 18 | `plugins/factory/sfactory/machine/__init__.py` | Modify | The usage block leaves the docstring, because the parser's help lines now own it. The prose about parts and order stays. |
| 19 | `plugins/factory/sfactory/gate.py` | Modify | Its parser is `cliparse.Parser`. |
| 20 | `plugins/factory/sfactory/agent.py` | Modify | Its parser is `cliparse.Parser`. |
| 21 | `plugins/factory/sfactory/lenses.py` | Modify | Its parser is `cliparse.Parser`. |
| 22 | `plugins/factory/sfactory/keptpage.py` | Modify | Its parser is `cliparse.Parser`. |
| 23 | `plugins/factory/sfactory/branches/tidy.py` | Modify | Its parser is `cliparse.Parser`. |
| 24 | `plugins/factory/sfactory/cost.py` | Modify | Declares its actions with their sentences (`ACTIONS`), taken from its usage docstring, which loses that block. `--help` lists them. A first word that is neither an action nor an option answers with the nearest action, instead of the report's "unrecognized arguments". The parser is `cliparse.Parser`. |
| 25 | `plugins/factory/sfactory/look/cli.py` | Modify | Its parser is `cliparse.Parser`. |
| 26 | `plugins/factory/sfactory/reports/cli.py` | Modify | Its parser is `cliparse.Parser`. |
| 27 | `plugins/factory/sfactory/evalselect.py` | Modify | `factory evals run -- CMD` is parsed by `cliparse.Parser`. `--help` answers with exit 0, and an unknown word answers with the nearest. |
| 28 | `plugins/factory/sfactory/dispatch_steps.py` | Modify | A word that is neither `look` nor `start` answers with the nearest through `cliparse.unknown`. |
| 29 | `plugins/factory/skills/find/SKILL.md` | Create | The pointer every session loads: a model-invocable skill whose description says to start at `factory find WORDS` for any fact about the system. Its description sits in every session's skill listing, in every project that loads the plugin. |
| 30 | `plugins/factory/skills/efficiency/SKILL.md` | Modify | The description loses its method clause (what it scans and samples) and keeps what it does and when. This frees listing budget for the pointer, because skillcheck SC019 holds all model-invocable descriptions to 8000 characters. |
| 31 | `plugins/factory/skills/upgrade/SKILL.md` | Modify | The description loses its method clause, for the same listing budget. |
| 32 | `CLAUDE.md` | Modify | Solo's pointer: one line after the opening paragraph saying that any fact about the system starts at `factory find WORDS`, before its files or stores. The "Adding" sentence on how an agent learns the API points at that line instead of naming its own entry points, so the file says it once. |
| 33 | `engine/tests/test_every_entry.py` | Modify | Topics come from `sfactory/topics.py`. Every topic holds an entry of the table, but those of the closed list `NO_ENTRY_YET` (`docs` only, with its reason); the list may only shrink. The API document lists every topic, and says of each in that list that it has no entry yet. |
| 34 | `engine/tests/test_help.py` | Create | Tests against the real table: every read and action is listed under its topic at level 2; the `/` read's `words` finds "cost", "time lost" and "a run's output file", and a plain question ("cost of a run", "why did a run fail", "outputs of a step", a word's other forms) finds what it asks for (membership, not order); `factory engine log` and `factory engine schedules` answer with the nearest; `get PATH --help` and `do NAME --help` say one entry, and `get --help`, `do --help` and a `get`/`do` with no target say theirs. |
| 35 | `tests/test_clihelp.py` | Create | The table, the levels, the search and the nearest answer, on the real commands and a sample table; every command's `--help`; a topic-named command needs a subcommand; every refusal's nearest answer; `engine.table_of`'s whys. Also: the pointer is among what a session of a fixture project loads, and it names a command that exists. |
| 36 | `tests/test_one_parser.py` | Create | No module of `sfactory` or `engine/engine` builds an `ArgumentParser`, by any imported name, or defines a class on it, but `cliparse.py`. There is no exception. A second parser class fails here, by file and line. |
| 37 | `tests/test_sfactory.py` | Modify | `factory run` is gone: it now answers with the nearest (the `runs` topic) and the `find` line, exit 2, where it used to exit through argparse's usage. |
| 38 | `engine/engine/desk/preview.py` | Modify | Its parser is `cliparse.Parser` (it already imports from `engine.factory`), so the one-parser check has no exception. |
| 39 | `plugins/factory/sfactory/reports/layout.py` | Modify | Its "did you mean" over state and stage names calls `cliparse.spelled`, the one spelling matcher, in place of its own `difflib.get_close_matches(…, n=1, cutoff=0.6)`. |
| 40 | `docs/designs/platform.md` | Modify | Lines 36 and 53: the topics are `TOPICS` in `plugins/factory/sfactory/topics.py`, which the table names; the `/` read also searches by `words`. |
| 41 | `tests/BUILD` | Modify | Overrides: `"test_one_parser.py": {"dependencies": [PLUGIN, ENGINE]}` (it scans both folders, as `test_one_reader.py` does), and `"test_clihelp.py": {"dependencies": [PLUGIN, ENGINE]}` (it reads the plugin's skills, as `test_skillcheck.py` does). |
| 42 | `tests/repo/test_pointer.py` | Create | Reads this repository's own `CLAUDE.md`, so it lives in `tests/repo/` with the tests whose subject is the repository: its pointer names `factory find`, a key of `cli.BY_NAME`. It reads no settings, so it is not one of `SELF_CHECKS` (whose own test requires each listed module to read them). |
| 43 | `plugins/factory/sfactory/search.py` | Create | The one search, of no face: `Item`, `words`, `rank`, `entries` and `searched`, moved out of `cliparse.py` and `clihelp.py` at the review (see Open Questions). The API's `/` read, `factory find` and the nearest answer rank by it, on an item's name, path, sentence and fields, never on a CLI command line. |
| 44 | `action.yml` | Modify | A `run:` that is a factory command line runs in the repo at `path` (`cd "$REPO" && python3 -m sfactory $RUN`), no longer with a leading `--repo`, which a command that acts on no one repo now refuses (see Open Questions). |

## Scope

```toml
blocked_by = ["926"]
```

## Technical Design

### The root cause and the class

The CLI has no declaration of its own commands. `cli.main` is an `if` chain that hands each word to a module's `main`.
The help stands beside it: a usage docstring argparse never prints, and placeholder subparsers that must be added by
hand for a command to show up in `--help`. Each module builds its own `argparse.ArgumentParser`, so every refusal is
argparse's usage dump. A new command appears in the dispatch and not in the help (task 799's `factory evals`, and
today eight others), and nothing says so.

The fix makes the declarations the only source:

- **One table of commands** (`cli.COMMANDS`). The dispatch is a lookup in it, so a command cannot exist without an
  entry, and level 1 and level 2 are drawn from it.
- **One list of topics** (`sfactory/topics.py`), read by the engine's table and the CLI alike.
- **Each command's options** come from its own parser (argparse already declares them). **Each entry's options,
  answer and example** come from the engine's table (task 926). Nothing restates either.
- **One parser class** (`cliparse.Parser`), held by `tests/test_one_parser.py`. Every command's refusal of a word it
  does not know is the nearest answer, at every depth.

### The three levels

```
factory                          level 1  clihelp.overview(COMMANDS)                          no engine needed
factory TOPIC                    level 2  clihelp.topic_page(topic, COMMANDS, table, why)      table = engine.table_of()
factory COMMAND --help           level 3  the command's own parser help, then "Example: …" from COMMANDS
factory engine get PATH --help   level 3  engine/cli.py entry_help → apidoc.entry(describe(entry=…))
factory engine do NAME --help    level 3  the same, for an action
factory find WORDS               search   clihelp.found(words, COMMANDS, answer, why)    answer = engine.table_of("words=…")
factory <nothing that exists>    refusal  cliparse.unknown(…): nearest, then "Search everything: factory find …"
```

Level 1 reads only `topics.TOPICS` and `COMMANDS`. It answers at once and needs no engine, so `factory --help` stays
as fast as today and still starts with `usage: factory`, which `tests/repo/test_launcher.py` checks.

Level 2 and `find` also read the engine's table. It comes from the `/` read through the installed build's engine CLI
(`engine.table_of()`, the same subprocess path `factory engine get` and `factory doc show api` use). The `/` read
answers while the engine is stopped. It needs only a build, because `engine/api.py` imports Temporal and pydantic, so
the plugin cannot import it. When no build is installed, or the build refuses, both answer with the CLI's commands and
say why the entries are missing. For level 2 the table is asked whole and filtered by topic on this side, so a build
older than this CLI, whose list lacks `checks` or `docs`, still answers. `find` asks the `/` read with `words=…`
(below); a build older than this CLI refuses the option, and `find` answers with the CLI's topics and commands and that
refusal as its why.

A topic whose id is also a command's name (`engine`, `fleet`, `ci`, `flows`) is that topic when the word is given
alone: `factory engine` is the engine topic, and `factory engine --help` is the command's level 3. Each of these four
commands does nothing alone today (it prints usage or refuses), so nothing that worked stops working. The docstring of
`topics.py` states the rule: a topic may share its id only with a command that needs a subcommand. Test 17 holds it:
the commands named like a topic are exactly these four, and each given nothing refuses for a missing subcommand or
prints its help, so a new collision fails the test and has to be decided.

### The topics and where each command sits

| Topic | Its sentence (the twelve from api.py unchanged but `api`) | Commands |
|---|---|---|
| `engine` | the engine on this machine and how it runs … | `engine`, `doctor`, `agent` |
| `fleet` | the machines that make up the fleet and each one's part in it | `fleet`, `machine`, `notify` |
| `projects` | the projects the engine serves and how each one is set up | `config`, `branches`, `upgrade` |
| `flows` | the flows a project runs, what they are made of, and what starts them | `sdlc`, `flows`, `step`, `dispatch` (hidden) |
| `runs` | flow runs: what they did, where they stand, and steering them | none (the engine's reads) |
| `decisions` | what runs wait for from a person, and answering it | `inbox`, `brief` |
| `tasks` | each project's work: its tasks and what is done to them | `task`, `gh` |
| `ci` | continuous integration and landing on the default branch | `ci`, `verify`, `evals`, `pr` |
| `production` | what runs in production and how it gets there | none |
| `measures` | how the line does, in numbers, and the record of what changed | `cost`, `efficiency` |
| `support` | support cases and what support may do | none |
| `checks` (new) | the rules the work is held to, the reviewers that judge it and the checks that hold them | `rules`, `practices`, `lenses`, `skillcheck`, `spec`, `os` |
| `docs` (new) | documents and pages: the factory's own, and those a step writes for a person | `doc`, `page`, `report`, `look` |
| `api` | finding your way: the CLI's commands and the engine's table of reads and actions, and following its reads live | `find` |

`dispatch` is the one hidden command: it is the dispatch flow's own script steps, run inside a run and never by
hand. `find` still finds it, with that reason.

### Search and the nearest answer

`search.rank(asked, items)` is the one matcher, in face-neutral `sfactory/search.py`; `find` uses it, and so does
`nearest`. Each item (`search.Item`) has a name, a path, its own sentence, and the words of its options, fields and answer keys (`more`). Words are compared lower
case, each in its one form by the Snowball English stemmer's steps for plurals, `-ed` and `-ing` (steps 1a, 1b, 1c
and 5, in `search.words`; no list of words or pairs). When an ending goes is the word's own to say, by its regions and
short syllables, never by a length. So `run's`, `runs` and `run` are one word, and so are `crashes` and `crash`, and
`failed`, `failing` and `fail`. `note` never meets `not`, nor `one` `on`. `failure` stays its own word: it is a
derivation, which the stemmer's steps 2 to 4 would take and these leave.

The rarest asked word orders. A word weighs more the fewer items have it (its idf, `log(items / items that have
it)`; only the order of the weights is used), so `a` and `of`, which nearly every item has, weigh almost nothing.
Two items are compared word by word, heaviest first: whether each has the heaviest asked word, then the next. Words
that weigh the same are one step, and an item counts how many of them it has. So an item with a rarer word always
ranks above one with only lighter words, however many of them.

No one word decides what shows. A word rare in the table is not always the one a question is about: `do` is in 2
entries and `stop` in 8, `did` in 5 and `fail` in 16, `today` in 1. An item is cut only when another beats it on every
asked word. That one has each word this one has, in a place as strong (the name or path, then its own sentence, then
its options), and also a word this one lacks that is rarer than this one's rarest. So many lighter words never cut a
rarer one (`cost of a run` keeps `costs`: the flow reads lack `cost`). A rare word no other word goes with never cuts
the others (`how do I stop a run` keeps `flow-stop`: `support` has `do`, but not `stop` or `run`). An item whose
words another has, as strongly and with a rarer one, is cut (`outputs of a step` answers `kept` and `run` only).
Ties are ordered by:

1. more words in the name or path;
2. then more words in its own sentence;
3. then the items' own order.

All of these are derived from the words and the items themselves. There is no stop-word list, no count and no weight
to tune.

**The search of the table is a read of the table.** The routes read (`/`, `api.describe`) gains the option `words`:
with it, the read answers the entries the words find, best first, as `found` (each entry's kind and
name, in rank order, its full row still under `reads`, `actions` or `streams`), and the words no entry has as
`missing`. The engine answers it with `search.searched`, which is `search.rank` over `search.entries` of the
table's own answer, so `GET /api/v1/?words=time+lost`, the Desk (which shows any read of the table) and the CLI search
the table by one code, and no face has a search of its own (CLAUDE.md rule 12, engineering rules §3). `factory find`
adds only what the CLI alone declares: it ranks the topics and `cli.COMMANDS` with the same `rank`, prints them as
"Topics and commands", then the read's `found` as "The engine's reads and actions", in the read's order.

This was checked against the installed build's real table (`factory engine get /`, 109 entries); the tests assert
that each named entry is among the hits, never its place, because the table grows:

- "cost" puts the `costs` read first.
- "time lost" puts the `ruler` read first.
- "a run's output file" returns the `run` and `kept` reads and nothing else.
- "log" returns the `deploy` read ("an engine deploy: its log …").
- "schedules" returns `pause`, `resume`, `engine` and `projects`.
- "task list" returns the `backlog` read.
- "cost of a run" has the `costs` read, and `factory find` the `cost` command; "why did a run fail" has the `run`
  read; "outputs of a step" has `kept`; "usage time" has `costs`; "crashes" finds nothing, and says no entry has it.
- "where is the addendum for this kind of project" has `practices`: the seven lighter words never cut `addendum`.
- "how do I stop a run" has `flow-stop`, "how do i see what a step cost" and "what did the agent spend on each step of
  the flow" have `costs`, "why did a run fail" and "show me the runs that failed today" have `causes`: a rare word the
  question is not about (`do`, `did`, `today`) never cuts the entries with the words it is about.

The `costs` read's and the `cost` command's sentences say "what agent usage cost" beside "agent spend": true of both
(they count the usage records' price), and the plain words a person asks with.

`spelled(word, names)` is the factory's one "a name spelled like this one" matcher: every name that ties for the best
`difflib.SequenceMatcher` ratio with the word, when that ratio reaches `SPELLED_LIKE`. How many show is the names' own
to say: there is no count. Whether a name is spelled like a word at all is a judgment on the measure, not something
the names or any state hold, so no derivation answers it: measured on the real names, with no floor `xyz` answers
`inbox` and `quarterly` answers `verify`. `SPELLED_LIKE` is therefore difflib's own documented "close" (0.6, the
cutoff `get_close_matches` documents), cited and declared once, in `cliparse`. `reports/layout.py`'s "did you mean" over
state and stage names calls `spelled` in place of its own `get_close_matches(…, n=1, cutoff=0.6)`, so the factory has
one such matcher and that value once.

`nearest(word, items)`: when a name `spelled` returns is the word itself as `search.words` compares words (`runs`
names the `runs` read), those items and no more. Otherwise two kinds of item, each once:

- what `rank([word], items, deep=False)` finds: the word in the name, path or own sentence, never in options;
- then the items whose name `spelled` returns (so `log`, spelled like `backlog`, never hides the `deploy` read).

The parser's items are a subcommand's siblings, each with its help, plus what `nearby` adds. The engine CLI adds its
host commands and every entry of the table, so `factory engine log` reaches the `deploy` read. `factory task list`
reaches `factory task board` (help: "the backlog: board, list or plan"). At the top level, `cli.main` passes the
topics and every command, so `factory run` answers `factory runs` (the topic). The search line after them carries
every word of the command line (`factory find engine log`).

### The pointer every session loads

What a session of any project surely sees from the factory plugin is its skill listing. Claude Code puts every
model-invocable skill's description in it, and this session's own listing shows the factory's skills and leaves out
the three that set `disable-model-invocation`. The plugin ships no other text that loads by itself: no CLAUDE.md, no
output style. A SessionStart hook that always printed the pointer would break CLAUDE.md rule 5 (silent when healthy).

So the pointer is the description of a new skill, `factory:find`. Seeing the listing means seeing the pointer, with
no need to invoke the skill. The listing holds it only while the listing fits. skillcheck SC019 holds every
model-invocable description to 8000 characters, and CI runs `skillcheck . --strict`, so nothing is dropped without
failing. Today the repository root uses 7954 characters. The pointer's description is 215. Trimming the method clause
from `efficiency` (440 to 304) and `upgrade` (423 to 322) brings the root to 7932, and the plugin alone from 7174 to
7152.

Solo's `CLAUDE.md` carries the same pointer in its own words, because the ask names both places: the plugin reaches
every session of every project, and CLAUDE.md is the text a session in this repository loads whole, not a budgeted
listing. It points at the CLI and restates none of it, and the "Adding" sentence on how an agent learns the API points
at it instead of naming entry points of its own. `tests/test_clihelp.py` checks that the pointer is among the skills a
session of a fixture project loads (the project's own, plus the plugin `agentclients` passes with `--plugin-dir`),
and that the command it names exists. `tests/repo/test_pointer.py` checks the same of CLAUDE.md's line.

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Where the commands are declared | One tuple `COMMANDS` of `clihelp.Command` in `cli.py`; the dispatch is a lookup in it | The declaration and the dispatch become one thing, so no command can exist without its help. A separate registry module would be a second place beside the dispatch. |
| Where the topics live | `sfactory/topics.py`, imported by `engine/api.py` | The engine already imports sfactory, and the plugin cannot import the engine (Temporal, pydantic). This way the topic list has one owner that both the CLI and the table can read. |
| CLI-only areas | Two new topics, `checks` and `docs`. `checks` holds the engine's `rules`, `practices` and `lenses` reads and the `practice-set` action; only `docs` is named in `NO_ENTRY_YET` of `engine/tests/test_every_entry.py`, with its reason | Ten commands (rules, practices, lenses, skillcheck, spec, os, doc, page, report, look) have no engine topic. Putting them under unrelated topics would hide them. A topic with no entry of the table is a face gap (rules, practices, reviewers and documents are what rule 12 says every face shows), so the test keeps task 926's rule that every topic holds an entry and names `docs` in a closed list that may only shrink; the read that empties it is an Open Question. The API document lists every topic and says of `docs` that it has no entry yet, rather than hiding it. |
| Where search runs | The `/` read's `words` option (`search.searched`, in face-neutral `sfactory/search.py`, which the engine calls), which `find` asks; `find` ranks only the CLI's own topics and commands itself | A search of the table on the CLI side alone would be a capability only one face has (rule 12). |
| Subcommands in `find` | `find` searches topics, top-level commands and the engine's entries, not each command's subcommands | A subcommand is one `--help` away from the command `find` returns. A wrong subcommand already answers with its nearest siblings. Making every one of twenty parsers buildable without running its command is a wider refactor that no stated case needs (Open Questions). |
| The nearest hook | `Parser._check_value`, with the sibling helps read from the subparsers action's `_choices_actions` | argparse has no public hook for a choice that does not exist, and Python 3.14's `suggest_on_error` still prints the usage, names only one spelling match and never matches by meaning. The factory runs one Python version (`.python-version`), and `tests/test_clihelp.py` holds the answer, so a change in argparse fails a test. |
| Level 3 of a command | Its own parser's help, then `Example:` from the table, added by `cli.main` | The options stay with their one owner, the parser. The example is the table's single fact per command. |
| Level 3 of a read or action | `factory engine get PATH --help` / `do NAME --help` render `apidoc.entry` | One renderer for the document, the help and nothing else. PATH may be the read's own pattern (`/runs/{id}`, as level 2 lists it) or a path with its values. |
| How `get`/`do` take `--help` | `add_help=False` and their own `-h/--help` flag, with `set_defaults(usage=…format_help)` | argparse's own help action fires before the path is read, so it could never answer for one entry. |
| The pointer | A model-invocable skill `factory:find` in the plugin, plus one line in Solo's CLAUDE.md | See "The pointer every session loads" above. |
| Host commands of `factory engine` | `HOST_COMMANDS: dict[str, Host]` with sentence and options; `_options` and `usage()` read it | Their options used to be written twice (in `_options` and in the docstring). Now they are written once. |

## Code Examples

```python
# plugins/factory/sfactory/topics.py
"""The areas of the system, declared once: every read, action and stream of the engine's table (engine/api.py) and
every command of the CLI (cli.COMMANDS) names one. `factory` alone lists them, `factory <id>` shows one, and the API
answers one at `GET /api/v1/?topic=<id>`.

A topic's id may be a command's name only when that command does nothing alone (it needs a subcommand): the word
given alone is the topic (`factory engine`), and with anything after it the command (`factory engine --help`)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Topic:
    """An area of the system: `factory <id>` lists its commands and the engine's reads and actions in it."""

    id: str
    says: str


# each sentence says the area in general words: what is in it is each entry's and each command's `topic`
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
CHECKS = Topic("checks", "the rules the work is held to, the reviewers that judge it and the checks that hold them")
DOCS = Topic("docs", "documents and pages: the factory's own, and those a step writes for a person")
TABLE = Topic("api", "finding your way: the CLI's commands and the engine's table of reads and actions, and following "
                     "its reads live")

# The topics in the order every face lists them.
TOPICS: dict[str, Topic] = {t.id: t for t in (ENGINE, FLEET, PROJECTS, FLOWS, RUNS, DECISIONS, TASKS, CI, PRODUCTION,
                                              MEASURES, SUPPORT, CHECKS, DOCS, TABLE)}
```

```python
# plugins/factory/sfactory/cliparse.py
"""The one parser of every `factory` command, and how asked words are matched to what exists: a command that does
not exist answers with the nearest that do and the search line, never the whole usage. clihelp.py draws the help and
the search from the same items.

    Parser                                  argparse's, answering a subcommand that is not there `unknown`'s way
    Item                                    a topic, command, read, action or stream, as help and search show it
    rank(asked, items) -> (best, missing)   the items with the most of the asked words, best first
    spelled(word, names) -> [str]           the names spelled most like the word (the factory's one such matcher)
    nearest(word, items) -> [Item]          spelled like the word, then having it
    unknown(prog, word, items) -> str       the answer to a command line that names nothing
    rows(items, labelled) -> [str]          one line an item, the commands lined up
"""

from __future__ import annotations

import argparse
import difflib
import math
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

EXIT_USAGE = 2  # argparse's exit status for a command line it refuses: a command that is not there exits the same
# How alike (difflib.SequenceMatcher's ratio) a name must be to a word to be "spelled like" it. No state or fact holds
# that judgment and the names cannot derive it (with no floor `xyz` answers `inbox`), so it is the measure's own
# documented "close": the cutoff difflib.get_close_matches documents. Declared once: reports/layout.py reads it via spelled.
SPELLED_LIKE = 0.6


@dataclass(frozen=True)
class Item:
    """Something a person can run or read, as help and search show it."""

    kind: str  # "topic", "command", "read", "action" or "stream"
    name: str
    says: str  # its own sentence
    command: str  # the command line that runs or shows it
    topic: str  # its topic's id (topics.TOPICS); "" for a subcommand, whose parser knows none
    more: str = ""  # the words of its options, fields and answer: searched, and weighed below its own


def words(text: str) -> list[str]:
    """The words of a text as search compares them, in order: lower case, a possessive or plural `s` dropped, so
    `run's`, `runs` and `run` are one word (a word ending in `ss` keeps it)."""
    out = []
    for token in re.findall(r"[a-z0-9]+(?:'[a-z]+)?", text.lower()):
        word = token.split("'")[0]
        out.append(word[:-1] if len(word) > 1 and word.endswith("s") and not word.endswith("ss") else word)
    return out


def rank(asked: Iterable[str], items: Sequence[Item]) -> tuple[list[Item], list[str]]:
    """(the items that have the most of the asked words, best first; the asked words no item has). Best first: more of
    the words in its name or command, then in its own sentence, then the rarer words, each weighing
    log(items / items that have it), so a word nearly every item has (`a`, `the`) counts for almost nothing; a tie
    keeps the items' own order. How many show is the words' to say: every item with the most of them."""
    wanted = list(dict.fromkeys(w for text in asked for w in words(text)))
    texts = [(set(words(f"{i.name} {i.command}")), set(words(i.says)),
              set(words(f"{i.name} {i.command} {i.says} {i.more}"))) for i in items]
    have = {w: sum(w in every for _, _, every in texts) for w in wanted}
    there = [w for w in wanted if have[w]]
    weight = {w: math.log(len(items) / have[w]) for w in there}
    scored = []
    for n, (item, (named, own, every)) in enumerate(zip(items, texts)):
        matched = [w for w in there if w in every]
        if matched:
            key = (len(matched), sum(w in named for w in matched), sum(w in own for w in matched),
                   sum(weight[w] for w in matched), -n)
            scored.append((key, item))
    best = max((key[0] for key, _ in scored), default=0)
    ranked = sorted((s for s in scored if s[0][0] == best), key=lambda s: s[0], reverse=True)
    return [item for _, item in ranked], [w for w in wanted if not have[w]]


def spelled(word: str, names: Iterable[str]) -> list[str]:
    """The names spelled most like a word that names nothing: every one that ties for the best SequenceMatcher ratio
    with it, in their own order, when that ratio reaches SPELLED_LIKE. How many show is the names' to say: no count."""
    scored = [(difflib.SequenceMatcher(None, word, name).ratio(), name) for name in dict.fromkeys(names)]
    best = max((ratio for ratio, _ in scored), default=0.0)
    return [name for ratio, name in scored if best >= SPELLED_LIKE and ratio == best]


def nearest(word: str, items: Sequence[Item]) -> list[Item]:
    """The items nearest a word that names nothing: those whose name is spelled like it (`spelled`), then those that
    have it (`rank`), each once."""
    close = spelled(word, (i.name for i in items))
    by_spelling = [i for name in close for i in items if i.name == name]
    return list(dict.fromkeys([*by_spelling, *rank([word], items)[0]]))


def rows(items: Sequence[Item], labelled: bool = False) -> list[str]:
    """One line an item: the command that runs it, then (labelled: its kind and topic, then) its sentence; the
    commands lined up by the longest among them."""
    width = max((len(i.command) for i in items), default=0)
    return [f"  {i.command:<{width}}  " + (f"{i.kind} · {i.topic} · " if labelled else "") + i.says for i in items]


def unknown(prog: str, word: str, items: Sequence[Item]) -> str:
    """What a command line that names nothing answers (on stderr, exit EXIT_USAGE): the nearest that exist, each with
    the command that runs it, and the search over everything with every word of the line; never the whole usage."""
    near = nearest(word, items)
    lines = [f"{prog}: no command `{word}`." + (" The nearest:" if near else f" Its commands: {prog} --help")]
    lines += rows(near)
    lines.append("Search everything: factory find " + " ".join([*prog.split()[1:], word]))
    return "\n".join(lines) + "\n"


class Parser(argparse.ArgumentParser):
    """argparse's parser with one difference: a subcommand that does not exist is answered `unknown`'s way, from its
    siblings (each with its help) and the items `nearby` adds (the engine's CLI adds its host commands and its table).
    A subparser is made of its parent's class (argparse's `parser_class` default), so the answer holds at every depth."""

    def __init__(self, *args: object, nearby: Callable[[], list[Item]] | None = None, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self.nearby = nearby

    def _check_value(self, action: argparse.Action, value: object) -> None:
        # argparse names no public hook for a choice that is not there: this is the one method that checks it, on the
        # one Python the factory runs (.python-version); tests/test_clihelp.py holds the answer to it
        if action.nargs == argparse.PARSER and isinstance(value, str) and value not in (action.choices or {}):
            said = {a.dest: a.help or "" for a in getattr(action, "_choices_actions", ())}
            siblings = [Item("command", name, said.get(name, ""), f"{self.prog} {name}", "")
                        for name in action.choices or {}]
            self.exit(EXIT_USAGE, unknown(self.prog, value, [*siblings, *(self.nearby() if self.nearby else [])]))
        super()._check_value(action, value)
```

```python
# plugins/factory/sfactory/clihelp.py
"""The CLI's help in three levels, and its search, drawn from what is declared: the topics (topics.py), the commands
(cli.COMMANDS, each a `Command`) and the engine's table (its `/` read, engine/api.py). No line here is written for one
command, read or topic.

    overview(commands) -> str                          `factory`: the topics, one line each, and how to search
    topic_page(topic, commands, table, why) -> str     `factory TOPIC`: its commands, and the engine's entries in it
    entries(table) -> [Item]                           the table's reads, actions and streams as search finds them
    searched(table, asked) -> dict                     the `/` read's `words` answer: found (best first), missing
    found(asked, commands, answer, why) -> (str, int)  `factory find WORDS`: what has the words, best first
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import topics
from .cliparse import Item, rank, rows

FIND = "factory find WORDS"
HEADS = (("read", "Reads (`factory engine get PATH --help`: its options, answer and one example):"),
         ("action", "Actions (`factory engine do NAME --help`: its fields and one example):"),
         ("stream", "Streams (the API's, followed live):"))


@dataclass(frozen=True)
class Command:
    """One top-level command of the CLI, declared once (cli.COMMANDS): the dispatch, the help and the search read it."""

    name: str
    topic: str  # its topic's id (topics.TOPICS)
    says: str  # what it does, in one line
    example: str  # one command line that runs it: `factory NAME --help` ends with it
    run: Callable[[list[str], Path | None], int]  # its arguments after the name, and the --repo given before it
    hidden: str = ""  # why `factory TOPIC` leaves it out (search still finds it, with this reason); empty: listed


def command_item(c: Command) -> Item:
    return Item("command", c.name, c.says + (f" (not listed: {c.hidden})" if c.hidden else ""), f"factory {c.name}",
                c.topic)


def topic_items() -> list[Item]:
    return [Item("topic", t.id, t.says, f"factory {t.id}", t.id) for t in topics.TOPICS.values()]


def entries(table: Mapping[str, Any]) -> list[Item]:
    """The table's reads, actions and streams as help lists them and search finds them: a read by the command that
    gets it (its path as the table declares it, below `/api/v<version>`), an action by the command that does it, a
    stream by the API's path; each with the words of its options, fields and answer."""
    root = f"/api/v{table['api']}"

    def said(fields: Sequence[Mapping[str, Any]]) -> str:
        return " ".join(f"{f['name']} {f['says']}" for f in fields)

    out = [Item("read", r["name"], r["says"], f"factory engine get {r['path'].removeprefix(root) or '/'}", r["topic"],
                said([*r["options"], *r["answer"]["keys"]])) for r in table["reads"]]
    out += [Item("action", a["name"], a["says"], f"factory engine do {a['name']}", a["topic"], said(a["fields"]))
            for a in table["actions"]]
    out += [Item("stream", x["name"], x["says"], f"GET {x['path']}", x["topic"]) for x in table["streams"]]
    return out


def searched(table: Mapping[str, Any], asked: Sequence[str]) -> dict[str, list[Any]]:
    """The `/` read's answer to `words` (engine/api.py `describe` calls it on its own table's answer, so every face
    searches the table by this code): the entries with the most of the words, best first, as `found` (each one's kind
    and name), and the words no entry has as `missing`."""
    hits, missing = rank(asked, entries(table))
    return {"found": [{"kind": i.kind, "name": i.name} for i in hits], "missing": missing}


def overview(commands: Sequence[Command]) -> str:
    """Level 1, `factory` alone: how to search, then every topic in one line with the commands listed in it."""
    width = max(len(t) for t in topics.TOPICS)
    lines = ["usage: factory TOPIC | factory COMMAND [--help] | factory find WORDS", "",
             f"Solo's command line. To find anything (a command, a read, an action), start at `{FIND}`: each match "
             "prints with the command that runs it (e.g. `factory find time lost`).", "",
             "Topics: `factory TOPIC` lists its commands and the engine's reads and actions in it."]
    for t in topics.TOPICS.values():
        names = [c.name for c in commands if c.topic == t.id and not c.hidden]
        lines.append(f"  {t.id:<{width}}  {t.says}" + (f"; commands: {', '.join(names)}" if names else ""))
    lines += ["", "Every command takes --repo PATH first (default: the git root of the current directory)."]
    return "\n".join(lines) + "\n"


def topic_page(topic: topics.Topic, commands: Sequence[Command], table: Mapping[str, Any] | None, why: str) -> str:
    """Level 2, `factory TOPIC`: its commands, then the engine's reads, actions and streams in it, one line each.
    Without the table (`why`: no build installed, or its refusal) the commands alone, and why the rest is missing."""
    lines = [f"{topic.id}: {topic.says}", ""]
    mine = [command_item(c) for c in commands if c.topic == topic.id and not c.hidden]
    if mine:
        lines += ["Commands (`factory COMMAND --help`: its options and one example):", *rows(mine), ""]
    if table is None:
        lines += [f"The engine's reads and actions are not shown: {why}.", ""]
    else:
        own = [i for i in entries(table) if i.topic == topic.id]
        for kind, head in HEADS:
            part = [i for i in own if i.kind == kind]
            if part:
                lines += [head, *rows(part), ""]
        if not own:
            lines += ["The engine has no read or action in this topic.", ""]
    lines.append(f"Search everything: {FIND}")
    return "\n".join(lines) + "\n"


def found(asked: Sequence[str], commands: Sequence[Command], answer: Mapping[str, Any] | None,
          why: str) -> tuple[str, int]:
    """`factory find WORDS`: the topics and commands with the most of the words (ranked here, search.rank: they are
    the CLI's own), then the reads, actions and streams the `/` read found for them (`answer`: its `words` answer,
    in its order; None: `why` it is not there), each with the command that runs it; exit 1 when nothing has any."""
    mine, missing = rank(asked, [*topic_items(), *(command_item(c) for c in commands)])
    theirs: list[Item] = []
    if answer is not None:
        row = {(i.kind, i.name): i for i in entries(answer)}
        theirs = [row[(f["kind"], f["name"])] for f in answer["found"]]
        missing = [w for w in missing if w in answer["missing"]]
    asked_line = " ".join(asked)
    lines = [f"factory find {asked_line}: {len(mine) + len(theirs)} found"] if mine or theirs else \
        [f"Nothing has the words `{asked_line}`. The topics: factory"]
    if mine:
        lines += ["Topics and commands:", *rows(mine, labelled=True)]
    if theirs:
        lines += ["The engine's reads and actions:", *rows(theirs, labelled=True)]
    if (mine or theirs) and missing:
        lines.append("Nothing has: " + ", ".join(missing))
    lines.append(f"The engine's reads and actions were not searched: {why}." if answer is None else
                 "One read's options, answer and example: factory engine get PATH --help; one action's: "
                 "factory engine do NAME --help")
    return "\n".join(lines) + "\n", 0 if mine or theirs else 1
```

The new head of `plugins/factory/sfactory/cli.py` replaces the module docstring and the imports. The functions
`_root`, `show_rules`, `show_brief`, `show_inbox`, `step`, `_gate_reports`, `review_bar`, `settings_change`,
`config_change`, `doc_show` and `doc_check` stay as they are. `task` changes only its first three lines, shown below.
`main` is replaced. Everything from its `ap = argparse.ArgumentParser(prog="factory", …)` line to its final
`return 2` moves into `local`.

```python
# plugins/factory/sfactory/cli.py (the docstring and imports, replacing today's)
"""factory — Solo's command line. Its commands are declared once, in COMMANDS: `factory` alone lists the topics,
`factory TOPIC` a topic's commands and the engine's reads and actions in it, `factory COMMAND --help` one command, and
`factory find WORDS` searches them all (clihelp.py draws each from what is declared, never from text kept here)."""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Any

from . import config as config_mod
from . import clihelp, cliparse, deprecations, efficiency, engine, sdlc, specs, taskfiles, topics, upgrade
from .clihelp import Command
```

```python
# plugins/factory/sfactory/cli.py (after `_root`)
def _repo_after(argv: list[str], repo: Path | None) -> tuple[list[str], Path | None]:
    """`--repo PATH` given after the command's name, for the commands that take it there too."""
    if "--repo" in argv and argv.index("--repo") + 1 < len(argv):
        i = argv.index("--repo")
        return argv[:i] + argv[i + 2:], Path(argv[i + 1])
    return argv, repo


def task(argv: list[str], repo: Path | None) -> int:
    """`factory task …`: the factory's task system, or the repo's own commands when [tasks] system = "commands"."""
    argv, repo = _repo_after(argv, repo)  # also accepted after the subcommand
    # in a flow step, the run's own settings (a step's command names any of these, as the look names design-path);
    # `check` judges the files as they are
    cfg = (config_mod.load if argv[:1] == ["check"] else config_mod.governing)(_root(repo))
    from .tasks import cli as tasks_cli

    if argv[:1] == ["step"] or tasks_cli.uses_tracker(cfg):  # the tracker (docs/designs/backlog.md)
        return tasks_cli.main(argv, cfg)
    if cfg.tasks_system == "factory":  # the task files, until the project moves to a tracker (F-77)
        return taskfiles.main(argv, cfg.root)
    ap = cliparse.Parser(prog="factory task", description="file or find a task with the repo's [tasks] commands")
    sub = ap.add_subparsers(dest="action", required=True)
    tn = sub.add_parser("new", help="file a task: the repo's [tasks] new command")
    tn.add_argument("--title", required=True)
    tn.add_argument("--body-file", required=True, type=Path)
    tn.add_argument("--priority", default="2")
    sub.add_parser("exists", help="whether a task matches: the repo's [tasks] exists command").add_argument("query")
    args = ap.parse_args(argv)
    if args.action == "new":
        values = {"title": args.title, "body_file": str(args.body_file.resolve()), "priority": args.priority}
        template = cfg.new_task
    else:
        values = {"query": args.query}
        template = cfg.task_exists
    cmd = template
    for k, v in values.items():
        cmd = cmd.replace("{" + k + "}", shlex.quote(v))
    return subprocess.run(cmd, shell=True, cwd=cfg.root).returncode
```

```python
# plugins/factory/sfactory/cli.py (the runners and the table, after `doc_check`, replacing `main`)
def run_gh(argv: list[str], repo: Path | None) -> int:  # its own arguments: they are gh's
    from .tasks import gh as tasks_gh

    return tasks_gh.main(argv, config_mod.load(_root(repo)))


def run_dispatch(argv: list[str], repo: Path | None) -> int:
    from . import dispatch_steps

    return dispatch_steps.main(argv)


def run_flows(argv: list[str], repo: Path | None) -> int:
    import os

    from . import causes, configbranch, flow, flowsteps

    ap = cliparse.Parser(prog="factory flows", description=BY_NAME["flows"].says)
    ap.add_subparsers(dest="action", required=True).add_parser(
        "step", help="a run's flow edit (change, add, attach, detach, a setting a flow needs) as one commit on "
                     "factory/config once the project has moved, else as one PR")
    ap.parse_args(argv)
    try:
        print(flowsteps.apply_step(os.environ, Path.cwd()))
    except configbranch.Transient as e:  # the remote could not be asked: the step's one rerun is safe
        if result := os.environ.get("FACTORY_RESULT"):
            Path(result).write_text(json.dumps({"summary": f"Not done: {e}"}))
        print(f"factory flows step: {e}", file=sys.stderr)
        return causes.TEMPFAIL
    except (flow.FlowError, sdlc.SdlcError, config_mod.ConfigError, LookupError, ValueError) as e:
        if result := os.environ.get("FACTORY_RESULT"):
            Path(result).write_text(json.dumps({"summary": f"Not done: {e}"}))
        print(f"factory flows step: {e}", file=sys.stderr)
        return 1
    return 0


def run_report(argv: list[str], repo: Path | None) -> int:
    from .reports import cli as report_cli

    argv, repo = _repo_after(argv, repo)
    return report_cli.main(argv, config_mod.load(_root(repo)))


def run_sdlc(argv: list[str], repo: Path | None) -> int:
    argv, repo = _repo_after(argv, repo)
    try:
        return sdlc.main(argv, config_mod.load(_root(repo)))
    except sdlc.SdlcError as e:  # a factory file is broken: say which, never a traceback
        print(f"factory sdlc: {e}", file=sys.stderr)
        return 1


def run_ci(argv: list[str], repo: Path | None) -> int:
    from .ci import cli as ci_cli

    return ci_cli.main(argv, repo)


def run_skillcheck(argv: list[str], repo: Path | None) -> int:  # the one lint, through the command every flow has
    from skillcheck import cli as skillcheck_cli

    return skillcheck_cli.main(argv)


def run_verify(argv: list[str], repo: Path | None) -> int:  # the project's own gate: what the verify step runs
    from . import gate

    return gate.main(argv, config_mod.trusted(_root(repo)))


def run_evals(argv: list[str], repo: Path | None) -> int:  # which eval cases a change runs
    from . import evalselect

    return evalselect.main(argv, config_mod.trusted(_root(repo)))


def run_look(argv: list[str], repo: Path | None) -> int:  # the pages a design declares: what the look step runs
    from .look import cli as look_cli

    return look_cli.main(argv, config_mod.trusted(_root(repo)))


def run_page(argv: list[str], repo: Path | None) -> int:  # a page a step made for a person
    from . import keptpage

    return keptpage.main(argv)


def run_practices(argv: list[str], repo: Path | None) -> int:
    from . import practices

    return practices.main(argv, config_mod.trusted(_root(repo)))


def run_lenses(argv: list[str], repo: Path | None) -> int:
    from . import lenses

    return lenses.main(argv, config_mod.trusted(_root(repo)))


def run_pr(argv: list[str], repo: Path | None) -> int:  # the merge gate
    from .merge import cli as merge_cli

    return merge_cli.main(argv, repo)


def run_rules(argv: list[str], repo: Path | None) -> int:  # the factory's own files: no repo needed
    ap = cliparse.Parser(prog="factory rules", description=BY_NAME["rules"].says)
    ap.add_argument("name", nargs="?", default="", help="one rules file, e.g. engineering; none: every one")
    return show_rules(ap.parse_args(argv).name)


def run_engine(argv: list[str], repo: Path | None) -> int:  # machine-wide: it takes its own --repo options
    return engine.main(argv)


def run_fleet(argv: list[str], repo: Path | None) -> int:
    from . import agent

    return agent.main(argv)


def run_machine(argv: list[str], repo: Path | None) -> int:
    from .machine import cli as machine_cli

    return machine_cli.main(argv)


def run_notify(argv: list[str], repo: Path | None) -> int:
    from . import hostos

    ap = cliparse.Parser(prog="factory notify", description=BY_NAME["notify"].says)
    ap.add_argument("title")
    ap.add_argument("message")
    a = ap.parse_args(argv)
    hostos.notify(a.title, a.message)
    return 0


def run_branches(argv: list[str], repo: Path | None) -> int:
    from .branches import tidy as branches_tidy

    return branches_tidy.main(argv)


def run_cost(argv: list[str], repo: Path | None) -> int:  # machine-wide too: every repo's spend
    from . import cost

    return cost.main(argv)


def run_find(argv: list[str], repo: Path | None) -> int:
    ap = cliparse.Parser(prog="factory find", description=BY_NAME["find"].says)
    ap.add_argument("words", nargs="+", help="what you look for, in your own words: e.g. time lost")
    a = ap.parse_args(argv)
    answer, why = engine.table_of("words=" + " ".join(a.words))  # the table is searched by its own read
    text, code = clihelp.found(a.words, COMMANDS, answer, why)
    print(text, end="")
    return code
```

The table follows the runners, and `main` and `local` follow it:

```python
# plugins/factory/sfactory/cli.py (the table, after the runners)
def _here(name: str) -> Callable[[list[str], Path | None], int]:
    """The runner of a command this module parses itself (`local`, defined below: looked up when the command runs)."""
    return lambda argv, repo: local(name, argv, repo)


COMMANDS: tuple[Command, ...] = (
    Command("engine", topics.ENGINE.id, "the factory engine on this machine: setting it up and running it, and its "
            "own commands", "factory engine status", run_engine),
    Command("doctor", topics.ENGINE.id, "does a run work here? prepare a scratch worktree like a run and check it",
            "factory doctor --no-agent", _here("doctor")),
    Command("agent", topics.ENGINE.id, "the agent's isolation: probe a real run's sandbox, or check what the settings "
            "make of it", "factory agent check", _here("agent")),
    Command("fleet", topics.FLEET.id, "this machine in the factory's fleet, and the control plane's reads and "
            "actions", "factory fleet get /", run_fleet),
    Command("machine", topics.FLEET.id, "the parts this machine hosts: setting each up and leaving it",
            "factory machine show", run_machine),
    Command("notify", topics.FLEET.id, "a desktop notification on this machine (printed where it can show none)",
            "factory notify 'Build done' 'run 12 passed'", run_notify),
    Command("config", topics.PROJECTS.id, "the repo's resolved settings, each with its home, and their history",
            "factory config history", _here("config")),
    Command("branches", topics.PROJECTS.id, "merged branches leave no trace: tidy this clone and its remote",
            "factory branches tidy --local", run_branches),
    Command("upgrade", topics.PROJECTS.id, "what the repo's dependencies can move to, and what our own code uses "
            "that is going away", "factory upgrade scan", _here("upgrade")),
    Command("sdlc", topics.FLOWS.id, "the repo's SDLC: what its flows are made of, shown and checked",
            "factory sdlc check", run_sdlc),
    Command("flows", topics.FLOWS.id, "the factory:flow-apply block's step: a run's flow edit as one commit or one PR",
            "factory flows step", run_flows),
    Command("step", topics.FLOWS.id, "the delivery scripts a flow's steps run", "factory step changed",
            _here("step")),
    Command("dispatch", topics.FLOWS.id, "the dispatch blocks' steps", "factory dispatch look",
            run_dispatch, hidden="only the dispatch flow's own script steps run it, inside a run"),
    Command("inbox", topics.DECISIONS.id, "every decision that waits, from sessions and the engine, with its answer",
            "factory inbox", _here("inbox")),
    Command("brief", topics.DECISIONS.id, "what a waiting decision shows: its views, kept files and form",
            "factory brief RUN --facts-only", _here("brief")),
    Command("task", topics.TASKS.id, "the project's tasks and what is done to them",
            "factory task board --view list", task),
    Command("gh", topics.TASKS.id, "a gh write to the project's GitHub tracker, as a recorded flow run",
            "factory gh issue comment 12 --body 'seen'", run_gh),
    Command("ci", topics.CI.id, "the repo's CI and where it runs", "factory ci status", run_ci),
    Command("verify", topics.CI.id, "run the project's tests for this branch's change: the gate and the tiers",
            "factory verify --list", run_verify),
    Command("evals", topics.CI.id, "run the evals tier's command over the eval cases the change reads",
            "factory evals run -- CMD", run_evals),
    Command("pr", topics.CI.id, "the merge gate and the lane: may a pull request land, and landing it",
            "factory pr lane", run_pr),
    Command("cost", topics.MEASURES.id, "agent spend, by who spent it, on what and when, and the budgets that hold it",
            "factory cost --by model --since 7d", run_cost),
    Command("efficiency", topics.MEASURES.id, "wasted tokens and repeated work in agent sessions, runs and the app's own "
            "model calls", "factory efficiency scan --since 7d", _here("efficiency")),
    Command("rules", topics.CHECKS.id, "the engineering rules every system the factory builds follows",
            "factory rules engineering", run_rules),
    Command("practices", topics.CHECKS.id, "best practice per technology, read by builders and reviewers, and which "
            "apply here", "factory practices --applicable --digest", run_practices),
    Command("lenses", topics.CHECKS.id, "which of the project's reviewers a change or a design calls for",
            "factory lenses --design DESIGN", run_lenses),
    Command("skillcheck", topics.CHECKS.id, "lint the repo's skills, commands, subagents and CLAUDE.md files",
            "factory skillcheck . --strict", run_skillcheck),
    Command("spec", topics.CHECKS.id, "every capability spec is well formed and each cited test exists",
            "factory spec check", _here("spec")),
    Command("os", topics.CHECKS.id, "OS-specific code only in the repo's owners of it", "factory os check", _here("os")),
    Command("doc", topics.DOCS.id, "the factory's own documents (`api`: the engine's table), and a document checked "
            "against its template", "factory doc show api", _here("doc")),
    Command("page", topics.DOCS.id, "a page made for a person draws as written where it is shown; the Desk's look as "
            "CSS", "factory page style", run_page),
    Command("report", topics.DOCS.id, "the report page for a piece of work", "factory report template list",
            run_report),
    Command("look", topics.DOCS.id, "look at the pages a design declares, at its widths and colour schemes",
            "factory look DESIGN --plan", run_look),
    Command("find", topics.TABLE.id, "search every topic, command, read and action by words; each match with the "
            "command that runs it", "factory find time lost", run_find),
)
BY_NAME: dict[str, Command] = {c.name: c for c in COMMANDS}


def main(argv: list[str] | None = None) -> int:
    """The one dispatch: a topic alone is level 2, a command runs (with its example after its --help), anything else
    answers with the nearest (cliparse.unknown), never the whole usage; nothing alone is level 1."""
    argv = sys.argv[1:] if argv is None else argv
    repo, argv = (Path(argv[1]), argv[2:]) if argv[:1] == ["--repo"] and len(argv) > 1 else (None, argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(clihelp.overview(COMMANDS), end="")
        return 0
    name, rest = argv[0], argv[1:]
    if name in topics.TOPICS and not rest:
        table, why = engine.table_of()
        print(clihelp.topic_page(topics.TOPICS[name], COMMANDS, table, why), end="")
        return 0
    command = BY_NAME.get(name)
    if command is None:
        items = [*clihelp.topic_items(), *(clihelp.command_item(c) for c in COMMANDS)]
        print(cliparse.unknown("factory", name, items), end="", file=sys.stderr)
        return cliparse.EXIT_USAGE
    if rest[:1] not in (["-h"], ["--help"]):
        return command.run(rest, repo)
    try:
        code = command.run(rest, repo)
    except SystemExit as done:  # argparse's help ends by exiting 0: the example follows it
        if done.code not in (0, None):
            raise
        code = 0
    if code == 0:  # a runner that refused --help (returned non-zero) keeps its status, and no example follows
        print(f"\nExample: {command.example}")
    return code


def local(name: str, argv: list[str], repo: Path | None) -> int:
    """The commands this module parses itself (config, upgrade, spec, os, agent, doctor, doc, brief, inbox, step,
    efficiency), each under `factory NAME` with its own subcommands and options."""
    ap = cliparse.Parser(prog="factory")
    sub = ap.add_subparsers(dest="cmd", required=True)
    # today's main, from `cf = sub.add_parser("config")…` through the `eh.add_argument("--json", …)` of
    # `efficiency show`, moved here unchanged; today's placeholder lines for the commands other modules parse
    # (`sub.add_parser("skillcheck", …)`, "verify", "evals", "look", "practices", "lenses", "task", "report",
    # "sdlc", "fleet", "branches", "machine", "ci", "pr") are deleted, and so is `ap.add_argument("--repo", …)`
    for p in (sc, dp, spc, osc, es, eh, dc, so, sr, sa, bf, ib):
        p.add_argument("--repo", type=Path, default=argparse.SUPPRESS)
    args = ap.parse_args([name, *argv])
    cfg = (config_mod.governing if args.cmd == "step" else config_mod.load)(_root(getattr(args, "repo", None) or repo))
    # today's main, from `if args.cmd == "config" and args.action:` through its final `return 2`, moved here unchanged
```

In `local`, the two comments mark lines the build moves from today's `main` unchanged. Those lines are
`plugins/factory/sfactory/cli.py:637` to `:726` (the parser) and `:740` to `:830` (the branches).

```python
# plugins/factory/sfactory/apidoc.py
"""The engine's API as a document: rendered from the table's own answer (`GET /api/v1/`, engine/api.py), never
written by hand. `factory doc show api` prints it, and `factory engine get PATH --help` one entry of it."""

from __future__ import annotations

from typing import Any

KINDS = ("reads", "actions", "streams")  # the table's answer's lists, in the order the document says them


def _table(rows: list[dict[str, Any]], first: str, second: str) -> list[str]:
    """`second` heads the `required` column: for an option or a field the caller must send it, for an answer's key it
    is always there."""
    if not rows:
        return ["None.", ""]
    out = [f"| {first} | {second} | What it is |", "|---|---|---|"]
    out += [f"| `{r['name']}` | {'yes' if r['required'] else 'no'} | {r['says']} |" for r in rows]
    return out + [""]


def entry(item: dict[str, Any], kind: str) -> list[str]:
    """One read, action or stream of the table's answer (`kind`: one of KINDS) as the document says it: its sentence,
    its options or fields, its answer and one example."""
    if kind == "reads":
        answer = item["answer"]
        out = [f"### `{item['name']}`: GET {item['path']}", "", item["says"], "", "Options:", ""]
        out += _table(item["options"], "Option", "Required")
        out += ["Answer" + (", a list of items with these keys:" if answer["many"] else ":"), ""]
        out += _table(answer["keys"], "Key", "Always there")
        return out + ["Example:", "", f"    {item['example']['cli']}", ""]
    if kind == "actions":
        out = [f"### `{item['name']}`: POST {item['path']}", "",
               item["says"] + (" It previews first (POST …/preview)." if item["preview"] else ""), "", "Fields:", ""]
        out += _table(item["fields"], "Field", "Required")
        return out + ["Example:", "", f"    {item['example']['cli']}", ""]
    return [f"### stream `{item['name']}`: GET {item['path']}", "", item["says"], ""]


def render(table: dict[str, Any]) -> str:
    """The table as Markdown: every topic, then each topic's reads, actions and streams, in the table's order; a topic
    that holds no entry yet says so and where its commands are, never hidden."""
    out = ["# The engine's API", "",
           "Generated from the engine's one table (engine/api.py). `factory engine get / topic=<id>` or "
           "`entry=<name>` answers the same as data, and `words=<words>` searches it; every read is "
           "`factory engine get PATH key=value`, every action `factory engine do ACTION key=value [--preview]`, or the "
           "API at `/api/v1` with a token.", "",
           "| Topic | What it covers |", "|---|---|"]
    out += [f"| [{t['id']}](#{t['id']}) | {t['says']} |" for t in table["topics"]]
    out.append("")
    for t in table["topics"]:
        out += [f"## {t['id']}", "", t["says"], ""]
        held = [(x, kind) for kind in KINDS for x in table[kind] if x["topic"] == t["id"]]
        if not held:
            out += [f"No read or action yet: its commands are the CLI's (`factory {t['id']}`).", ""]
        for x, kind in held:
            out += entry(x, kind)
    return "\n".join(out)
```

```python
# plugins/factory/sfactory/engine.py (the docstring, replacing today's)
"""`factory engine …`: install, upgrade and run the factory engine (docs/designs/engine.md, sections 1 and 6).
`factory engine --help` lists the commands: those that act on this machine (HOST_COMMANDS, parsed here), then the
engine's own (engine/engine/cli.py, on engine/ops.py), as its parser says them.

The engine is its own program: a Docker Compose project (Temporal server, Postgres, UI) and a worker on the host.
Each Build ID gets a frozen snapshot of the code and its own virtualenv under
~/.local/share/solo/engine/builds/<build>, and its own worker service, so a worker can be restarted at
any time without ever running another build's code (Worker Versioning pins each run to the build it started on).
The Solo Desk (docs/designs/desk.md) is one more service, DESK_LABEL, always on the current build.

engine.toml has one writer, the functions under "settings" below (install, the engine's CLI and the desk call
them); its keys are documented in engine/engine/settings.py. One deploy, start or stop runs at a time (`deploy_lock`).

Standard library only: everything Temporal is in the engine's virtualenv.
"""
```

```python
# plugins/factory/sfactory/engine.py (replacing `_options`, `HOST_COMMANDS` and `main`'s opening; after `get`)
def table_of(*values: str) -> tuple[dict | None, str]:
    """The engine's table (its `/` read, with `values` as its options: none for the whole table, `words=…` for the
    search) on the current build, for the CLI's help and search: (its data, "") or (None, why it is not there: no
    build installed, or what the build said). They still answer with the CLI's own commands; this never stops the
    command."""
    if current_build() is None:
        return None, "the engine is not installed here (`factory engine install --repo PATH`)"
    answer, said = _asked("get", "/", *values)
    if answer is None:
        return None, said
    if "data" not in answer:
        return None, answer["error"]["message"]
    return answer["data"], ""


@dataclass(frozen=True)
class Host:
    """A command of `factory engine` that acts on this machine itself, so it is parsed here, before the engine's own
    CLI: what it does, and the options it takes."""

    says: str
    valued: tuple[tuple[str, str], ...] = ()  # an option that takes a value, with its value's name: ("--to", "DIR")
    flags: tuple[str, ...] = ()


HOST_COMMANDS: dict[str, Host] = {
    "install": Host("server up, deploy this checkout's build, schedules from config (--repo again for each repo)",
                    (("--repo", "PATH"),)),
    "upgrade": Host("deploy this checkout's build if it is new; move the engine's upkeep onto it; retire drained "
                    "builds and the server's records of them; delete old stores' files"),
    "start": Host("the containers, the workers and the desk"),
    "stop": Host("the desk, the workers and the containers (history kept)"),
    "backup": Host("one archive: Temporal's databases, the state, engine.toml", (("--to", "DIR"),)),
    "uninstall": Host("leave this machine clean: a backup, then every service, container, volume, build, state and "
                      "config file of the engine is removed (the machine record and your factory.toml stay)",
                      (("--to", "DIR"),), ("--dry-run", "--no-backup")),
    "build-id": Host("this checkout's Build ID"),
}


def usage() -> str:
    """`factory engine --help`'s first part, and every host command's --help: each with its options and what it does."""
    lines = ["usage: factory engine COMMAND …", "", "Commands that act on this machine:"]
    for name, host in HOST_COMMANDS.items():
        options = " ".join([*(f"[{o} {v}]" for o, v in host.valued), *(f"[{f}]" for f in host.flags)])
        lines += [f"  factory engine {name}" + (f" {options}" if options else ""), f"      {host.says}"]
    return "\n".join(lines) + "\n"


def own_help() -> int:
    """The engine's own commands (engine/engine/cli.py) as its parser says them, from the build that runs them."""
    own = os.environ.get(RUN_PYTHON)
    build = current_build()
    python = Path(own) if own else (BUILDS / build / ".venv" / "bin" / "python" if build else None)
    if python is None:
        print("The engine's own commands come with its build: `factory engine install --repo PATH`")
        return 0
    print("\nThe engine's own commands:")
    return engine_cli(python, "--help").returncode


def _options(cmd: str, rest: list[str]) -> dict[str, list[str]]:
    """A host command's options as HOST_COMMANDS declares them: `--name value` for the valued ones, `--flag` for the
    others; anything else refused."""
    host = HOST_COMMANDS[cmd]
    valued, flags = {o for o, _ in host.valued}, set(host.flags)
    got: dict[str, list[str]] = {}
    i = 0
    while i < len(rest):
        a = rest[i]
        if a in valued and i + 1 < len(rest):
            got.setdefault(a, []).append(rest[i + 1])
            i += 2
        elif a in flags:
            got.setdefault(a, [])
            i += 1
        else:
            raise SystemExit(f"factory engine {cmd} doesn't take {' '.join(rest[i:])} (factory engine --help)")
    return got


RUN_PYTHON = "FACTORY_ENGINE_PYTHON"  # set in an engine run's environment: the interpreter of its own build


def main(argv: list[str]) -> int:
    if not argv or argv[0] in {"-h", "--help"}:
        print(usage(), end="")
        return own_help()
    cmd, rest = argv[0], argv[1:]
    if cmd in HOST_COMMANDS:  # the engine's own CLI parses the rest; these act on the host, so they check first
        if {"-h", "--help"} & set(rest):
            print(usage(), end="")
            return 0
        opts = _options(cmd, rest)
    # from here on, today's main unchanged: `if cmd == "install":` … through its final `return engine_cli(…)`
```

The `main` body after the marked line is today's `plugins/factory/sfactory/engine.py:1345` onwards, unchanged.

```python
# engine/engine/api.py (the imports, the entries and `describe`)
from engine.factory import clihelp as factory_clihelp
from engine.factory import topics as factory_topics
# `Topic`, the twelve topic constants and `TOPICS` (today lines 142–166) are deleted. Each entry's `topic=X` becomes
# `topic=factory_topics.X` (ENGINE, FLEET, PROJECTS, FLOWS, RUNS, DECISIONS, TASKS, CI, PRODUCTION, MEASURES, SUPPORT,
# TABLE), `RUNS.id` in the routes read's example becomes `factory_topics.RUNS.id`, and the `topic: Topic` field of
# `Action`, `Read` and `Stream` becomes `topic: factory_topics.Topic`.
# The routes read gains one option and two answer keys, and passes the option on:
#     lambda ctx, p: describe(p.get("topic", ""), p.get("entry", ""), p.get("words", "")),
#     options=(…topic…, …entry…,
#              Field("words", "only the entries that have the most of these words, best first (what "
#                             "`factory find` searches)", False)),
#     answer=(…api, topics, reads, actions, streams…,
#             Field("found", "with words: each entry found, best first: its kind (read, action or stream) and name",
#                   False),
#             Field("missing", "with words: the words no entry has", False)),


def describe(topic: str = "", entry: str = "", words: str = "") -> dict[str, Any]:
    """The API as data: what `factory engine get /` and GET /api/v1/ answer. `topic` narrows it to one topic's
    entries, `entry` to the entries of that name; none: every one. `words` narrows it to the entries that have the
    most of them, ranked by the one search (search.searched), and adds `found` in that order and `missing`. Its topics
    are the one list (sfactory/topics.py)."""
    if words:
        whole = describe(topic, entry)
        hits = factory_search.searched(whole, words.split())
        kept = {(f["kind"], f["name"]) for f in hits["found"]}
        for kind, rows in (("read", "reads"), ("action", "actions"), ("stream", "streams")):
            whole[rows] = [x for x in whole[rows] if (kind, x["name"]) in kept]
        return {**whole, **hits}
    if topic and topic not in factory_topics.TOPICS:
        raise Refused(f"no topic {topic}: one of {', '.join(factory_topics.TOPICS)}", 400, "unknown-topic")

    def asked(x: Read | Action | Stream) -> bool:
        return (not topic or x.topic.id == topic) and (not entry or x.name == entry)

    reads = [r for r in READS.values() if asked(r)]
    actions = [a for a in ACTIONS.values() if asked(a)]
    streams = [x for x in STREAMS if asked(x)]
    if entry and not (reads or actions or streams):
        raise Refused(f"no read, action or stream named {entry}" + (f" in {topic}" if topic else "")
                      + " (GET / lists them)", 404, "not-found")
    return {"api": VERSION,
            "topics": [{"id": t.id, "says": t.says} for t in factory_topics.TOPICS.values() if not topic or t.id == topic],
            "reads": [{"name": r.name, "topic": r.topic.id, "method": "GET", "path": "/api/v1" + r.path,
                       "says": r.says, "scope": r.scope, "desk": r.desk, "options": _fields(r.options),
                       "answer": {"many": r.many, "keys": _fields(r.answer)}, "example": shown(r)} for r in reads],
            "actions": [{"name": a.name, "topic": a.topic.id, "method": "POST", "path": "/api/v1" + a.path,
                         "says": a.says, "scope": a.scope, "preview": a.preview is not None,
                         "fields": _fields(a.fields), "example": shown(a)} for a in actions],
            "streams": [{"name": x.name, "topic": x.topic.id, "method": "GET", "path": x.path, "says": x.says,
                         "scope": x.scope} for x in streams]}
```

In `engine/engine/factory.py`, the line `from sfactory import bindings, board, callflow, …` gains `apidoc`, `clihelp`,
`cliparse` and `topics`, in its alphabetical places.

```python
# engine/engine/cli.py (imports: the line `from engine.factory import flow as factory_flow, …` gains these names)
from engine.factory import apidoc as factory_apidoc, clihelp as factory_clihelp, cliparse, topics as factory_topics

GET_SAYS = ("any read of the one table, as JSON: `get /` lists every read and action (`get / topic=runs` one topic's, "
            "`get / entry=ruler` one entry, `get / words=time lost` those with the words); `get PATH --help` says one "
            "read's options, answer and example; `factory find WORDS` searches them and the CLI's commands")
DO_SAYS = ("any action of the one table, as JSON (--preview: what it would change); `do NAME --help` says its fields "
           "and one example; `factory find WORDS` searches them all")


def _nearby() -> list[cliparse.Item]:
    """Beside its own commands, what a word that names none of them is matched with: the host commands `factory engine`
    parses itself (sfactory/engine.py) and every read, action and stream of the table."""
    host = [cliparse.Item("command", name, h.says, f"factory engine {name}", factory_topics.ENGINE.id)
            for name, h in install.HOST_COMMANDS.items()]
    return [*host, *factory_search.entries(api.describe())]


def entry_help(verb: str, target: str) -> str:
    """`get PATH --help` and `do NAME --help`: one entry as the API's document says it (apidoc.entry): its sentence,
    its options or fields, its answer and one example. PATH is a read's own (`/runs/{id}`, as `factory TOPIC` lists
    it) or one with its values (`/runs/r-1`)."""
    if verb == "get":
        path = target if target.startswith("/") else "/" + target
        read = next((r for r in api.READS.values() if r.path == path), None)
        if read is None and (found := api.match("GET", path)) is not None:
            read = found[0]
        if not isinstance(read, api.Read):
            raise SystemExit(f"factory engine: no read at {target} (`factory engine get /` lists them, "
                             "`factory find WORDS` searches them)")
        name, kind = read.name, "reads"
    else:
        if target not in api.ACTIONS:
            raise SystemExit(f"factory engine: no action {target} (`factory engine get /` lists them, "
                             "`factory find WORDS` searches them)")
        name, kind = target, "actions"
    return "\n".join(factory_apidoc.entry(api.describe(entry=name)[kind][0], kind)) + "\n"
```

In `parser()`, the first line becomes
`p = cliparse.Parser(prog="factory engine", description="The factory engine's commands", nearby=_nearby)`, and the
`get` and `do` subparsers (today `engine/engine/cli.py:863–872`) become:

```python
# engine/engine/cli.py (inside parser(), replacing the `gt = …` and `do = …` lines)
    gt = sub.add_parser("get", add_help=False, help=GET_SAYS, description=GET_SAYS)
    gt.add_argument("-h", "--help", action="store_true",
                    help="with PATH: that read's options, answer and one example; alone: this help")
    gt.add_argument("path", nargs="?", help="a read's path, as `factory TOPIC` lists it (/runs/{id}) or with its "
                                            "values (/runs/r-1)")
    gt.add_argument("values", nargs="*", help="key=value: the read's options (`get PATH --help` names them)")
    gt.set_defaults(usage=gt.format_help)
    do = sub.add_parser("do", add_help=False, help=DO_SAYS, description=DO_SAYS)
    do.add_argument("-h", "--help", action="store_true",
                    help="with NAME: that action's fields and one example; alone: this help")
    do.add_argument("action", nargs="?")
    do.add_argument("values", nargs="*", help="key=value: the action's fields (`do NAME --help` names them)")
    do.add_argument("--preview", action="store_true")
    do.set_defaults(usage=do.format_help)
```

```python
# engine/engine/cli.py (the opening of run(), the rest of it unchanged)
async def run(argv: list[str]) -> int:
    a = parser().parse_args(argv)
    if a.command in ("get", "do"):  # one entry's help, or get's and do's own: no settings, no engine
        target = a.path if a.command == "get" else a.action
        if a.help:
            print(entry_help(a.command, target) if target else a.usage(), end="")
            return 0
        if not target:
            raise SystemExit(f"factory engine {a.command}: say which "
                             f"{'read (its path)' if a.command == 'get' else 'action'}: `factory engine {a.command} --help`")
    if a.command == "build-id":
        print(build_id())
        return 0
    settings = settings_mod.load()
```

The class swap in every other module that builds a parser is two edits, nothing else:

| File | The import it gains | The line that changes |
|---|---|---|
| `plugins/factory/sfactory/tasks/cli.py` | `from .. import cliparse` | `parser()`: `argparse.ArgumentParser(prog="factory task", …)` → `cliparse.Parser(…)` |
| `plugins/factory/sfactory/taskfiles.py` | `from . import cliparse` | `main`: `argparse.ArgumentParser(prog="factory task", …)` → `cliparse.Parser(…)` |
| `plugins/factory/sfactory/merge/cli.py` | `from .. import cliparse` | `parser`: `argparse.ArgumentParser(prog="factory pr", …)` → `cliparse.Parser(…)` |
| `plugins/factory/sfactory/ci/cli.py` | `from .. import cliparse` | `main`: `argparse.ArgumentParser(prog="factory ci", …)` → `cliparse.Parser(…)` |
| `plugins/factory/sfactory/practices.py` | `from . import cliparse` | `main`: `argparse.ArgumentParser(prog="factory practices", …)` → `cliparse.Parser(…)` |
| `plugins/factory/sfactory/sdlc.py` | `from . import cliparse` | `main`: `argparse.ArgumentParser(prog="factory sdlc", …)` → `cliparse.Parser(…)` |
| `plugins/factory/sfactory/gate.py` | `from . import cliparse` | `_parser`: `argparse.ArgumentParser(prog="factory verify", …)` → `cliparse.Parser(…)` |
| `plugins/factory/sfactory/agent.py` | `from . import cliparse` | `main`: `argparse.ArgumentParser(prog="factory fleet", …)` → `cliparse.Parser(…)` |
| `plugins/factory/sfactory/lenses.py` | `from . import cliparse` | `main`: `argparse.ArgumentParser(prog="factory lenses", …)` → `cliparse.Parser(…)` |
| `plugins/factory/sfactory/keptpage.py` | `from . import cliparse` | `main`: `argparse.ArgumentParser(prog="factory page", …)` → `cliparse.Parser(…)` |
| `plugins/factory/sfactory/branches/tidy.py` | `from .. import cliparse` | `main`: `argparse.ArgumentParser(prog="factory branches", …)` → `cliparse.Parser(…)` |
| `plugins/factory/sfactory/look/cli.py` | `from .. import cliparse` | `main`: `argparse.ArgumentParser(prog="factory look", …)` → `cliparse.Parser(…)` |
| `plugins/factory/sfactory/reports/cli.py` | `from .. import cliparse` | `build_parser`: `argparse.ArgumentParser(prog="factory report", …)` → `cliparse.Parser(…)` |
| `engine/engine/worker.py` | `from engine.factory import cliparse` | `main`: `argparse.ArgumentParser(prog="engine.worker", …)` → `cliparse.Parser(…)` |
| `engine/engine/desk/preview.py` | `cliparse` joins its `from engine.factory import report_page` line | `argparse.ArgumentParser(description=__doc__)` → `cliparse.Parser(description=__doc__)` |

A module whose only use of `argparse` was that constructor drops `import argparse`. One that still names
`argparse.SUPPRESS`, `argparse.REMAINDER` or `argparse.Namespace` keeps it.

In `plugins/factory/sfactory/reports/layout.py`, the "did you mean" takes the one spelling matcher (`from .. import
cliparse` joins its `from .. import overlay, status` line; `import difflib` goes):

```python
            near = cliparse.spelled(name, sorted(known))
            problems.append(f"{found.path.name}: no state or stage is called `{name}`, so it is never chosen"
                            + (f"; did you mean {' or '.join(f'`{n}`' for n in near)}?" if near else ""))
```

```python
# plugins/factory/sfactory/machine/cli.py (main, from its first line to `a = p.parse_args(argv)`; the rest unchanged)
def main(argv: list[str]) -> int:
    p = cliparse.Parser(prog="factory machine", description=USAGE.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show", help="what this machine hosts, and each part's steps both ways")
    su = sub.add_parser("setup", help="set up the parts named (factory, <owner>/<repo>:production or "
                                      "<owner>/<repo>:dev): the factory first, then production, then dev; as a "
                                      "member with --role member --join URL --as ID --code CODE, else the control plane")
    su.add_argument("parts", nargs="+")
    su.add_argument("--role", choices=("control-plane", "member"), default="")
    su.add_argument("--join", default="", help="member: the control plane's address")
    su.add_argument("--as", dest="machine_as", default="", help="member: this machine's fleet id")
    su.add_argument("--code", default="", help="member: the one-time join code")
    su.add_argument("--checkout", default="", help="one project part's checkout, instead of its config's")
    su.add_argument("--no-resume", action="store_true", help="leave production paused (to restore data first)")
    su.add_argument("--instance", default="", help="production: the instance to join (default: this machine's id)")
    su.add_argument("--label", action="append", default=[], help="production: a label of the instance (repeatable)")
    su.add_argument("--url", default="", help="production: its address, when the environment's template doesn't fit")
    su.add_argument("--take", action="store_true", help="production: take the instance from a holder that is gone")
    su.add_argument("--dry-run", action="store_true")
    td = sub.add_parser("teardown", help="leave the parts named, or every part it hosts when none is named: the "
                                         "reverse order of setup; a part set up by hand is found where its config "
                                         "puts it (or --checkout)")
    td.add_argument("parts", nargs="*")
    td.add_argument("--checkout", default="", help="one project part's checkout, when not where its config puts it")
    td.add_argument("--instance", default="", help="production: the instance to leave (default: this checkout's)")
    td.add_argument("--retire-only", action="store_true",
                    help="production: only retire --instance on the record, from anywhere (its machine is gone)")
    td.add_argument("--dry-run", action="store_true")
    rs = sub.add_parser("resume", help="lift production's pause (after a restore, with --no-resume)")
    rs.add_argument("part")
    se = sub.add_parser("secrets", help="keep this machine's secret files in the project's store")
    se.add_argument("action", choices=("save",))
    se.add_argument("part")
    se.add_argument("--checkout", default="")
    sub.add_parser("step", help="a flow's step: the direction and parts from its inputs ($FACTORY_IN_…)")
    if not argv:  # alone: what it can do, exit 0 as it always answered
        p.print_help()
        return 0
    a = p.parse_args(argv)
```

`machine/cli.py` gains `from .. import cliparse`. `plugins/factory/sfactory/machine/__init__.py`'s docstring keeps its
first paragraph and its last two paragraphs (the tools and secrets; what a part is and the order). The usage block in
between is deleted.

```python
# plugins/factory/sfactory/cost.py (the docstring's usage block is replaced by this sentence; then ACTIONS and main)
"""Agent spend by department (a function: Product, Design, Engineering, Quality, Release, Upkeep, Chief of Staff,
Direct) and project (a repo, the second dimension), with budgets and the checks that hold runs to them.
`factory cost --help` says the report's options and every action (ACTIONS).

Spend is priced at API list rates (sfactory/usage.py); on a subscription it is the value of the work, not a bill.
The org: sfactory/org.py. Config: [cost], [org], [[budgets]] in the user file and each repo's .factory.toml
(docs/factory-toml.md). Spec: docs/tasks/F-33-costs-budgets.md.
"""

ACTIONS: dict[str, str] = {  # `factory cost ACTION`; none: the report, by --by over --since
    "budgets": "each budget's state; exit 1 when any is over",
    "page": "the costs page: one self-contained HTML file",
    "org": "the org as resolved: departments and what each owns",
    "check": "exit 1 with the reason when a hard budget stops this repo's --capability runs",
    "hook": "SessionStart: one line per budget at its danger line or over, else silent",
    "refresh": "bring the usage store and the saved budget state up to date",
}


def main(argv: list[str]) -> int:
    first = argv[0] if argv[:1] and not argv[0].startswith("-") else ""
    if first and first not in ACTIONS:
        items = [cliparse.Item("command", name, says, f"factory cost {name}", "") for name, says in ACTIONS.items()]
        print(cliparse.unknown("factory cost", first, items), end="", file=sys.stderr)
        return cliparse.EXIT_USAGE
    action = first or "report"
    rest = argv[1:] if first else argv
    if action == "hook":
        out = hook()
        if out:
            print(out)
        return 0
    if action == "refresh":
        return refresh()
    ap = cliparse.Parser(prog=f"factory cost{'' if action == 'report' else ' ' + action}",
                         description=__doc__.split("\n\n")[0],
                         epilog="Actions: " + "; ".join(f"factory cost {n}: {s}" for n, s in ACTIONS.items())
                         if action == "report" else None)
    # from here on, today's main unchanged: `ap.add_argument("--repo", …)` … through its end
```

`cost.py` gains `from . import cliparse`, beside its other `from . import` lines. The `main` body after the marked line
is today's `plugins/factory/sfactory/cost.py:709` onwards, unchanged.

```python
# plugins/factory/sfactory/evalselect.py (main, replacing today's)
def main(argv: list[str], cfg: config_mod.Config) -> int:
    ap = cliparse.Parser(prog="factory evals", description="the evals tier's command over the eval cases the change "
                                                           "reads (plugins/factory/evals/README.md)")
    rn = ap.add_subparsers(dest="action", required=True).add_parser(
        "run", help="run COMMAND (after --) with a --tag for each skill the change touched, or say why no case runs")
    rn.add_argument("command", nargs=argparse.REMAINDER, help="-- then the tier's command")
    a = ap.parse_args(argv)
    command = a.command[1:] if a.command[:1] == ["--"] else a.command
    if not command:
        rn.error("give the tier's command after --: factory evals run -- COMMAND...")
    return run(command, cfg)
```

`evalselect.py` gains `import argparse` (if it lacks it) and `from . import cliparse`.

```python
# plugins/factory/sfactory/dispatch_steps.py (main, replacing today's)
def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] not in COMMANDS:
        items = [cliparse.Item("command", name, (fn.__doc__ or "").split("\n")[0], f"factory dispatch {name}", "")
                 for name, fn in COMMANDS.items()]
        print(cliparse.unknown("factory dispatch", argv[0] if argv else "", items), end="", file=sys.stderr)
        return cliparse.EXIT_USAGE
    try:
        print(COMMANDS[argv[0]](os.environ, Path.cwd()))
    except (dispatch.DispatchError, board.BoardError, config_mod.ConfigError, flow.FlowError, LookupError) as e:
        print(f"factory dispatch {argv[0]}: {e}", file=sys.stderr)
        return 1
    return 0
```

`dispatch_steps.py` gains `cliparse` in its `from . import atonce, board, …` line.

```markdown
<!-- plugins/factory/skills/find/SKILL.md -->
---
name: find
description: Finds any fact about the system (a run, its outputs, its cost, time, a failure, a log) by starting at `factory find WORDS`, before reading the system's files or stores. Use when you need such a fact, in any project.
metadata:
  department: engineering
---

# Find a fact about the system

Run `factory find WORDS` with the words of what you need. Each match prints with the command that runs it: run that
one. `factory` alone lists the topics.
```

The description lines of the two trimmed skills become:

```yaml
# plugins/factory/skills/efficiency/SKILL.md (the `description:` line)
description: Finds where agent sessions, factory runs and an app's own model calls waste tokens or repeat work, and turns each pattern into a concrete fix filed as a task or a small factory PR. Use when asked to review token spend, session efficiency or agent waste, or when a scheduled factory efficiency run starts.
```

```yaml
# plugins/factory/skills/upgrade/SKILL.md (the `description:` line)
description: Upgrades a repo's dependencies end to end — reads every release note in between, changes the code for breaking changes and deprecations, and leaves one tested change per run; risky moves become tasks. Use when asked to upgrade or update dependencies, check for new versions, or when a scheduled factory upgrade run starts.
```

```markdown
<!-- CLAUDE.md (a new paragraph after the opening one, before "## Rules") -->
For any fact about the system (a run, its outputs, its cost, time, a failure, a log), start at `factory find WORDS`,
before reading its files or stores.
```

The "Adding" item "A read or an action" keeps its first sentence and points its second at that line, so CLAUDE.md
says where to start once:

```markdown
<!-- CLAUDE.md, "Adding", "A read or an action": its last sentence, replacing "An agent learns the API from …" -->
An agent learns the API as the opening paragraph says (`factory find WORDS`), never from the stores.
```

## Principles

- principles.reuse: The help reuses what already declares each fact:
  - each module's argparse parser, for options and subcommands;
  - the engine's `/` read (`api.describe`, task 926), for entries;
  - `apidoc`'s renderer, for one entry's text;
  - `engine._asked`, the subprocess path `factory engine get` and `doc show api` use;
  - the `/` read itself, given a `words` option, for the search of the table;
  - `difflib.SequenceMatcher`, for spelling;
  - the skill listing every session already loads, for the pointer.

  Mechanisms weighed:
  - `reports/layout.py`'s "did you mean" (`difflib.get_close_matches(…, n=1, cutoff=0.6)`) is the one nearest-name
    matcher the repository had: it now calls `cliparse.spelled`, so there is one.

  Mechanisms weighed and left:
  - argparse's `suggest_on_error` names one spelling match and still prints the usage;
  - `skillsinventory` walks only one root;
  - a SessionStart hook breaks rule 5;
  - a new registry module would sit beside the dispatch.

  The new parts are the command table, which replaces the `if` chain, and `cliparse`, which replaces none: no shared
  parser existed.
- principles.a-flow: Nothing here changes state. Help and search are reads of declarations and of the `/` read, so
  they need no flow. `find` starts nothing, and the commands it prints run through their own flows as before.

  Every face (CLAUDE.md rule 12, engineering rules §3): the search of the engine's table is the `/` read's
  `words` option, answered in the engine by `search.searched` (`sfactory/search.py`, of no face), so the API and the Desk have it as the CLI does; no
  face searches the table by code of its own. What only the CLI ranks itself is its own declaration: its topics and
  its top-level commands. Level 2 is the `/` read narrowed by topic, which every face already has. The topic with
  no entry yet (`docs`) is a named, closed gap (`NO_ENTRY_YET`), shown in the API document, not hidden.
- principles.generic: The table and topics name no project. The pointer ships in the plugin, which every project's
  session loads (`agentclients` passes `--plugin-dir`, and `install.sh` links it for a person's session). Nothing
  depends on the OS or on the tracker.
- principles.root-cause: The cause is that the CLI's commands were not declared. The dispatch was an `if` chain and
  the help was a second, hand-kept copy, so a command could be dispatched and not listed (task 799, today eight
  commands). The fix makes the dispatch a lookup in the declaration the help is drawn from, so a command cannot be
  dispatched without being listed. One parser class, held by `tests/test_one_parser.py`, makes every refusal the
  nearest answer at every depth.
- principles.simple: Each part serves an ask:
  - the topics: levels 1 and 2;
  - the table: reachability and examples;
  - `cliparse`: the nearest answer;
  - `find`: search;
  - the skill and the CLAUDE.md line: the pointer;
  - `get/do --help`: level 3 of an entry.

  Left out: JSON output for `find`, autocorrect, aliases, and subcommands in `find`.
- principles.prior-art: Systems read, and what was taken and left:
  - gh, docker: group commands under areas, and a bare group prints its commands (taken).
  - git (`help.autocorrect`, "The most similar commands are"), cargo ("a command with a similar name exists"):
    answer a mistyped command with the nearest ones and stop (taken). Running the guess (git's autocorrect) and their
    chosen edit-distance thresholds (left: `spelled` shows every name that ties for the best ratio, with no count, and
    its floor is difflib's documented one, cited).
  - `man -k` / `apropos`: search names and one-line sentences (taken, with the words of options and answers weighed
    below). npm `help-search`, weighting a match by how rare the word is (taken, as `log(N/df)`, whose order ranks
    the words). The Snowball English stemmer (Porter2, snowballstem.org/algorithms/english/stemmer.html), for a
    word's forms: its steps 1a, 1b, 1c and 5, which take a plural, `-ed`, `-ing` and a last `e` by the word's regions
    R1 and R2 and its short syllables (taken). Its steps 2 to 4 (derivations such as `-ation` and `-ment`), its list
    of exceptional words and its three prefixes that move R1 (left: the ask names plurals, `-ed` and `-ing`, and a
    list of words is what it rules out).
  - kubectl `explain RESOURCE` and `api-resources`: one entry's fields as level 3, and the list of resources (taken,
    as `get PATH --help` and level 2).
- principles.scales: A new command is one `Command` entry, and a new read, action or topic is data in the table or in
  `topics.py`. Each appears at its level and in `find` with no text to edit. Level 1 stays one line per topic at a
  hundred commands. A topic that outgrows one screen is split as data (a new `Topic`), never by code.
- principles.a-setting: No value here is one a person would tune, so there is no new setting:
  - nearest shows every name that ties for the best spelling ratio, with no count, at difflib's documented floor;
  - `find` shows every item no other beats on every asked word, ranked word by word from the rarest;
  - the weights are `log(N/df)`, from the items, and only their order is used;
  - a word's forms are the Snowball English stemmer's, cited;
  - widths are the longest command shown;
  - the exit status is argparse's.
- principles.one-owner: Each fact has one owner:
  - topics: `sfactory/topics.py`, which the engine's table reads;
  - top-level commands, and each one's sentence: `cli.COMMANDS` (`Command.says` names what the command is for and
    none of its subcommands; a parser `cli.py` builds takes its description from `BY_NAME[name].says`);
  - options and subcommands: each command's parser;
  - entries: `engine/api.py`;
  - the search of the table: the `/` read's `words` (`search.searched`, in `sfactory/search.py`);
  - a name spelled like another: `cliparse.spelled`, which `reports/layout.py` also calls;
  - one entry's text: `apidoc.entry`;
  - host commands' options: `engine.HOST_COMMANDS`, which `_options` and `usage` both read;
  - cost's actions: `cost.ACTIONS`.

  The pointer sentence has two copies, one in the plugin skill and one in Solo's CLAUDE.md, because the ask names
  both places: the skill's description reaches every project's session through the listing, and CLAUDE.md is loaded
  whole in this repository's sessions, not as a budgeted listing. Each is checked to name a command that exists (tests
  7 and 20), and CLAUDE.md's "Adding" sentence points at its line instead of naming other entry points. The
  hand-written usage blocks in `cli.py`, `engine.py`, `cost.py` and `machine/__init__.py` are deleted.
- principles.one-pattern: There is no page. The terminal text reuses one renderer for a list of items
  (`cliparse.rows`) and one for an entry (`apidoc.entry`).
- principles.decision-first: No decision is read from this. Level 1 opens with how to search, the one thing a lost
  agent needs first, and level 2 with the topic's sentence.
- principles.no-magic-values: Every value is derived or cited:
  - the nearest by spelling: every name that ties for the best `SequenceMatcher` ratio, no count; its floor,
    `cliparse.SPELLED_LIKE`, is the one chosen value, with its written reason (no state or derivation says when a name
    is spelled like a word: with no floor `xyz` answers `inbox`), cited to difflib's documented cutoff and declared
    once (`reports/layout.py` reads it through `spelled`);
  - how many results show: the words and the items decide (every item no other beats on every asked word: one
    with each of its words, as strongly placed, and a rarer one);
  - the weights: `log(items / items with the word)`, in their order;
  - when an ending goes: the word's own regions and syllables, as the cited Snowball stemmer says;
  - column widths: the longest command shown;
  - exit 2: argparse's usage status, cited in `EXIT_USAGE`.

  No wait, poll or timeout is added. The tests use no clock.
- principles.code-over-agent: Everything is code, with no agent step and no flow. The skill only points: the agent
  keeps the judgment of which words to search and which printed command answers its question.

## Constraints & Verification

- **Names.**
  - New modules: `sfactory/topics.py`, `sfactory/search.py`, `sfactory/cliparse.py`, `sfactory/clihelp.py`.
  - The table: `cli.COMMANDS` (a tuple of `clihelp.Command`) and `cli.BY_NAME`.
  - Runners are named `run_<name>`, and the commands parsed in `cli.py` itself run through `_here(name)`, i.e.
    `local(name, …)`.
  - The engine side: `engine.table_of`, `engine.Host`, `engine.usage`, `engine.own_help`, `engine/cli.py`'s
    `entry_help` and `_nearby`, `apidoc.entry`, and the routes read's `words` option with its `found` and `missing`
    keys, answered by `search.searched`.
  - The one spelling matcher: `cliparse.spelled` and its floor `cliparse.SPELLED_LIKE`. The closed list of topics with
    no entry yet: `NO_ENTRY_YET` in `engine/tests/test_every_entry.py`.
- **Imports.**
  - Within `sfactory`, the new modules import only each other and the standard library. `search` and `topics`
    import only the standard library; `cliparse` imports `search` and `topics`; `clihelp` imports `cliparse`,
    `search` and `topics`.
  - The engine reaches them through `engine.factory` (`from engine.factory import topics as factory_topics`), never by
    a direct `sfactory` import in engine code. Engine tests may import `sfactory`, as `test_every_entry.py` already
    does.
- **A topic that is also a command** (`engine`, `fleet`, `ci`, `flows`) is the topic when the word is given alone. A
  new command whose name is a topic id must need a subcommand. This is stated in `topics.py`'s docstring and held by
  test 17.
- **Errors, each with what happens:**
  - A top-level word that is neither a topic nor a command: `cliparse.unknown` on stderr, exit 2.
  - A subcommand that is not there, at any depth of any `cliparse.Parser`: the same, from its siblings and `nearby`.
  - No build installed or the build refuses (an older build refuses `words`): level 2 and `find` answer with the
    commands, plus one line saying why the entries are missing. Level 2 exits 0; `find` exits 0 with hits and 1 with
    none.
  - `get PATH --help` for no read: the engine's "no read at PATH" with the `find` line, exit 1. `do NAME --help` for
    no action: "no action NAME", exit 1.
  - `get` or `do` with neither a target nor `--help`: a one-line refusal naming `--help`, exit 1.
  - A `cost` first word that is neither an action nor an option: the nearest action, exit 2.
- **Do not:**
  - Keep any usage block in a docstring that restates a parser.
  - Keep a placeholder `sub.add_parser` for a command another module parses.
  - Build an `ArgumentParser` (by any imported name) or subclass it outside `cliparse.py` in `sfactory` or
    `engine/engine`. There is no exception: the Desk's sample server takes `cliparse.Parser` too.
  - Search the engine's table on the CLI side: `find` asks the `/` read's `words`.
  - Give a `Command.says` a list of its subcommands, or write a parser's description in `cli.py` beside its `says`.
  - Let level 1 ask the engine.
  - Truncate a sentence to fit a width.
  - Run a guessed command.
  - Add `find` results for subcommands.
- **The pointer text** must not use angle brackets in a skill description (skillcheck SC007): it reads
  `factory find WORDS`. The CLAUDE.md line and the skill description are worded differently, so SC020 (a long line
  repeated in a skill and CLAUDE.md) does not fire.
- **`--help` of a top-level command** keeps the parser's text and then prints one `Example:` line. A command whose own
  help exits or returns a status other than 0 keeps that status, and no example follows (test 16).

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | `test_every_command_is_reachable_from_level_one` | `tests/test_clihelp.py` | tests (unit) | For every `COMMANDS` entry: its topic is in `topics.TOPICS`, and the overview lists its topic. A command not hidden is a row of `topic_page(its topic, COMMANDS, None, why)`. A hidden one has a reason, is in no topic page, and `found` returns it with the reason. Names are unique. `cli.main([])` and `cli.main(["--help"])`, with `engine.table_of` patched to raise, exit 0 and print every topic's line: level 1 never asks the engine. |
| 2 | `test_every_example_names_its_own_command` | `tests/test_clihelp.py` | tests (unit) | Each `Command.example` starts with `factory <name>`. For the commands `cli.py` parses itself (`local`, `rules`, `notify`, `flows`, `find`), `cli.main([*the example's words after factory, "--help"])` exits 0 in a fixture repo (`make_project`): argparse parses the example's subcommands, so one that does not exist fails, and stops at `--help` before the command acts. `cli.main(["rules", "--help"])` prints `usage: factory rules` and then `Example: factory rules engineering`. |
| 3 | `test_a_topic_page_lists_the_tables_entries_under_their_topic` | `tests/test_clihelp.py` | tests (unit) | With a sample table (the `/` read's shape): each entry is a row of its own topic's page, with its command (`factory engine get /runs`, `factory engine do flow-stop`) and sentence, and is in no other topic's page. A row's command is the text before its first two-space gap, compared exactly with `cliparse.command(item)`, never by substring. With `table=None`, the page lists the commands and says why the rest is missing. `cli.main(["runs"])`, with `engine.table_of` faked at the module boundary, prints the runs page. |
| 4 | `test_a_command_that_is_not_there_answers_the_nearest_never_the_usage` | `tests/test_clihelp.py` | tests (unit) | `cli.main(["run"])` returns 2. Its stderr has `no command \`run\``, a row for `factory runs`, and `Search everything: factory find run`, and no `usage:`. `cli.main(["tsak"])` answers with `factory task` (by spelling). |
| 5 | `test_a_subcommand_that_is_not_there_answers_its_nearest_sibling` | `tests/test_clihelp.py` | tests (unit) | `tasks.cli.parser().parse_args(["list"])` exits 2. Its stderr has the `factory task board` row (its help has "list") and `factory find task list`, and no `usage:`. A sample `cliparse.Parser` nested two deep answers the same at the inner level, with the inner prog. |
| 6 | `test_find_ranks_by_the_words_and_reports_the_missing` | `tests/test_clihelp.py` | tests (unit) | Over sample items, with the expected order worked out by hand in a comment: a word in an item's name ranks it above one that has the word only in its sentence. One with the word in its sentence ranks above one with it only in `more`. The rarest word orders: an item with it ranks above one with only lighter words (`cat`, `cost of a run`), even when the lighter words weigh more together (one item says `spend`, four say `step run flow`), and an item lacking it is not cut unless another has each of its words, as strongly placed, and a rarer one (`the dog` cuts the cat). A rare word no other word goes with never cuts the rest: `how do I stop a run` over sample items answers support, flow-stop and trust-stop, and cuts two items that have only `run`. Two words that weigh the same and no item has both show both; a word every item has finds them all. The words' weight orders before the name: an item with the rare word and the next one in its sentence ranks above one with only the rare word in its name. Each word's forms are one word (`crashes`, `failed`, `notes`, `statuses`), and `red ring our this note not one on here her` keep their forms. A word no item has is listed as missing, as it was asked. `spelled` returns every name tied for the best ratio, and none when the best is below `SPELLED_LIKE`. `search.searched` over a sample table answers `found` in rank order and `missing`. `nearest` stops at a name that is the word, and otherwise answers the items with the word in their name, path or sentence, then those spelled like it (`log` over `backlog` and a deploy that says log: both, the deploy first). `found(…, answer, "")` prints the topics and commands, then the answer's entries in its order; `found(…, None, why)` prints the commands and `The engine's reads and actions were not searched: <why>.`, exit 0 with hits. Nothing found gives exit 1 and names `factory`. `words("run's runs class")` is `["run", "run", "class"]`. |
| 7 | `test_the_pointer_is_among_what_a_session_loads` | `tests/test_clihelp.py` | tests (unit) | For a fixture project (`make_project`), the skills a session loads are the project's own plus the factory plugin's (the folder `agentclients.CLIENTS["claude"].plugin_args` passes), read with skillcheck's `discover`. Among them, one model-invocable skill's description names `` `factory find `` with the words that follow. The word after `factory` is a key of `cli.BY_NAME`. (The listing budget is `skillcheck . --strict`'s to hold, in CI; this test does not repeat it.) |
| 8 | `test_no_module_builds_another_parser` | `tests/test_one_parser.py` | tests (unit) | By syntax tree over `plugins/factory/sfactory` and `engine/engine` (tests excluded, no other exception): outside `plugins/factory/sfactory/cliparse.py`, no call of `ArgumentParser` by any name it is imported under (`argparse.ArgumentParser`, a bare `from argparse import ArgumentParser`, or an alias), and no class whose bases name `ArgumentParser` either way. Samples of each shape in the test are found. A failure names the file and line. |
| 9 | `test_factory_run_is_gone_its_capabilities_are_flows` | `tests/test_sfactory.py` | tests (unit) | `cli.main(["run", "efficiency"])` returns 2, and its stderr names `factory find run`. The runner still has no `PROMPTS` or `run`. |
| 10 | `test_every_entry_names_a_declared_topic_and_every_topic_holds_one` | `engine/tests/test_every_entry.py` | tests (unit) | Every entry's topic is the one object in `topics.TOPICS`. Every topic has a sentence and holds an entry of the table, but those in `NO_ENTRY_YET` (`{"docs": reason}`, its reason naming the read that would empty it). A topic in `NO_ENTRY_YET` that now holds an entry fails too ("delist it"), so the list only shrinks. |
| 11 | `test_the_api_document_is_the_table` | `engine/tests/test_every_entry.py` | tests (unit) | The document's headings are every topic, in `topics.TOPICS` order. Each entry and its example CLI line is under its topic. A topic of `NO_ENTRY_YET` says it has no read or action yet and names `factory <id>`. |
| 12 | `test_every_read_and_action_is_listed_under_its_topic` | `engine/tests/test_help.py` | tests (unit) | On `api.describe()`: every item of `search.entries` is a row of its own topic's `topic_page` and of no other topic's. A row's command is the text before its first two-space gap, compared exactly with `cliparse.command(item)` (commands nest across topics, as `/projects` and `/projects/{project}/ci`, so a substring would match wrongly). |
| 13 | `test_the_table_is_searched_in_an_agents_own_words` and `test_a_plain_question_finds_what_it_asks_for` | `engine/tests/test_help.py` | tests (unit) | `api.describe(words=…)`: "cost" has the `costs` read among `found`, "time lost" has `ruler`, "a run's output file" has `kept`; each is also in the answer's `reads` with its path. Membership only: the order over the real table is test 6's to prove on sample items. A word no entry has is in `missing`. A plain question: "cost of a run" has `costs` and `factory find` the `cost` command, "why did a run fail" and "show me the runs that failed today" have `causes`, "outputs of a step" has `kept`, "where is the addendum for this kind of project" has `practices`, "how do I stop a run" has `flow-stop`, "how do i see what a step cost" and "what did the agent spend on each step of the flow" have `costs`; `fails`, `failed` and `failing` find what `fail` finds, and `crashes` and `crashed` what `crash` finds, or say plainly that no entry has the word. The table's `missing` and the CLI's answer are each held to their own contract: `missing` names the word when no entry has it, whatever the CLI's commands say. |
| 14 | `test_a_guess_at_an_engine_command_answers_the_nearest` | `engine/tests/test_help.py` | tests (unit) | For `log`, `schedules` and `runs`, `engine.cli.parser().parse_args([guess])` exits 2. Its stderr says `no command \`<guess>\``, has `factory find engine <guess>` and no `usage:`; each row maps back to its item (the parser's own commands and `_nearby()`, written with `cliparse.command`), whose name is spelled like the guess or which has the word in its name, path or own sentence. `log` lists the `deploy` read (its sentence has the word); `runs` lists the `runs` read alone. |
| 15 | `test_one_entry_says_its_options_answer_and_example` | `engine/tests/test_help.py` | tests (unit) | `entry_help("get", "/runs/{id}/kept/{seq}")` has `Options:`, `Answer` and `kept`'s example CLI line. The same read asked by a path with its values gives the same text. `entry_help("do", "flow-stop")` has `Fields:` and its example. An unknown path and an unknown action each refuse with `factory find`. `run(["get", "--help"])` alone prints a help naming `get /` and `factory find WORDS`, exit 0; `run(["get"])` and `run(["do"])` with no target refuse naming `--help`, exit 1. |
| 16 | `test_every_commands_help_ends_with_its_example_or_keeps_its_refusal` | `tests/test_clihelp.py` | tests (unit) | For every `COMMANDS` entry, in a fixture repo (`make_project`), with `engine.table_of`, `engine.engine_cli` and `subprocess.run` faked at the module boundary: `cli.main([name, "--help"])` either exits 0 with `Example: <its example>` as its last line, or exits non-zero with no `Example:` line (as `factory dispatch --help` does). |
| 17 | `test_a_command_named_like_a_topic_needs_a_subcommand` | `tests/test_clihelp.py` | tests (unit) | The `COMMANDS` names that are topic ids are exactly `engine`, `fleet`, `ci` and `flows`, so a new collision fails here and has to be decided. Each of them run with no arguments (`command.run([], None)`, the subprocess faked) refuses for a missing subcommand or prints its help, and does nothing else. |
| 18 | `test_every_refusal_answers_its_nearest` | `tests/test_clihelp.py` | tests (unit) | `cost.main(["nope"])` exits 2 with a `factory cost` action row on stderr. `evalselect.main(["--help"], cfg)` exits 0; `evalselect.main(["nope"], cfg)` exits 2 with `factory evals run`. `dispatch_steps.main(["nope"])` exits 2 with the nearest `factory dispatch` row. `machine.cli.main([])` prints its help, exit 0. Each refusal has the `factory find` line and no `usage:`. |
| 19 | `test_table_of_says_why_the_table_is_missing` | `tests/test_clihelp.py` | tests (unit) | With `engine.current_build` and `engine._asked` faked at the subprocess boundary (as `tests/test_apidoc.py` does for `doc show api`): no build gives `(None, "the engine is not installed here …")`; no answer gives `(None, the build's last line)`; `{"error": {"message": m}}` gives `(None, m)`; `{"data": d}` gives `(d, "")`; the values given (`words=…`) reach `_asked`. |
| 20 | `test_claude_md_points_at_a_command_that_exists` | `tests/repo/test_pointer.py` | `[verify] commands` (`unittest discover -s tests/repo`) | This repository's `CLAUDE.md` has a line naming `` `factory find ``, and the word after `factory` is a key of `cli.BY_NAME`. |

Fixtures to reuse:

- `make_project` from `tests/test_flow.py`, for test 7.
- The sample table shape in `tests/test_apidoc.py`: tests 3 and 6 build their own small tables of that shape in
  `tests/test_clihelp.py`, with unique names per test.
- `tests/isolation.py`, imported first.
- `engine.table_of`, faked with `mock.patch.object` at the module boundary (the subprocess to the build).
- `engine.current_build`, `engine._asked`, `engine.engine_cli` and `subprocess.run`, faked the same way for tests 16,
  17 and 19, so no command's `--help` or bare run starts a process.
- The engine tests use the real `api.describe()`, which needs no engine running.

`tests/test_apidoc.py`, `tests/test_engine_install.py`, `tests/repo/test_launcher.py`, `tests/test_inputs.py`,
`tests/test_flowlib.py` and `tests/test_reports.py` pass unchanged:

- the sample table has an entry in both its topics;
- `faild` still answers "did you mean `failed`?" (its one best name, above `SPELLED_LIKE`);
- the host commands' `--help` still names `factory engine upgrade`;
- `factory --help` still starts with `usage: factory`;
- `factory rules nope` still exits 1;
- `factory flows step` still exits 1 on its refusal.

## Looks

The one page code this changes is the Desk's sample server (`engine/engine/desk/preview.py`, which `[look] serve`
runs): only its parser class changes. One look of its design page proves it still starts and serves after the swap.

```toml
[[look]]
id = "preview-serves"
page = "/design"
```

## Implementation Checklist

1. [x] Create `plugins/factory/sfactory/topics.py` as shown.
2. [x] Create `plugins/factory/sfactory/cliparse.py` as shown (`Parser`, `Item`, `words`, `rank`, `spelled`, `nearest`,
   `rows`, `unknown`).
3. [x] Create `plugins/factory/sfactory/clihelp.py` as shown (`Command`, `entries`, `searched`, `overview`, `topic_page`,
   `found`).
4. [x] Modify `engine/engine/factory.py`: add `apidoc`, `clihelp`, `cliparse`, `topics` to its `from sfactory import …`
   line.
5. [x] Modify `engine/engine/api.py`: delete `Topic`, the topic constants and `TOPICS`; import `clihelp as
   factory_clihelp` and `topics as factory_topics` from `engine.factory`; name every entry's topic as
   `factory_topics.X`; give the routes read the `words` option and the `found` and `missing` answer keys; replace
   `describe` as shown.
6. [x] Modify `plugins/factory/sfactory/apidoc.py` as shown (`entry`, `KINDS`, `render` over every topic, one with no
   entry saying so).
7. [x] Modify `plugins/factory/sfactory/engine.py`: the new docstring; `table_of(*values)`, `Host`, `HOST_COMMANDS`,
   `usage`, `own_help`; `_options` reading `HOST_COMMANDS`; the opening of `main` as shown.
8. [x] Modify `plugins/factory/sfactory/cli.py`: the docstring and imports; `_repo_after` and `task`; the runners (their
   descriptions from `BY_NAME[name].says`), `_here`, `COMMANDS`, `BY_NAME`, `main` (the example only after a help
   that ended 0) and `local` as shown. Move today's parser and branch lines into `local` and delete the placeholder
   subparsers and the hand-written usage.
9. [x] Modify `engine/engine/cli.py`: the imports, `GET_SAYS`, `DO_SAYS`, `_nearby`, `entry_help`; `parser()` on
   `cliparse.Parser` with `nearby=_nearby` and the new `get`/`do`; the opening of `run` as shown.
10. [x] Modify `plugins/factory/sfactory/tasks/cli.py`, `plugins/factory/sfactory/taskfiles.py`,
    `plugins/factory/sfactory/merge/cli.py`, `plugins/factory/sfactory/ci/cli.py`,
    `plugins/factory/sfactory/practices.py`, `plugins/factory/sfactory/sdlc.py`, `plugins/factory/sfactory/gate.py`,
    `plugins/factory/sfactory/agent.py`, `plugins/factory/sfactory/lenses.py`, `plugins/factory/sfactory/keptpage.py`,
    `plugins/factory/sfactory/branches/tidy.py`, `plugins/factory/sfactory/look/cli.py`,
    `plugins/factory/sfactory/reports/cli.py`, `engine/engine/worker.py` and `engine/engine/desk/preview.py`: build
    `cliparse.Parser` in place of `argparse.ArgumentParser`, per the swap table.
11. [x] Modify `plugins/factory/sfactory/machine/cli.py` (the parser with help lines, bare `factory machine` printing it)
    and `plugins/factory/sfactory/machine/__init__.py` (the usage block deleted) as shown.
12. [x] Modify `plugins/factory/sfactory/cost.py`: the docstring, `ACTIONS`, and the opening of `main` as shown.
13. [x] Modify `plugins/factory/sfactory/evalselect.py` (`main` on `cliparse.Parser`) and
    `plugins/factory/sfactory/dispatch_steps.py` (`main` answering through `cliparse.unknown`) as shown.
14. [x] Modify `plugins/factory/sfactory/reports/layout.py`: its "did you mean" calls `cliparse.spelled`, as shown.
15. [x] Create `plugins/factory/skills/find/SKILL.md` as shown.
16. [x] Modify the `description:` lines of `plugins/factory/skills/efficiency/SKILL.md` and
    `plugins/factory/skills/upgrade/SKILL.md` as shown.
17. [x] Modify `CLAUDE.md`: add the pointer paragraph after the opening one, and point the "Adding" sentence on how an
    agent learns the API at it, as shown.
18. [x] Modify `docs/designs/platform.md` lines 36 and 53: the topics are `TOPICS` in `plugins/factory/sfactory/topics.py`;
    the `/` read also searches by `words`.
19. [x] Modify `tests/BUILD`: add the two overrides its Files table row names (the one-parser test and the help test).
20. [x] Modify `engine/tests/test_every_entry.py`: topics from `sfactory.topics`, `NO_ENTRY_YET`; tests 10 and 11 as the
    Testing Approach says.
21. [x] Create `engine/tests/test_help.py` with tests 12 to 15.
22. [x] Create `tests/test_clihelp.py` with tests 1 to 7 and 16 to 19.
23. [x] Create `tests/test_one_parser.py` with test 8.
24. [x] Modify `tests/test_sfactory.py`: test 9.
25. [x] Create `tests/repo/test_pointer.py` with test 20.
26. [x] Run the tests named in the Testing Approach and fix what they report. Also run the existing tests the Testing
    Approach says pass unchanged, then `skillcheck . --strict` and mypy over `engine`.

## Acceptance Criteria

- [x] `plugins/factory/sfactory/cli.py` dispatches every top-level command through `COMMANDS`. It has no `if argv[…]`
      chain, no usage docstring and no placeholder subparser. Every entry names a topic of `topics.TOPICS`, a sentence
      and an example (tests 1 and 2).
- [x] `factory` alone prints every topic of `topics.TOPICS`, one line each, with the listed commands in it and the
      `factory find WORDS` line, without asking the engine (test 1). `factory --help` still starts with
      `usage: factory`.
- [x] `factory TOPIC` prints that topic's commands and each of the engine's reads, actions and streams in it, one line
      each, with the command that runs it. Without a build, it prints the commands and why the rest is missing
      (tests 3 and 12).
- [x] `factory COMMAND --help` ends with `Example:` and the command's example, or keeps a non-zero status with no
      example (tests 2 and 16). `factory engine get PATH --help` and `factory engine do NAME --help` print that
      entry's options or fields, its answer and one example. `factory engine get --help` says that `get /` lists every
      read and action (test 15).
- [x] The `/` read's `words` option (`GET /api/v1/?words=…`, `factory engine get / words=…`) finds the `costs` read for
      "cost", the `ruler` read for "time lost" and the `kept` read for "a run's output file" (test 13), and
      `factory find WORDS` prints what it found after the CLI's own topics and commands, each with the command that
      runs it (test 6).
- [x] `factory run`, `factory task list`, `factory engine log` and `factory engine schedules` each answer with nearest
      existing ones and the `factory find` line, exit 2, and never with the usage (tests 4, 5, 9 and 14); so do a wrong
      word to `factory cost`, `factory evals` and `factory dispatch` (test 18).
- [x] The one hidden command, `dispatch`, says why in its `Command.hidden`. `find` still returns it with that reason
      (test 1).
- [x] No module of `plugins/factory/sfactory` or `engine/engine` builds or subclasses an `ArgumentParser` outside
      `cliparse.py`, with no exception (test 8).
- [x] The commands named like a topic are exactly `engine`, `fleet`, `ci` and `flows`, and each needs a subcommand
      (test 17).
- [ ] The Desk's sample server, on `cliparse.Parser`, still starts and serves its design page as before
      (look:preview-serves).
- [x] `engine/engine/api.py` declares no topic. Its entries name topics from `plugins/factory/sfactory/topics.py`, and
      every topic there holds an entry but those of the closed list `NO_ENTRY_YET`, which the API document still
      lists (tests 10 and 11).
- [x] `plugins/factory/skills/find/SKILL.md` is model-invocable. Its description names `factory find WORDS`, and it is
      among what a session of a fixture project loads (test 7). `skillcheck . --strict` passes with it (no SC019).
- [x] `CLAUDE.md` has the pointer line naming `factory find WORDS`, after its opening paragraph, and the command it
      names exists (test 20).

## Open Questions

- [x] Split into sub-tasks? The design touches 37 files, but 16 of them are a one-line class swap held by one check.
      Two slices exist: (a) the table, the levels, `find` and the pointer; (b) the shared parser in every module and
      the engine CLI's nearest. Decided: one task, because the acceptance tests for `factory engine log` and
      `factory task list` need both slices, and (b) without (a)'s `find` would point at a command that does not yet
      exist.
- [ ] The read that empties `NO_ENTRY_YET`: documents as a read of the table, so `docs` holds entries and every face
      shows them (CLAUDE.md rule 12). Recommended: one follow-up task for it, filed once this lands (or folded into an
      open task that adds reads, if one exists); `NO_ENTRY_YET`'s reason then names it. (Found at the review: the
      `rules`, `practices` and `lenses` reads and the `practice-set` action already exist, so they now name `checks`,
      which leaves `NO_ENTRY_YET`.)
- [x] Where the CLI-only commands sit. Decided: two new topics, `checks` (rules, practices, lenses, skillcheck, spec,
      os) and `docs` (doc, page, report, look); `upgrade` goes under `projects` ("how each one is set up"); `find` goes
      under `api`, whose sentence now covers finding your way. The new `checks` id avoids the `rules` command: that
      command runs alone, so it cannot share its name with a topic.
- [ ] Should `find` also search each command's subcommands (e.g. `factory sdlc ruler`)? Recommended: not in this
      task. Each subcommand is one `--help` away from the command `find` prints, and a wrong subcommand already
      answers with its nearest siblings. Searching them would need every module's parser buildable without running
      its command (twenty modules, several that load the repo's settings first), and no stated case needs it.
- [x] Which command is hidden. Decided: only `dispatch` ("only the dispatch flow's own script steps run it, inside a
      run"). The other commands a flow runs (`step`, `flows`) are listed, because a person runs them too.
- [x] Where the pointer lives for every project. Decided: a model-invocable skill description, because the skill
      listing is the plugin's only text that always loads (checked against this session's listing, and
      `plugin.json` declares no other). A SessionStart hook breaks CLAUDE.md rule 5. The listing budget is kept by
      trimming two descriptions' method clauses (efficiency, upgrade), measured to 7932 of 8000 characters at the
      repository root.
- [x] The private argparse hook. Decided: override `_check_value` and read `_choices_actions`. argparse has no public
      hook for a missing subcommand, the factory pins one Python version, and tests 4, 5 and 14 fail if argparse
      changes it.
- [x] A topic that is also a command's name (`engine`, `fleet`, `ci`, `flows`). Decided: the word alone is the topic.
      Each of these four does nothing alone today, and `topics.py` says a new one must need a subcommand.
- [ ] Two tests outside the Files table change with the design's code (found by the build). `engine/tests/test_api.py`
      names `api.TABLE`, which item 5 deletes: it now names `factory_topics.TABLE` (one import, one name).
      `tests/test_evalselect.py`'s `test_its_command_line_needs_run_and_the_command` expected `main` to return 2; on the
      design's `cliparse.Parser` it exits 2 (argparse's status), so it now asserts the exit status 2 of each command
      line, as strictly. Recommended: keep both as done, rows of the Files table in spirit (Action Modify).
- [ ] Test 18's word `nope` has no nearest among `cost`'s actions, `evals run` or the dispatch steps (no name is
      spelled like it, no sentence has it), so the design's code answers it with "Its commands: … --help" and no row.
      Built: test 18 holds both, a misspelled word (`bugdets`, `rn`, `lok`) answering with its nearest row, and
      `nope` answering with the `--help` line; each with the `factory find` line and no usage. Recommended: keep.
- [ ] Two lines the checks ask of the design's code. `repo/test_values_guard.py` takes a cited number only as
      `# source: …`: `EXIT_USAGE` and `SPELLED_LIKE` keep the design's reasons and cite argparse's and difflib's
      documentation in that form. mypy asks two annotations in `engine/engine/cli.py` (`read` in `entry_help`, `p` in
      `parser`). Recommended: keep; neither changes behaviour.
- [ ] Eight changes the review's findings asked of the built code, each beyond the design's letter. (1) The search moved
      to `sfactory/search.py` (Files row 43): the engine's API imported the CLI's help module, and ranking on the CLI's
      command lines made `words=engine` or `words=do` answer the whole table; `cliparse.command` now writes an item's
      command line only when the CLI prints it. (2) The nearest answer stops at the names spelled like the word only
      when one is the word itself (as `search.words` compares); otherwise the items with the word in their name, path or
      sentence (never through their options), then the names spelled like it, each once. (3) A
      command named like a topic lists as `factory NAME --help`, since the word alone opens the topic. (4) `Command`
      gains `no_repo` (why a command acts on no one repo): `factory --repo X NAME` refuses such a command instead of
      dropping the repo, `branches` and `cost` take the repo given first, and level 1 says which refuse it. (5)
      `factory help` is level 1, and `factory dispatch` with no word or `--help` lists its two commands. (6)
      `engine._run` flushes stdout and stderr before a child, so `factory engine --help` keeps its order in a pipe.
      (7) The shipped action (Files row 44) runs a factory command line in the repo at `path` instead of handing it
      `--repo`, which (4) makes a command that acts on no one repo refuse: `run: rules engineering` works as before,
      held by `tests/test_clihelp.py`'s `TheAction`. (8) The design's prose names the search where it now lives
      (`search.searched`, `search.rank`, `search.entries`, `search.Item`, `cliparse.command(item)`); the code examples
      above keep their pre-review shape, which row 43 and this list supersede.
      Recommended: keep all eight; each is held by a test in `tests/test_clihelp.py` or `engine/tests/test_help.py`.
- [ ] `TheAction` in (7) reads `action.yml`, which no import brings into its Pants sandbox. So Files row 41's override
      for `test_clihelp.py` also names `//:github` (the group that holds `action.yml`, as `test_ci.py` names it), and a
      change to the action runs that test. Recommended: keep.
- [ ] The person's change at the merge: a plain question lost its answer to the common words. `cost of a run`
      answered the flow reads and not `costs`, because the count of asked words decided first and `a` and `of` counted
      like `cost`. `crashes` met nothing, and `fail`/`failed`/`failure` did not meet. Built: (1) `search.rank` lets
      the rarest asked word decide (Technical Design, "Search and the nearest answer"): items are compared word by word
      from the rarest, words of one weight as one step, and every item with the rarest word shows (what shows is now
      the last entry's (b)). There is no stop-word list, no count and no tuned number. The review of that change found the first rule (an item shows
      when it lacks less weight than the heaviest word weighs) still let enough common words cut the rare one
      (`where is the addendum for this kind of project` lost `practices`), and the first rule of endings merged words
      (`note` and `not`) with lengths of its own; both were replaced as above. (2) `search.words` gives each word one
      form by the Snowball English stemmer's steps 1a, 1b, 1c and 5, and a missing word is reported as it was asked.
      (3) The `costs` read's and the `cost` command's sentences add "what agent usage cost" beside "agent
      spend": it is true of both. (4) Test 13 also asks plain questions over the real table, and test 6 proves the
      rule on sample items. The code examples above keep the earlier rule; this entry and the Technical Design
      supersede them. Recommended: keep.
- [ ] Two answers of the search, found by the build over the real table (109 entries). (a) `failure` does not
      find what `fail` finds. It is a derivation, which the Snowball stemmer's steps 1 and 5 leave (its steps 2 to 4
      have no `-ure` either), and a rule of its own (the first build's `ur`) also made `secure` into `sec`. The ask
      names plurals, `-ed` and `-ing`, and `failed`, `failing` and `fails` all meet `fail`. Recommended: keep.
      (b) What shows. The first fix of the merge showed only the items with the rarest asked word. A word rare in the
      table is not always the one a question is about, so that rule lost the answer to the commonest shape of a plain
      question. `how do I stop a run` answered only `tasks-settings` and `support` (`do` is in 2 entries, `stop` in 8).
      `how do I change a setting` answered the same two. `show me the runs that failed today` answered only `costs`
      (`today` is in 1). `how do i see what a step cost` lost `costs`, and `why did a run fail` lost `causes`. An entry
      cannot gain `do` or `today` where they are not true, so that rule could not be fixed by wording. The choice:
      (1) the strict rule, the rarest word alone; (2) keep also each entry that holds every other asked word some entry
      has; (3) cut an item only when another beats it on every asked word: it has each word this one has, in a place
      as strong (name or path, own sentence, options), and a rarer word this one lacks. Built: (3), the review's
      recommendation. It is taken from the words and the items alone, with no stop-word list, count or tuned number,
      and the order is unchanged (word by word from the rarest). (2) needs a count of words left out. Over the real
      table with (3): `how do I stop a run` has `flow-stop`, `flow-pause`, `runs` and `trust-stop`, after
      `tasks-settings` and `support`. `how do i see what a step cost` and `what did the agent spend on each step of
      the flow` have `costs`. `why did a run fail` and `... failed today` have `causes` and `stuck-runs`. `cost of a
      run` keeps `costs`, and `addendum` keeps `practices`. What it costs: answers are longer. `how do I stop a run` has
      16 entries, `usage time` 18 (`costs` first), and the addendum question 44 (`practice-set` and `practices` first).
      `how do I change a setting` has `production-settings`, `endings-set`, `tasks-settings` and `flow-change`, not
      `settings-set`: `production-settings` has each word `settings-set` has and the rarer `how`. The rare filler
      still ranks first (`support` for `how do I ...`), since the order cannot tell it from a word that matters.
      Recommended: keep (3). Test 6 holds it on sample items, and test 13 holds the questions above over the real
      table.
