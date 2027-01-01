# Review: #928 — The CLI's help opens in three levels generated from what is declared, finds a command by words, and answers a wrong command with the nearest ones

**Design:** [design.md](design.md)

## What This Does

An agent can find any command, read or action from the CLI alone. The help can no longer drift from the commands,
because it is drawn from the same declaration the dispatch uses.

- The CLI's commands are declared once, in one table, each with its topic, a sentence and an example. Today eight
  commands, `engine` and `cost` among them, are missing from `factory --help`. After this change a command cannot
  run without being listed.
- The help has three levels:
  - `factory` alone lists the topics.
  - `factory runs` (or any topic) lists its commands and the engine's reads and actions in it.
  - `--help` on one command shows its options and an example. `factory engine get PATH --help` does the same for one
    read.
- `factory find time lost` searches everything by words and prints each match with the command that runs it. It puts
  the ruler read first, the costs read first for "cost", and it finds the kept-file read for "a run's output file".
- A wrong command gets the nearest real ones and the `find` line instead of a usage dump. For example,
  `factory task list` points at `factory task board`, and `factory engine log` points at the reads about logs. This
  works at every depth, because every command uses one shared parser.
- A one-line pointer to `factory find` reaches every session of every project: it is a skill description in the
  factory plugin, because that listing is the one thing a session always sees. Solo's `CLAUDE.md` gets the same line.

## New Files, Modified Files, Deleted Files and Totals

## New Files

- `plugins/factory/sfactory/topics.py`
  The areas of the system, declared once: `Topic` and `TOPICS`. It holds the twelve topics moved from `engine/engine/api.py` and two new ones for what only the CLI has: `checks` (rules, practices, reviewers, lints) and `docs` (documents and pages). Both the engine's table and the CLI's commands name a topic from it.
- `plugins/factory/sfactory/cliparse.py`
  The one parser class every `factory` command builds (`Parser`). It also matches asked words to what exists: `Item`, `words`, `rank`, `nearest`, `unknown` and `rows`. A subcommand that does not exist answers with its nearest siblings and the `factory find` line on stderr, exit 2, and never with the whole usage.
- `plugins/factory/sfactory/clihelp.py`
  The help and the search, drawn from the declarations. `Command` is the shape of one entry of the table. `overview` is level 1, `topic_page` level 2, `entries` turns the engine's table into items, and `found` is `factory find`.
- `plugins/factory/skills/find/SKILL.md`
  The pointer every session loads: a model-invocable skill whose description says to start at `factory find WORDS` for any fact about the system. Its description sits in every session's skill listing, in every project that loads the plugin.
- `engine/tests/test_help.py`
  Tests against the real table: every read and action is listed under its topic at level 2; `find` answers "cost", "time lost" and "a run's output file"; `factory engine log` and `factory engine schedules` answer with the nearest; `get PATH --help` and `do NAME --help` say one entry.
- `tests/test_clihelp.py`
  The table, the levels, the search and the nearest answer, on the real commands and a sample table. Also: the pointer is among what a session of a fixture project loads, and it names a command that exists.
- `tests/test_one_parser.py`
  No module of `sfactory` or `engine/engine` builds an `argparse.ArgumentParser` but `cliparse.py`. The one exception is the Desk's sample server (`engine/engine/desk/preview.py`), started by hand with `python -m` and never a command of the CLI, and it is named there with that reason. A second parser class fails here, by file and line.

## Modified Files

- `plugins/factory/sfactory/cli.py`
  The dispatch becomes one table, `COMMANDS`, plus `BY_NAME`, in place of the `if` chain, the hand-written usage docstring and the placeholder subparsers. `main` answers `factory` alone (level 1) and `factory TOPIC` (level 2). It adds the example after `--help`, and answers an unknown command with the nearest ones. Three further changes: the new `find` command; `rules`, `notify` and `flows` parsed by `cliparse.Parser`; and the commands this module parses itself move into `local`.
- `plugins/factory/sfactory/apidoc.py`
  `entry(item, kind)`: one read, action or stream as the document says it. `render` builds the whole document from it, and `factory engine get PATH --help` prints it. A topic with no entry of the table (a CLI-only topic) is left out of the document.
- `plugins/factory/sfactory/engine.py`
  `HOST_COMMANDS` now declares each host command's sentence and options (`Host`), and `_options` reads them from there. `usage()` and `own_help()` generate `factory engine --help`: the host commands, then the engine CLI's own parser help. The hand-written usage block leaves the docstring. New `table_of()` returns the engine's whole table for help and search, or why it is not there, without stopping the command.
- `engine/engine/api.py`
  `Topic`, the topic constants and `TOPICS` leave this file. Every entry names `factory_topics.<TOPIC>` from `sfactory/topics.py`, the one list. `describe` and the routes read list its topics.
- `engine/engine/factory.py`
  Loads `apidoc`, `clihelp`, `cliparse` and `topics` from `sfactory` for the engine's modules.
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
  Solo's pointer: one line after the opening paragraph saying that any fact about the system starts at `factory find WORDS`, before its files or stores.
- `engine/tests/test_every_entry.py`
  Topics come from `sfactory/topics.py`. Every topic has an entry of the table or a command of the CLI. The API document's headings are the topics that have an entry.
- `tests/test_sfactory.py`
  `factory run` is gone: it now answers with the nearest (the `runs` topic) and the `find` line, exit 2, where it used to exit through argparse's usage.

Totals: 7 new, 30 modified, 0 deleted

## Key Decisions

- Why move the list of topics out of the engine? The CLI cannot import the engine (it needs Temporal). Moving the
  list into the plugin's standard-library code lets both sides read one list. Two new topics, `checks` and `docs`,
  hold the ten commands no engine topic covers.
- Why a skill for the pointer, not a session-start hook? A hook that always prints would break the rule that hooks
  stay silent when healthy. The skill listing is always loaded. To keep it under its 8000-character budget, the
  method sentence of two long skill descriptions (efficiency, upgrade) is shortened.
- Why not split it? About half of the 37 files change by one line (they switch to the shared parser). The tests for
  `factory engine log` and `factory task list` need that switch and the new `find` together.

## Open Questions

- Should `find` also search each command's subcommands (e.g. `factory sdlc ruler`)? Recommended: not now. Each one is
  one `--help` away from what `find` prints, and a wrong subcommand already gets its nearest siblings. Searching them
  would mean reworking twenty modules so their parsers can be built without running them.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
