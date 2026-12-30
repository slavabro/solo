"""The adapters that give an Ending, one per kind of source, and the loader of the catalogue. Each takes the typed fact
its caller holds where the ending happens; none reads words to find a kind. Redaction and the bound are applied here,
once, as `Quote.of` takes them. No module but this one and `endings.py` constructs an Ending (tests/test_one_reader.py)."""

from __future__ import annotations

import logging
import tomllib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import cache, lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import agentresult, causes, endings, excerpt

if TYPE_CHECKING:  # the project's settings are loaded where a function reads them, never by importing this module:
    from . import config  # the run log imports it, and the session hook reads the run log (hook rule: stay cheap)

HERE = Path(__file__).with_name("endings.toml")
PROJECT_FILE = "endings.toml"  # in the project's SDLC folder (`[sdlc] dir`)
HOME = str(Path.home())
THE_RUN = "The run"  # where a record names a step and none is at fault: the run itself
LOGGED = "factory engine: "  # how the engine heads what it writes in a run's log (activities/agent.py)
log = logging.getLogger(__name__)


def project_file(root: Path) -> Path | None:
    """Where a project keeps its own kinds: its SDLC folder, as its config names it; None when it has no config."""
    cfg = _config(root)
    return root / cfg.sdlc.dir / PROJECT_FILE if cfg is not None else None


def home(project: str, root: str) -> Path:
    """Where a run's project keeps its own words (its catalogue, its `[logs] excerpt_lines`): the project's checkout,
    never a run's worktree, which goes when the run ends. The main checkout of the run's `root` while that is there,
    else the engine's registered checkout of `project` (engine.checkout_of), else `root` as it was."""
    return _home(project, root)


@lru_cache(maxsize=256)  # a page of runs asks once each: where a checkout is does not move under a run
def _home(project: str, root: str) -> Path:
    from . import config, engine

    path = Path(root)
    if root and path.is_dir():
        return config.main_checkout(path) or path
    try:
        return engine.checkout_of(project, path)
    except LookupError:
        return path


def _config(root: Path) -> config.Config | None:
    """The project's config, read once per change of its file; None for a root that is no checkout (a run refused at
    its start, a worktree already removed)."""
    if not str(root) or str(root) == "." or not root.is_dir():
        return None
    from . import config

    own = root / config.CONFIG_NAME
    try:
        return _config_at(root.resolve(), own.stat().st_mtime_ns if own.is_file() else 0)
    except (config.ConfigError, OSError, ValueError):
        return None


@lru_cache(maxsize=64)  # a few projects' checkouts at a time
def _config_at(root: Path, _stamp: int) -> config.Config:
    from . import config

    return config.load(root)


@cache
def _factory() -> dict[str, Any]:
    return tomllib.loads(HERE.read_text())


@lru_cache(maxsize=64)
def _table(path: Path, _stamp: int) -> dict[str, Any]:
    return tomllib.loads(path.read_text())


@cache
def _factory_catalogue() -> endings.Catalogue:
    return endings.Catalogue([_factory()])


@lru_cache(maxsize=64)  # built once per change of the project's file: a page of runs asks for it once a row
def _catalogue_with(path: Path, stamp: int) -> endings.Catalogue:
    return endings.Catalogue([_factory(), _table(path, stamp)])


def catalogue(root: Path, strict: bool = False) -> endings.Catalogue:
    """The factory's catalogue with the project's beside it. A project file that does not load is `factory sdlc
    check`'s to name (`strict`); every other reader says so once in the log and tells with the factory's table."""
    own = project_file(root)
    if own is None or not own.is_file():
        return _factory_catalogue()
    try:
        return _catalogue_with(own, own.stat().st_mtime_ns)
    except (endings.CatalogueError, tomllib.TOMLDecodeError, KeyError, TypeError, ValueError, OSError) as e:
        if strict:
            raise endings.CatalogueError(f"{own}: {e}") from e
        _broken_once(str(own), str(e))
        return _factory_catalogue()


def own_kinds(root: Path) -> frozenset[str]:
    """The ids of the kinds the project's own file declares (its own kinds and its rewordings of the factory's), read
    by the same loader as `catalogue`; none when it has no file or one that does not load."""
    own = project_file(root)
    if own is None or not own.is_file():
        return frozenset()
    try:
        return frozenset(str(raw["id"]) for raw in _table(own, own.stat().st_mtime_ns).get("kind", ()))
    except (tomllib.TOMLDecodeError, KeyError, TypeError, OSError):
        return frozenset()


def check(text: str) -> endings.Catalogue:
    """The catalogue a project's file would make, beside the factory's: `CatalogueError` with what is wrong (the
    `endings` settings kind checks a change with it before it is saved)."""
    try:
        return endings.Catalogue([_factory(), tomllib.loads(text)])
    except (tomllib.TOMLDecodeError, KeyError, TypeError, ValueError) as e:
        raise endings.CatalogueError(str(e)) from e


@cache
def _broken_once(where: str, why: str) -> None:
    log.warning("%s cannot be used (%s): endings are told with the factory's catalogue alone", where, why)


ENTRY_FIELDS = ("says", "says_without", "sample", "sample_said", "source", "classes", "names", "optional", "times",
                "tone", "quotes")  # what a catalogue entry declares besides its id (endings.Entry)


def entry_fields(entry: endings.Entry) -> dict[str, str]:
    """An entry's fields as a face writes them (settingskinds.endings_text reads the same): lists space-separated,
    `quotes` yes or no, `sample` as `name=value; name=value`."""
    return {"says": entry.says, "says_without": entry.says_without, "sample_said": entry.sample_said,
            "sample": "; ".join(f"{k}={v}" for k, v in entry.sample.items()), "source": entry.source,
            "classes": " ".join(entry.classes), "names": " ".join(entry.names), "optional": " ".join(entry.optional),
            "times": " ".join(entry.times), "tone": entry.tone, "quotes": "yes" if entry.quotes else "no"}


def factory_fields(kind: str) -> dict[str, str]:
    """The factory's own fields of a kind as a face writes them; none for a kind the factory does not hold."""
    entry = endings.Catalogue([_factory()]).entries.get(kind)
    return entry_fields(entry) if entry is not None else {}


def sample(cat: endings.Catalogue, entry: endings.Entry) -> endings.Ending:
    """The record an entry's sample stands for: what `/design`, the `endings` read and a settings change's preview
    tell, so every sentence the system can say is read on one page."""
    _, link = cat.source.get(entry.source, ("", ""))
    return endings.Ending(entry.id, entry.classes[0] if entry.classes else "", dict(entry.sample),
                          endings.Quote(entry.sample_said, entry.source) if entry.sample_said else None,
                          f"{entry.source}-output.txt" if link else "")


def shorten_to(lines: int, name: str) -> Callable[[str], str]:
    """The bound of a quote: the project's `[logs] excerpt_lines`, as the logs are cut; `name` is where the whole is."""
    return lambda text: excerpt.excerpt(text, lines, _name(name))


def excerpt_lines(root: Path) -> int:
    """The project's `[logs] excerpt_lines`: the bound of every quote; the config's own when it has none to read."""
    from . import config

    cfg = _config(root)
    return cfg.logs.excerpt_lines if cfg is not None else config.Logs().excerpt_lines


def quoting(root: Path) -> tuple[Callable[[str], str], str]:
    """How a quote is bounded and tidied for this project: (its shorten, the home folder written `~`)."""
    return shorten_to(excerpt_lines(root), ""), HOME


def cause_line_of(kept: str) -> str:
    """The line of a command's kept output that names why it failed (excerpt.cause_line), without the `$ command`
    line the factory heads a kept output with: the command is never the words."""
    return excerpt.cause_line(excerpt.failure_lines(_without_command(kept)))


def output_words(kept: str) -> str:
    """A command's own words for why it failed: the line that names it first (`cause_line_of`, what a face shows
    unfolded), then what it printed, which the quote's bound cuts (`shorten_to`) and a face folds."""
    head, body = cause_line_of(kept), _without_command(kept).strip("\n")
    return f"{head}\n{body}" if body and body.strip() != head else head


def _without_command(kept: str) -> str:
    return kept.partition("\n")[2] if kept.startswith("$ ") else kept


def compose(parts: Iterable[endings.Ending | None], **names: str) -> endings.Ending | None:
    """One end told as one record: the first part (by the precedence its caller gives: the one that decides the
    class), the others as its `also`, and names that ride along (the session it ran in, shown folded); None when no
    part is given."""
    given = [p for p in parts if p is not None]
    if not given:
        return None
    first, rest = given[0], [endings.Ending(a.kind, a.cls, a.names, a.said, a.evidence) for a in given[1:]]
    extra = {k: v for k, v in names.items() if v}
    return endings.Ending(first.kind, first.cls, {**first.names, **extra}, first.said, first.evidence,
                          (*first.also, *rest))


def renamed(e: endings.Ending, **names: str) -> endings.Ending:
    """The same record with these names said as a person reads them (a step's id given by the engine becomes the
    name its flow gives it)."""
    return endings.Ending(e.kind, e.cls, {**e.names, **{k: v for k, v in names.items() if k in e.names and v}}, e.said,
                          e.evidence, e.also)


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
        if e.kind in ("agent.refused", "agent.changed_rules"):  # the client's report, as the engine wrote it in the log
            said = next((line.removeprefix(LOGGED) for line in reversed(kept.splitlines()) if line.startswith(LOGGED)), "")
            return endings.Quote.of(said, "client", shorten_to(lines, e.evidence), HOME)
        result = agentresult.read(e.names.get("format", "text"), kept)  # the client's own format, as the activity read it
        return endings.Quote.of(result.last_words or result.stated, "agent", shorten_to(lines, e.evidence), HOME)


@dataclass(frozen=True)
class ScriptFact:
    step: str
    word: str  # the outcome word its block reports
    cls: str
    lines: int
    line: str = ""  # its own words (output_words: the line that names why first, then what it printed)
    evidence: str = ""


class ScriptSource:
    id = "script"
    kinds = ("script.reported",)

    def ending(self, fact: ScriptFact) -> endings.Ending:
        said = endings.Quote.of(fact.line, "command", shorten_to(fact.lines, fact.evidence), HOME)
        return endings.Ending("script.reported", fact.cls, {"step": fact.step, "word": fact.word}, said, _name(fact.evidence))

    def requote(self, e: endings.Ending, kept: str, lines: int) -> endings.Quote | None:
        return endings.Quote.of(output_words(kept), "command", shorten_to(lines, e.evidence), HOME)


@dataclass(frozen=True)
class CheckFact:
    step: str
    check: str  # the action's declared name, "" when it has none: never the step's name, never the command
    code: int
    cls: str
    lines: int
    line: str = ""  # its own words (output_words), or the check's `why`
    how: str = ""  # "" (the exit picks the kind) | cost_cap
    evidence: str = ""


class CheckSource:
    id = "check"
    kinds = ("check.failed", "check.timed_out", "check.stopped", "check.unavailable", "check.cost_cap")

    def ending(self, fact: CheckFact) -> endings.Ending:
        kind = (f"check.{fact.how}" if fact.how else "check.timed_out" if fact.code == causes.TIMED_OUT
                else "check.stopped" if causes.stopped(fact.code) else "check.unavailable" if fact.code == causes.TEMPFAIL
                else "check.failed")
        said = endings.Quote.of(fact.line, "command", shorten_to(fact.lines, fact.evidence), HOME)
        names = {"step": fact.step, **({"check": fact.check} if fact.check else {})}
        return endings.Ending(kind, causes.BUDGET if fact.how else fact.cls, names, said, _name(fact.evidence))

    def requote(self, e: endings.Ending, kept: str, lines: int) -> endings.Quote | None:
        return endings.Quote.of(output_words(kept), "command", shorten_to(lines, e.evidence), HOME)


@dataclass(frozen=True)
class StepFact:
    step: str
    how: str  # one of StepSource.HOWS: a place that ends a step badly for a reason the code knows names its own kind
    cls: str
    lines: int
    files: str = ""
    said: str = ""  # the words of what refused it (the setup's output, git's, the factory's own)
    evidence: str = ""
    where: str = ""  # `missing_file`: each file with the kind of place it was looked for in (flow.not_made)

    def __post_init__(self) -> None:
        if self.how not in StepSource.HOWS:  # a new place gets its own kind first, never the fallback
            raise ValueError(f"no step kind `step.{self.how}`: add it to endings.toml and StepSource.HOWS")


class StepSource:
    id = "step"
    HOWS = ("missing_file", "unprepared", "no_worktree", "not_ready", "not_caught_up", "moved_head", "changed_repo",
            "not_committed", "left_uncommitted", "not_done", "said_failed")
    kinds = tuple(f"step.{how}" for how in HOWS)
    BY = {"not_ready": "engine", "moved_head": "engine", "changed_repo": "engine", "no_worktree": "engine",
          "left_uncommitted": "engine",
          "said_failed": "agent", "missing_file": "engine"}  # whose
    # words; else a command's

    def ending(self, fact: StepFact) -> endings.Ending:
        said = endings.Quote.of(fact.said, self.BY.get(fact.how, "command"), shorten_to(fact.lines, fact.evidence), HOME)
        names = {"step": fact.step, **({"files": fact.files} if fact.how in ("missing_file", "left_uncommitted") else {}),
                 **({"where": fact.where} if fact.how == "missing_file" and fact.where else {})}
        return endings.Ending(f"step.{fact.how}", fact.cls, names, said, _name(fact.evidence))

    def requote(self, e: endings.Ending, kept: str, lines: int) -> endings.Quote | None:
        by = self.BY.get(e.kind.removeprefix("step."), "command")
        return endings.Quote.of(output_words(kept), by, shorten_to(lines, e.evidence), HOME)


@dataclass(frozen=True)
class HumanFact:
    step: str
    outcome: str  # changes | rejected | the outcome of an approval
    lines: int
    note: str = ""
    stopped: bool = False  # the person stopped a step that ran past its time: it ends badly, by their limit


class HumanSource:
    id = "human"
    kinds = ("human.changes", "human.rejected", "person.noted", "person.stopped")

    def ending(self, fact: HumanFact) -> endings.Ending:
        said = endings.Quote.of(fact.note, "person", shorten_to(fact.lines, ""), HOME)
        if fact.stopped:
            return endings.Ending("person.stopped", causes.BUDGET, {"step": fact.step}, said)
        kind = {"changes": "human.changes", "rejected": "human.rejected"}.get(fact.outcome, "person.noted")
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
    how: str  # refused | move_refused | unreadable | handover | stopped | cost_cap | unfiled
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
    kinds = ("flow.inner", "flow.refused", "flow.move_refused", "flow.unreadable", "handover.said", "run.stopped",
             "run.cost_cap", "run.unfiled")
    KIND = {"refused": "flow.refused", "move_refused": "flow.move_refused", "unreadable": "flow.unreadable",
            "handover": "handover.said", "stopped": "run.stopped", "cost_cap": "run.cost_cap", "unfiled": "run.unfiled"}
    BY = {"stopped": "person", "move_refused": "engine", "unreadable": "engine"}  # whose words; else a command's

    def ending(self, fact: InnerFact | RunFact) -> endings.Ending:
        if isinstance(fact, InnerFact):
            flat = endings.Ending(fact.inner.kind, fact.inner.cls, fact.inner.names, fact.inner.said, fact.inner.evidence)
            return endings.Ending("flow.inner", fact.inner.cls, {"step": fact.step, "flow": fact.flow}, None,
                                  fact.inner.evidence, (flat,))
        said = endings.Quote.of(fact.said, self.BY.get(fact.how, "command"), shorten_to(fact.lines, ""), HOME)
        names = {k: v for k, v in (("step", fact.step), ("flow", fact.flow), ("who", fact.who), ("count", fact.count)) if v}
        return endings.Ending(self.KIND.get(fact.how, endings.FALLBACK), fact.cls, names, said, "", fact.also)

    def requote(self, e: endings.Ending, kept: str, lines: int) -> endings.Quote | None:
        by = next((self.BY.get(h, "command") for h, k in self.KIND.items() if k == e.kind), "command")
        return endings.Quote.of(output_words(kept), by, shorten_to(lines, e.evidence), HOME) if kept else None


EngineFact, EngineSource = endings.EngineFact, endings.EngineSource  # pure, in the core: a workflow builds it too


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


def signal(root: Path, event: str, **names: str) -> str:
    """The sentence of a signal support raises (its event is the catalogue's kind, `source = "signal"`), its names
    filled by the engine's composition root (support/catalog.py), told by the catalogue of the project it is about
    (`root`, its checkout: its own words for a factory kind too), as every ending is."""
    said, _, _ = catalogue(root).sentence(endings.Ending(event, "", names))
    return said


def requote(e: endings.Ending, kept: str, lines: int) -> endings.Ending:
    """A record that crossed a workflow boundary without its words, with them given back from its kept evidence by the
    source that made it (`flow_end` calls this before `runlog.end`)."""
    source = BY_KIND.get(e.kind)
    if source is None and e.kind == endings.FALLBACK and kept:  # no kind named it: what the engine was told, quoted
        return endings.Ending(e.kind, e.cls, e.names, endings.Quote.of(kept, "engine", shorten_to(lines, e.evidence),
                                                                         HOME), e.evidence, e.also)
    said = source.requote(e, kept, lines) if source and kept else e.said
    return endings.Ending(e.kind, e.cls, e.names, said, e.evidence, e.also)
