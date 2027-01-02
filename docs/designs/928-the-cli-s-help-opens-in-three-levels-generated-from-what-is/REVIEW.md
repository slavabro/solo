# Review: #928 — The CLI's help opens in three levels generated from what is declared, finds a command by words, and answers a wrong command with the nearest ones

**Design:** [design.md](design.md)

## What This Does

An agent can find any command, read or action from the CLI alone. The help can no longer drift from the commands,
because it is drawn from the same declaration the dispatch uses.

- The CLI's commands are declared once, in one table, each with its topic, a sentence and an example. Today eight
  commands, `engine` and `cost` among them, are missing from `factory --help`. After this change a command cannot
  run without being listed. Each sentence says what the command is for. Its subcommands stay in its own help, so the
  sentence cannot go stale when one is added.
- The help has three levels:
  - `factory` alone lists the topics, and never waits on the engine.
  - `factory runs` (or any topic) lists its commands and the engine's reads and actions in it.
  - `--help` on one command shows its options and an example. `factory engine get PATH --help` does the same for one
    read.
- Search by words is part of the engine's own table, so the API and the Desk can search it as the CLI does: the
  project's rules say no face may have a capability the others lack. `factory find time lost` asks the table, adds the CLI's own
  topics and commands, and prints each match with the command that runs it. It finds the ruler read for "time lost",
  the costs read for "cost" and the kept-file read for "a run's output file".
- A wrong command gets the nearest real ones and the `find` line instead of a usage dump. For example,
  `factory task list` points at `factory task board`, and `factory engine log` points at the reads about logs. This
  works at every depth, because every command uses one shared parser, with no exception. The same "spelled like"
  matcher also serves the report templates' "did you mean", so the factory has only one.
- A one-line pointer to `factory find` reaches every session of every project: it is a skill description in the
  factory plugin, because that listing is the one thing a session always sees. Solo's `CLAUDE.md` gets the same line,
  and its older sentence on how to learn the API now points at it.

## New Files, Modified Files, Deleted Files and Totals

## New Files

- `plugins/factory/sfactory/topics.py`
  The areas of the system, declared once: `Topic` and `TOPICS`. It holds the twelve topics moved from `engine/engine/api.py` and two new ones: `checks` (rules, practices, reviewers, lints; it also holds the engine's `rules`, `practices` and `lenses` reads and the `practice-set` action) and `docs` (documents and pages, which only the CLI has). Both the engine's table and the CLI's commands name a topic from it.
- `plugins/factory/sfactory/cliparse.py`
  The one parser class every `factory` command builds (`Parser`), and the CLI's spelling of what the search finds: `command`, `spelled`, `nearest`, `unknown` and `rows`. The nearest answer is the name that is the word when there is one; otherwise the entries with the word in their name, path or sentence, then the names spelled like it. A subcommand that does not exist answers with its nearest siblings and the `factory find` line on stderr, exit 2, and never with the whole usage. `spelled` is the factory's one "a name spelled like this one" matcher.
- `plugins/factory/sfactory/clihelp.py`
  The help and the search, drawn from the declarations. `Command` is the shape of one entry of the table. `overview` is level 1, `topic_page` level 2, and `found` is `factory find`: the CLI's topics and commands ranked here, then the entries the read found.
- `plugins/factory/sfactory/search.py`
  The one search, of no face: `Item`, `words`, `rank`, `entries` (the engine's table as items) and `searched` (the `/` read's `words` answer, which the engine calls). The API, the Desk, `factory find` and the nearest answer all rank by it.
- `plugins/factory/skills/find/SKILL.md`
  The pointer every session loads: a model-invocable skill whose description says to start at `factory find WORDS` for any fact about the system. Its description sits in every session's skill listing, in every project that loads the plugin.
- `engine/tests/test_help.py`
  Tests against the real table: every read and action is listed under its topic at level 2; the `/` read's `words` finds "cost", "time lost" and "a run's output file", and a plain question ("cost of a run", "why did a run fail", "outputs of a step", a word's other forms) finds what it asks for (membership, not order); `factory engine log` and `factory engine schedules` answer with the nearest; `get PATH --help` and `do NAME --help` say one entry, and `get --help`, `do --help` and a `get`/`do` with no target say theirs.
- `tests/test_clihelp.py`
  The table, the levels, the search and the nearest answer, on the real commands and a sample table; every command's `--help`; a topic-named command needs a subcommand; every refusal's nearest answer; `engine.table_of`'s whys. Also: the pointer is among what a session of a fixture project loads, and it names a command that exists.
- `tests/test_one_parser.py`
  No module of `sfactory` or `engine/engine` builds an `ArgumentParser`, by any imported name, or defines a class on it, but `cliparse.py`. There is no exception. A second parser class fails here, by file and line.
- `tests/repo/test_pointer.py`
  Reads this repository's own `CLAUDE.md`, so it lives in `tests/repo/` with the tests whose subject is the repository: its pointer names `factory find`, a key of `cli.BY_NAME`. It reads no settings, so it is not one of `SELF_CHECKS` (whose own test requires each listed module to read them).

## Modified Files

- `plugins/factory/sfactory/cli.py`
  The dispatch becomes one table, `COMMANDS`, plus `BY_NAME`, in place of the `if` chain, the hand-written usage docstring and the placeholder subparsers. `main` answers `factory` alone (level 1) and `factory TOPIC` (level 2). It adds the example after `--help`, and answers an unknown command with the nearest ones. Three further changes: the new `find` command; `rules`, `notify` and `flows` parsed by `cliparse.Parser`; and the commands this module parses itself move into `local`.
- `plugins/factory/sfactory/apidoc.py`
  `entry(item, kind)`: one read, action or stream as the document says it. `render` builds the whole document from it, and `factory engine get PATH --help` prints it. Every topic is in the document; one with no entry of the table yet (`docs`) says so and names `factory TOPIC` for its commands.
- `plugins/factory/sfactory/engine.py`
  `HOST_COMMANDS` now declares each host command's sentence and options (`Host`), and `_options` reads them from there. `usage()` and `own_help()` generate `factory engine --help`: the host commands, then the engine CLI's own parser help. The hand-written usage block leaves the docstring. New `table_of(*values)` asks the `/` read (whole, or with `words=…` for `find`) and returns its answer, or why it is not there, without stopping the command.
- `action.yml`
  A `run:` that is a factory command line runs in the repo at `path`, without a leading `--repo`, so the commands that act on no one repo (`rules`, `page`, `find`) keep working in a project's CI.
- `engine/engine/api.py`
  `Topic`, the topic constants and `TOPICS` leave this file. Every entry names `factory_topics.<TOPIC>` from `sfactory/topics.py`, the one list. `describe` and the routes read list its topics. The routes read (`/`) gains the option `words`: the entries the words find, by what they weigh, best first (`search.searched`, in `sfactory/search.py`), with the answer keys `found` and `missing`. So `GET /api/v1/?words=…`, the Desk and `factory find` search the table by one code.
- `engine/engine/factory.py`
  Loads `apidoc`, `cliparse`, `search` and `topics` from `sfactory` for the engine's modules.
- `engine/engine/cli.py`
  The engine CLI's parser becomes `cliparse.Parser` with `nearby`: the host commands and every entry of the table. So `factory engine log` answers with the reads whose sentence has the word. `get` and `do` say in their own help that `get /` lists everything and that `factory find` searches it. `get PATH --help` and `do NAME --help` print that one entry (`entry_help`).
- `engine/engine/worker.py`
  Its parser is `cliparse.Parser` (the one parser class).
- `plugins/factory/sfactory/tasks/cli.py`
  Its parser is `cliparse.Parser`: `factory task list` answers `factory task board` (its help says "board, list or plan") and the `find` line.
- `plugins/factory/sfactory/taskfiles.py`
  Its parser is `cliparse.Parser`.
- `plugins/factory/sfactory/merge/cli.py`
  Its parser is `cliparse.Parser`.
- `plugins/factory/sfactory/ci/cli.py`
  Its parser is `cliparse.Parser`.
- `plugins/factory/sfactory/practices.py`
  Its parser is `cliparse.Parser`.
- `plugins/factory/sfactory/sdlc.py`
  Its parser is `cliparse.Parser`.
- `plugins/factory/sfactory/machine/cli.py`
  Its parser is `cliparse.Parser`. `--help` prints the parser's own help instead of the package docstring, and each subcommand carries its help line. `factory machine` alone prints that help.
- `plugins/factory/sfactory/machine/__init__.py`
  The usage block leaves the docstring, because the parser's help lines now own it. The prose about parts and order stays.
- `plugins/factory/sfactory/gate.py`
  Its parser is `cliparse.Parser`.
- `plugins/factory/sfactory/agent.py`
  Its parser is `cliparse.Parser`.
- `plugins/factory/sfactory/lenses.py`
  Its parser is `cliparse.Parser`.
- `plugins/factory/sfactory/keptpage.py`
  Its parser is `cliparse.Parser`.
- `plugins/factory/sfactory/branches/tidy.py`
  Its parser is `cliparse.Parser`.
- `plugins/factory/sfactory/cost.py`
  Declares its actions with their sentences (`ACTIONS`), taken from its usage docstring, which loses that block. `--help` lists them. A first word that is neither an action nor an option answers with the nearest action, instead of the report's "unrecognized arguments". The parser is `cliparse.Parser`.
- `plugins/factory/sfactory/look/cli.py`
  Its parser is `cliparse.Parser`.
- `plugins/factory/sfactory/reports/cli.py`
  Its parser is `cliparse.Parser`.
- `plugins/factory/sfactory/evalselect.py`
  `factory evals run -- CMD` is parsed by `cliparse.Parser`. `--help` answers with exit 0, and an unknown word answers with the nearest.
- `plugins/factory/sfactory/dispatch_steps.py`
  A word that is neither `look` nor `start` answers with the nearest through `cliparse.unknown`.
- `plugins/factory/skills/efficiency/SKILL.md`
  The description loses its method clause (what it scans and samples) and keeps what it does and when. This frees listing budget for the pointer, because skillcheck SC019 holds all model-invocable descriptions to 8000 characters.
- `plugins/factory/skills/upgrade/SKILL.md`
  The description loses its method clause, for the same listing budget.
- `CLAUDE.md`
  Solo's pointer: one line after the opening paragraph saying that any fact about the system starts at `factory find WORDS`, before its files or stores. The "Adding" sentence on how an agent learns the API points at that line instead of naming its own entry points, so the file says it once.
- `engine/tests/test_every_entry.py`
  Topics come from `sfactory/topics.py`. Every topic holds an entry of the table, but those of the closed list `NO_ENTRY_YET` (only `docs`), each with its reason; the list may only shrink. The API document lists every topic, and says of each in that list that it has no entry yet.
- `tests/test_sfactory.py`
  `factory run` is gone: it now answers with the nearest (the `runs` topic) and the `find` line, exit 2, where it used to exit through argparse's usage.
- `engine/engine/desk/preview.py`
  Its parser is `cliparse.Parser` (it already imports from `engine.factory`), so the one-parser check has no exception.
- `plugins/factory/sfactory/reports/layout.py`
  Its "did you mean" over state and stage names calls `cliparse.spelled`, the one spelling matcher, in place of its own `difflib.get_close_matches(…, n=1, cutoff=0.6)`.
- `docs/designs/platform.md`
  Lines 36 and 53: the topics are `TOPICS` in `plugins/factory/sfactory/topics.py`, which the table names; the `/` read also searches by `words`.
- `tests/BUILD`
  Overrides: `"test_one_parser.py": {"dependencies": [PLUGIN, ENGINE]}` (it scans both folders, as `test_one_reader.py` does), and `"test_clihelp.py": {"dependencies": [PLUGIN, ENGINE]}` (it reads the plugin's skills, as `test_skillcheck.py` does).

Totals: 8 new, 34 modified, 0 deleted

## Key Decisions

- Why make search a read of the engine's table instead of code in the CLI? If only the CLI could search, the API and
  the Desk would lack a capability, and the project's rules forbid that. The CLI ranks only what it alone declares
  (its topics and commands) and shows the table's own answer for the rest.
- Why two new topics, `checks` and `docs`? Ten commands (rules, practices, reviewers, documents, pages) fit no
  engine topic, and putting them under unrelated topics would hide them. `checks` also holds the engine's `rules`,
  `practices` and `lenses` reads and the `practice-set` action. `docs` has no engine read yet: it is a named gap that
  may only shrink (`NO_ENTRY_YET`, with its reason), and the API document shows it rather than hiding it.
- Why a skill for the pointer, not a session-start hook? A hook that always prints would break the rule that hooks
  stay silent when healthy. The skill listing is always loaded. To keep it under its 8000-character budget, the
  method sentence of two long skill descriptions (efficiency, upgrade) is shortened.

## Open Questions

- Should `find` also search each command's subcommands (e.g. `factory sdlc ruler`)? Recommended: not now. Each one is
  one `--help` away from what `find` prints, and a wrong subcommand already gets its nearest siblings. Searching them
  would mean reworking twenty modules so their parsers can be built without running them.
- Who adds the engine reads for rules, practices, reviewers and documents, so the two new topics stop being a gap?
  Recommended: one follow-up task for those four reads, filed once this lands, or folded into an open task that adds
  reads if one exists. This task only names the gap.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
