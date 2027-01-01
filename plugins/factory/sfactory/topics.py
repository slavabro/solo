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
