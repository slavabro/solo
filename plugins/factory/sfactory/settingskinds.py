"""The kinds of settings a face may change, and the one way they change: the `settings.change` action's flow
(plugins/factory/sdlc/flows/settings-change.json) runs `factory step settings-change`, which makes the kind's change
(CLAUDE.md rule 9: a face checks and previews, the flow changes). Where it lands is its home's (sfactory/confighome.py):
what describes how the factory works here is one checked commit on the config branch, live for every run that starts
after it; what the code needs, or anything of a project that has not moved yet, is one PR off the default branch.

A kind takes fields, never a file's content or a path: it decides which files it touches, and `flow.publish_change`
refuses any other, so the action can't write an arbitrary file. Each reads the file from the tree off origin's default
branch (or the config branch's head) and applies the fields to that, never to a copy a face read earlier.

    tasks          the project's tasks.toml, from the Tasks page's fields (sfactory/tasks/form.py)
    ci             [ci] in .factory.toml, and the router workflow when it must follow (sfactory/ci/control.py)
    deploy-policy  the delivery policy in .factory.toml (sfactory/deploy/write.py)
    verify         [verify] commands in .factory.toml, one per line (`commands`)
    template       a copy of one of the factory's document templates, for the project to change (`name`)
    executors      [sdlc] runs_in in .factory.toml: where a flow that does not say may run (`runs_in`, space-separated)
    support        [support] in .factory.toml: `enabled` (yes or no), its numbers, and `operations` (id=mode,
                   space-separated)
    dispatch       [dispatch] in .factory.toml: what the dispatch flow may start (numbers, max_parallel empty for
                   the machine's alone; lists space-separated)
    limits         [limits] in .factory.toml: the stop rule's window and its limit on each of the ruler's numbers
    landing        [landing] in .factory.toml: the lane onto the default branch (numbers; ask_after_repair a word;
                   unasked flow ids, space-separated)
    review         [review] in .factory.toml: what a "You decide" step shows, lenses_at_once (empty: every lens a
                   review chose) and finding_returns (empty: derived)
    settings       any one-value setting of .factory.toml, by `<section>.<key>` (`writable`): the project's settings
                   form (a list one item per line; empty: back to its default)
    revert         writes back what one earlier change of the config branch changed (`name`: its commit)
    move           carries the project's settings and flows to the config branch: one commit there, one PR here
    endings        the project's own sentences for how a step or run ended, `<sdlc dir>/endings.toml`, by the kind's id
                   (`name`): a factory kind reworded (`says`, `says_without`, `sample`, `sample_said`), or a kind of
                   its own added with the fields a catalogue entry has (endingsources.ENTRY_FIELDS); an empty field
                   takes that key out. Checked by the catalogue's own loader before it is saved

A section kind writes `.factory.toml` until the project has moved, then `<dir>/settings.toml` on the config branch.
"""

from __future__ import annotations

import dataclasses
import fnmatch
import tempfile
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import config as config_mod
from . import flow as flow_mod
from . import configbranch, confighome, endings, endingsources, identity, practices, supportsettings, templates, tomledit
from . import sdlc as sdlc_mod
from .ci import control as ci_control
from .ci import write as ci_write
from .ci.settings import CiSettingsError
from .config import CONFIG_NAME, Config
from .deploy import write as deploy_write
from .deploy.settings import DeploySettingsError
from .tasks import form as tasks_form
from .tasks import settings as tasks_settings

Change = Callable[[Path], tuple[list[str], str, str]]  # (tree) -> (paths it may touch, title, body)


class KindError(ValueError):
    """A change that can't be made: an unknown kind or name, a bad field, nothing to change; the reason in words."""


@dataclass(frozen=True)
class Kind:
    key: str  # "tasks", "ci", "deploy-policy", "template"
    prefix: str  # its branch prefix: "factory/tasks-settings", ...
    change: Callable[[Config, str, dict[str, str]], Change]  # (cfg, name, fields)
    writes: Callable[[Config, str], tuple[str, ...]] = lambda cfg, name: ()  # a file kind's files, as its guard names
    # them; empty for a kind that sets settings by name (its fields)


def _rel(cfg: Config) -> str:
    """The file a section of how the factory works here is written in: the config branch's settings file once the
    project has moved, `.factory.toml` until then."""
    return f"{cfg.sdlc.dir}/{confighome.SETTINGS_FILE}" if flow_mod.moved(cfg) else CONFIG_NAME


def applies(rel: str, reader: str = "Runs") -> str:
    """When a change written to `rel` is read, in words: the config branch's settings file at once, else on merge."""
    if rel.endswith(f"/{confighome.SETTINGS_FILE}"):
        return "Every run that starts after it reads it."
    return f"{reader} read the default branch, so it applies once this merges."


def _check(tree: Path, rel: str, text: str) -> Config:
    """`text`, written at `rel`, read as every run reads it (the settings file beside the code's `.factory.toml`)."""
    if rel == CONFIG_NAME:
        return config_mod.parse(tree, text, tree / rel)
    code = tree / CONFIG_NAME
    return config_mod.parse(tree, code.read_text() if code.is_file() else None, tree / rel, settings=text)


def _no_name(kind: str, name: str) -> None:
    if name:
        raise KindError(f"a {kind} change takes no name (given {name!r})")


def _tasks(cfg: Config, name: str, fields: dict[str, str]) -> Change:
    _no_name("tasks", name)
    rel = f"{cfg.sdlc.dir}/{tasks_settings.FILE}"

    def change(tree: Path) -> tuple[list[str], str, str]:
        target = tree / rel
        before = target.read_text() if target.is_file() else None
        now = tasks_settings.parse(before, rel) if before is not None else None
        text = tasks_form.render_settings(tasks_form.settings_from_form(now, rel, fields))
        if text == before:
            raise KindError(f"nothing to change: the form matches {rel}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        return [rel], f"tasks: {rel} from the Desk", (
            f"The project's task settings, changed on the Desk's Tasks page.\n\n```toml\n{text}```\n")
    return change


def _deploy_policy(cfg: Config, name: str, fields: dict[str, str]) -> Change:
    _no_name("delivery policy", name)

    rel = _rel(cfg)

    def change(tree: Path) -> tuple[list[str], str, str]:
        path, code = tree / rel, tree / CONFIG_NAME
        beside = None if rel == CONFIG_NAME else code.read_text() if code.is_file() else ""  # moved: [deploy] in two files
        text, changes = deploy_write.apply(path.read_text() if path.is_file() else "", fields, rel, beside)
        if not changes:
            raise KindError("nothing to change: the form matches the project's [deploy]")
        path.write_text(text)
        said = [c.words() for c in changes]
        lines = "\n".join(f"- **{w['where']} · {w['setting']}:** {w['before']} → {w['after']}"
                          + (f" ({w['means']})" if w["means"] else "") for w in said)
        title = (f"deploy({said[0]['where']}): {said[0]['setting'].lower()} → {said[0]['after'].lower()}"
                 if len(said) == 1 else f"deploy: {len(said)} changes to the delivery policy")
        body = (f"Changes how releases reach {identity.label(cfg.project)}'s environments, from the Solo Desk:\n\n"
                f"{lines}\n\nOnly `{rel}` changes. {applies(rel, 'Delivery')}")
        return [rel], title, body
    return change


def _template(cfg: Config, name: str, fields: dict[str, str]) -> Change:
    if name not in templates.factory_templates():
        raise KindError(f"no factory template {name!r} (the factory's: {', '.join(sorted(templates.factory_templates()))})")
    if fields:
        raise KindError(f"a template override takes no fields (given {', '.join(sorted(fields))})")
    rel = f"{cfg.sdlc.dir}/templates/{name}.md"

    def change(tree: Path) -> tuple[list[str], str, str]:
        target = tree / rel
        if target.exists():
            raise KindError(f"nothing to change: {rel} is the project's own already; change it in the repo")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(templates.override_text(name))
        return [rel], f"sdlc: override the {name} template", (
            f"A copy of the factory's `{name}` template in `{rel}`, for this project to change. It names the factory "
            "version it was copied from, so the Desk can say when that one changes.")
    return change


def _verify(cfg: Config, name: str, fields: dict[str, str]) -> Change:
    _no_name("verify", name)
    if set(fields) - {"commands"}:
        raise KindError(f"a verify change takes only `commands` (given {', '.join(sorted(set(fields) - {'commands'}))})")
    commands = [line.strip() for line in fields.get("commands", "").splitlines() if line.strip()]
    if not commands:
        raise KindError("verify: give at least one command, one per line")

    def change(tree: Path) -> tuple[list[str], str, str]:
        path = tree / CONFIG_NAME
        text = path.read_text() if path.is_file() else ""
        new = tomledit.set_key(text, ("verify",), "commands", commands, create=True)
        config_mod.parse(tree, new, path)  # what is written is what every run reads
        if new == text:
            raise KindError("nothing to change: [verify] commands already says that")
        path.write_text(new)
        shown = "\n".join(commands)
        return [CONFIG_NAME], "verify: the commands that prove the code works", (
            f"Sets `[verify] commands` in `{CONFIG_NAME}`:\n\n```\n{shown}\n```\n\nRuns read the default branch, "
            "so it applies once this merges.")
    return change


def _executors(cfg: Config, name: str, fields: dict[str, str]) -> Change:
    _no_name("executors", name)
    if set(fields) - {"runs_in"}:
        raise KindError(f"an executors change takes only `runs_in` (given {', '.join(sorted(set(fields) - {'runs_in'}))})")
    chosen = fields.get("runs_in", "").split()
    known = sdlc_mod.load_catalog().executors  # the one list of executors
    if not chosen or set(chosen) - set(known):
        raise KindError(f"executors: give runs_in as one or both of {', '.join(known)}, space-separated")

    rel = _rel(cfg)

    def change(tree: Path) -> tuple[list[str], str, str]:
        path = tree / rel
        text = path.read_text() if path.is_file() else ""
        new = tomledit.set_key(text, ("sdlc",), "runs_in", chosen, create=True)
        _check(tree, rel, new)  # what is written is what every run reads
        if new == text:
            raise KindError("nothing to change: [sdlc] runs_in already says that")
        path.write_text(new)
        title = f"sdlc.runs_in: {' '.join(chosen)}" if rel != CONFIG_NAME else \
            f"sdlc: flows with no runs_in run in {' and '.join(chosen)}"
        return [rel], title, (
            f"Sets `[sdlc] runs_in` in `{rel}`: where a flow that does not say may run.\n\n"
            f"Runs already open finish where they started. {applies(rel)}")
    return change


def _support(cfg: Config, name: str, fields: dict[str, str]) -> Change:
    _no_name("support", name)
    known = ("enabled", "operations", *supportsettings.NUMBERS)
    if unknown := sorted(set(fields) - set(known)):
        raise KindError(f"a support change takes only {', '.join(known)} (given {', '.join(unknown)})")
    changes: list[tuple[tuple[str, ...], str, str | int | bool]] = []
    if "enabled" in fields:
        if fields["enabled"] not in ("yes", "no"):
            raise KindError("support: enabled is yes or no")
        changes.append((("support",), "enabled", fields["enabled"] == "yes"))
    for number in supportsettings.NUMBERS:
        if number in fields:
            if not (fields[number].isascii() and fields[number].isdigit()):
                raise KindError(f"support: {number} is a whole number above 0")
            changes.append((("support",), number, int(fields[number])))
    for item in fields.get("operations", "").split():
        id, _, mode = item.partition("=")
        if not id or mode not in supportsettings.MODES:
            raise KindError(f"support: operations are id=mode, space-separated, each mode one of "
                            f"{', '.join(supportsettings.MODES)} (given {item!r})")
        changes.append((("support", "operations"), id, mode))

    rel = _rel(cfg)

    def change(tree: Path) -> tuple[list[str], str, str]:
        path = tree / rel
        text = path.read_text() if path.is_file() else ""
        new, said = text, []
        for table, key, value in changes:
            after = tomledit.set_key(new, table, key, value, create=True)
            if after != new:
                said.append(f"{'.'.join((*table, key))} = {tomledit.value(value)}")
            new = after
        support = _check(tree, rel, new).support  # what is written is what support reads
        if wrong := supportsettings.problems(support):
            raise KindError(f"support: {'; '.join(wrong)}")
        if new == text:
            raise KindError("nothing to change: [support] already says that")
        path.write_text(new)
        shown = "\n".join(said)
        return [rel], f"support: {said[0]}" if len(said) == 1 else f"support: {len(said)} settings", (
            f"Changes `[support]` in `{rel}`:\n\n```\n{shown}\n```\n\n{applies(rel, 'Support')}")
    return change


def _ci(cfg: Config, name: str, fields: dict[str, str]) -> Change:
    return ci_control.settings_change(cfg, name, fields)


def _dispatch(cfg: Config, name: str, fields: dict[str, str]) -> Change:
    _no_name("dispatch", name)
    numbers, lists, words = ("max_parallel",), ("kinds", "flows", "ask_kinds"), ("auto_approve",)
    if not fields or set(fields) - {*numbers, *lists, *words}:
        raise KindError(f"a dispatch change takes {', '.join((*numbers, *lists, *words))}")
    values: dict[str, object] = {}
    for key, text in fields.items():
        if key in numbers:
            if text.strip() and not text.strip().isdigit():
                raise KindError(f"dispatch: {key} is a whole number, or nothing for the machine's alone")
            values[key] = int(text) if text.strip() else None
        else:
            values[key] = text.split() if key in lists else text.strip()

    rel = _rel(cfg)

    def change(tree: Path) -> tuple[list[str], str, str]:
        path = tree / rel
        before = path.read_text() if path.is_file() else ""
        text = before
        for key, value in values.items():
            try:
                text = tomledit.set_key(text, ("dispatch",), key, value, create=True)
            except tomledit.TomlEditError:  # nothing to remove: no [dispatch] says it
                pass
        _check(tree, rel, text)  # what is written is what every run reads
        if text == before:
            raise KindError("nothing to change: [dispatch] already says that")
        path.write_text(text)
        lines = "\n".join(f"- `{k}` = `{v}`" for k, v in values.items())
        title = _title("dispatch", before, text, list(values)) if rel != CONFIG_NAME else \
            "dispatch: what the dispatch flow may start"
        return [rel], title, (
            f"Changes `[dispatch]` in `{rel}`:\n\n{lines}\n\n{applies(rel)}")
    return change


def _title(section: str, before: str, after: str, keys: list[str], many: str = "") -> str:
    """A change's title, the history's line: `limits.window: 30 → 20` for one setting, else how many."""
    def said(text: str, key: str) -> str:
        found = config_mod.as_written(text, f"{section}.{key}")
        return "default" if found is None else tomledit.inline(found)

    moved = [k for k in keys if said(before, k) != said(after, k)]
    if len(moved) == 1:
        return f"{section}.{moved[0]}: {said(before, moved[0])} → {said(after, moved[0])}"
    return many or f"{section}: {len(moved)} changes"


def _section(section: str, cls: type, what: str, reader: str) -> Callable[[Config, str, dict[str, str]], Change]:
    """A kind that writes one section of .factory.toml whose keys are the fields of `cls`, each as its default's type:
    a whole number, a word, or a list (space-separated); a count with no default of its own (None) is a whole number,
    or empty to take the key out (its derived default again)."""
    def kind(cfg: Config, name: str, fields: dict[str, str]) -> Change:
        _no_name(section, name)
        defaults = cls()
        known = [f.name for f in dataclasses.fields(cls)]
        if not fields or set(fields) - set(known):
            raise KindError(f"a {section} change takes {', '.join(known)}")
        optional = [key for key in fields if getattr(defaults, key) is None and not fields[key].strip()]
        numbers = [key for key in fields if key not in optional and (isinstance(getattr(defaults, key), int)
                                                                    or getattr(defaults, key) is None)]
        if bad := [key for key in numbers if not (fields[key].strip().isascii() and fields[key].strip().isdigit())]:
            raise KindError(f"{section}: {bad[0]} is a whole number")
        values: dict[str, object] = {key: None if key in optional else int(text) if key in numbers else text.split()
                                     if isinstance(getattr(defaults, key), list) else text.strip()
                                     for key, text in fields.items()}

        rel = _rel(cfg)

        def change(tree: Path) -> tuple[list[str], str, str]:
            path = tree / rel
            before = path.read_text() if path.is_file() else ""
            text = before
            for key, value in values.items():
                try:
                    text = tomledit.set_key(text, (section,), key, value, create=True)
                except tomledit.TomlEditError:  # nothing to take out: no [section] says it
                    pass
            _check(tree, rel, text)  # what is written is what its readers read
            if text == before:
                raise KindError(f"nothing to change: [{section}] already says that")
            path.write_text(text)
            lines = "\n".join(f"- `{k}` = `{v}`" for k, v in values.items())
            title = _title(section, before, text, list(values), f"{section}: {what}") if rel != CONFIG_NAME else \
                f"{section}: {what}"
            return [rel], title, (
                f"Changes `[{section}]` in `{rel}`:\n\n{lines}\n\n{applies(rel, reader)}")
        return change
    return kind


# Settings another kind writes, for what it changes beyond the one key: [ci] rewrites the router workflow with it, and the
# delivery policy is said in its own words. The project's settings form leaves them to those kinds' forms.
ELSEWHERE = (*(f"ci.{k}" for k in ci_write.FORM_KEYS), "deploy.release")  # CI's own form, the delivery policy
# A setting no form writes, and why: what every face shows in place of a field (engine/api.py SHOWN_ONLY).
MOVE_ONLY = {".".join(confighome.MARK): "the code's own word that the project has moved to the config branch: the "
                                         "move's PR writes it with the branch made, so a form that set it would say "
                                         "a project moved that has no branch to read"}


def writable(name: str) -> bool:
    """Whether the `settings` kind writes this setting: one of config.declared(), and no other kind's. A table
    (config.TABLES) is written as its TOML (tomledit.set_table), the rest as one value."""
    return (name in config_mod.declared() and name not in MOVE_ONLY
            and not any(fnmatch.fnmatchcase(name, p) for p in ELSEWHERE))


def _typed(name: str, text: str, default: object) -> object:
    """What a form typed for `name`, as its default's type: yes or no, a whole number, a list (one item per line), a
    line; a setting with no default takes a number when it is one. "" is None: the key goes, and its default holds."""
    text = text.strip()
    if not text:
        return None
    if isinstance(default, bool):
        if text not in ("yes", "no", "true", "false"):
            raise KindError(f"{name}: yes or no")
        return text in ("yes", "true")
    if isinstance(default, int):
        if not (text.isascii() and text.isdigit()):
            raise KindError(f"{name}: a whole number")
        return int(text)
    if isinstance(default, (list, tuple)):
        items = [line.strip() for line in text.splitlines() if line.strip()]
        if default and all(isinstance(v, int) for v in default):
            if not all(i.isascii() and i.isdigit() for i in items):
                raise KindError(f"{name}: whole numbers, one per line")
            return [int(i) for i in items]
        return items
    if default is None:
        try:
            return int(text) if text.isdigit() else float(text)
        except ValueError:
            return text
    return text


def apply(cfg: Config, text: str, fields: dict[str, str]) -> tuple[str, list[tuple[str, str, str]]]:
    """`.factory.toml`'s text with the form's settings written (each `<section>.<key>`, writable), checked by the
    reader every run uses, and (setting, before, after) for each that changes. KindError when a field can't be."""
    if not fields:
        raise KindError("give at least one setting, as <section>.<key>")
    if bad := sorted(n for n in fields if not writable(n)):
        why = ("no such setting (`factory engine get settings`)" if bad[0] not in config_mod.declared()
               else "its own form sets it (CI's settings, the delivery policy)")
        raise KindError(f"{bad[0]} can't be set here: {why}")
    defaults = Config(root=cfg.root)
    new, rows = text, []
    for name, typed in fields.items():
        if name in config_mod.TABLES:
            written = config_mod.as_written(new, name)
            try:
                after = tomledit.set_table(new, tuple(name.split(".")), typed)
            except tomledit.TomlEditError as e:
                raise KindError(str(e)) from None
            now = config_mod.as_written(after, name)
            if now != written:
                rows.append((name, "default" if written is None else tomledit.inline(written),
                             "default" if now is None else tomledit.inline(now)))
                new = after
            continue
        table, _, key = name.rpartition(".")
        value = _typed(name, typed, config_mod.in_force(defaults, name))
        written = config_mod.as_written(new, name)
        if (value is None and written is None) or (
                value is not None and value == config_mod.plain(config_mod.in_force(cfg, name, written))):
            continue  # the form says what holds already (a whole form is sent, each field as it was shown)
        after = tomledit.set_key(new, tuple(table.split(".")), key, value, create=True)  # type: ignore[arg-type]
        if after != new:
            before = config_mod.as_written(new, name)
            rows.append((name, "default" if before is None else tomledit.value(before),
                         "default" if value is None else tomledit.value(value)))  # type: ignore[arg-type]
        new = after
    parsed = config_mod.parse(cfg.root, new, cfg.root / CONFIG_NAME)  # what is written is what every run reads
    if wrong := supportsettings.problems(parsed.support):
        raise KindError(f"support: {'; '.join(wrong)}")
    return new, rows


def _practice(cfg: Config, name: str, fields: dict[str, str]) -> Change:
    """The project's addendum to one of the factory's practices, its waivers among it (practices.addendum_change)."""
    if set(fields) != {"addendum"}:
        raise KindError(f"a practice change takes only `addendum` (given {', '.join(sorted(fields)) or 'nothing'})")
    rel, text = practices.addendum_change(cfg, name, fields["addendum"])  # refused here, before a run makes a tree

    def change(tree: Path) -> tuple[list[str], str, str]:
        target = tree / rel
        before = target.read_text() if target.is_file() else ""
        if before == text:
            raise KindError(f"nothing to change: {rel} already says that")
        if text:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
        else:
            target.unlink()
        waivers = practices.waivers_of(text)
        said = ("\n\nIts waivers:\n\n" + "\n".join(f"- `{w.rule}`: {w.reason}" for w in waivers)) if waivers else ""
        return [rel], f"practice: the project's addendum to {name}", (
            (f"Sets `{rel}`, this project's addendum to the factory's `{name}` practice: the builders and the "
             f"`{name}` reviewer read it after the practice.{said}" if text else
             f"Takes out `{rel}`: the factory's `{name}` practice holds here as it ships.")
            + "\n\nRuns read the default branch, so this applies once it merges.")
    return change


ENDING_LISTS = ("classes", "names", "optional", "times")  # an endings field written space-separated


def endings_text(before: str, kind: str, fields: dict[str, str]) -> str:
    """The project's endings.toml with one kind's entry changed or added from a face's fields: lists space-separated,
    `quotes` yes or no, `sample` as `name=value; name=value`; an empty field takes its key out, and so does one that
    says what the factory's own kind says (endingsources.factory_fields): only what the project changed is its own,
    so a later correction of the factory's words still reaches it."""
    try:
        data = tomllib.loads(before) if before.strip() else {}
    except tomllib.TOMLDecodeError as e:
        raise KindError(f"the project's endings.toml does not parse: {e}") from None
    entries = list(data.get("kind", []))
    entry = next((k for k in entries if k.get("id") == kind), None)
    if entry is None:
        entry = {"id": kind}
        entries.append(entry)
    factory = endingsources.factory_fields(kind)
    for key, raw in fields.items():
        value = raw.strip()
        if not value or value == factory.get(key):
            entry.pop(key, None)
        elif key in ENDING_LISTS:
            entry[key] = value.split()
        elif key == "quotes":
            if value not in ("yes", "no"):
                raise KindError("quotes is yes or no")
            entry[key] = value == "yes"
        elif key == "sample":
            pairs = [p.partition("=") for p in value.split(";") if p.strip()]
            if any(not eq for _, eq, _ in pairs):
                raise KindError("sample is `name=value; name=value`")
            entry[key] = {k.strip(): v.strip() for k, _, v in pairs}
        else:
            entry[key] = value
    entries = [k for k in entries if set(k) - {"id"}]  # a kind that says nothing of its own is the factory's again
    head = ("# The project's own sentences for how a step or run ended, beside the factory's (sfactory/endings.toml):\n"
            "# its own kinds, and its words for a factory kind. Changed from the Desk, the API or the CLI (the\n"
            "# `endings` settings kind).\n")
    tables = [tomledit.table_text((k,), v) for k, v in data.items() if k != "kind"]
    return head + "\n".join(tables + ([tomledit.table_text(("kind",), entries)] if entries else []))


def _endings(cfg: Config, name: str, fields: dict[str, str]) -> Change:
    """One kind of the project's endings catalogue, reworded or added; the whole file checked by the loader every
    reader uses (endingsources.check) before a run makes a tree, and again on the tree it changes."""
    if not name:
        raise KindError("an endings change names the kind it changes or adds (its id, as `agent.exited`)")
    if bad := set(fields) - set(endingsources.ENTRY_FIELDS):
        raise KindError(f"an endings change takes {', '.join(endingsources.ENTRY_FIELDS)} (given {', '.join(sorted(bad))})")
    rel = f"{cfg.sdlc.dir}/{endingsources.PROJECT_FILE}"
    here = cfg.root / rel

    def checked(before: str) -> tuple[str, endings.Catalogue]:
        text = endings_text(before, name, fields)
        try:
            return text, endingsources.check(text)
        except endings.CatalogueError as e:
            raise KindError(f"{rel}: {e}") from None

    checked(here.read_text() if here.is_file() else "")  # refused here, before a run makes a tree

    def change(tree: Path) -> tuple[list[str], str, str]:
        target = tree / rel
        before = target.read_text() if target.is_file() else ""
        text, cat = checked(before)
        if text == before:
            raise KindError(f"nothing to change: {rel} already says that")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        entry = cat.entries[name]
        sample = endingsources.sample(cat, entry)
        return [rel], f"endings: {name}", (
            f"Sets how `{name}` is told, in `{rel}`. Its sentence, on its sample:\n\n> {cat.told(sample).text()}\n\n"
            "Runs read the default branch, so it applies once this merges.")
    return change


def _settings(cfg: Config, name: str, fields: dict[str, str]) -> Change:
    _no_name("settings", name)
    apply(cfg, "", fields)  # a field it can't take is refused here, before a run makes a tree
    live = flow_mod.moved(cfg) and home_of(cfg, KINDS["settings"], name, fields) == confighome.FACTORY
    rel = f"{cfg.sdlc.dir}/{confighome.SETTINGS_FILE}" if live else CONFIG_NAME

    def change(tree: Path) -> tuple[list[str], str, str]:
        path = tree / rel
        text, rows = apply(cfg, path.read_text() if path.is_file() else "", fields)
        if not rows:
            raise KindError(f"nothing to change: {rel} already says that")
        path.write_text(text)
        lines = "\n".join(f"- `{n}`: {b} → {a}" for n, b, a in rows)
        if live:
            title = f"{rows[0][0]}: {rows[0][1]} → {rows[0][2]}" if len(rows) == 1 else f"settings: {len(rows)} changes"
        else:
            title = f"settings: {rows[0][0]} → {rows[0][2]}" if len(rows) == 1 else f"settings: {len(rows)} changes"
        return [rel], title, f"Changes `{rel}`, from the project's settings:\n\n{lines}\n\n{applies(rel)}"
    return change


_limits = _section("limits", config_mod.Limits, "the stop rule's limits", "Dispatch and support")
_landing = _section("landing", config_mod.Landing, "the lane onto the default branch", "The lane and the delivery flows")
_review = _section("review", config_mod.Review, "what a review shows, how many lenses it runs at once, and how many "
                   "times its bar sends findings back to the build unanswered", "Reviews")


def _entry(cfg: Config, sha: str) -> configbranch.Entry:
    """The change of the config branch `sha` names (as last fetched); KindError when it is none of its changes."""
    found = [e for e in configbranch.log(cfg.root) if sha and e.sha.startswith(sha)]
    if len(found) != 1:
        raise KindError(f"{sha or 'no commit'}: not one change of {confighome.BRANCH} (`factory config history`)")
    return found[0]


def _revert(cfg: Config, name: str, fields: dict[str, str]) -> Change:
    """Writes back what one earlier change of the config branch changed: the same writer, applied to an earlier
    revision. The move is not undone here (the branch every reader reads would be emptied)."""
    if fields:
        raise KindError(f"a revert takes no fields (given {', '.join(sorted(fields))})")
    found = _entry(cfg, name)
    if found.kind == "move":
        raise KindError("the move is not undone here: it carried the project's settings to the config branch")
    return configbranch.inverse(cfg.root, cfg.sdlc.dir, found.sha)


def _move(cfg: Config, name: str, fields: dict[str, str]) -> Change:
    """The second half of the move, as a PR off the default branch: the factory's settings and the branch's paths
    taken out of it (they are read from the config branch from the move's commit on). The first half is
    `configbranch.ensure` (`publish`)."""
    _no_name("move", name)
    if fields:
        raise KindError(f"a move takes no fields (given {', '.join(sorted(fields))})")

    def change(tree: Path) -> tuple[list[str], str, str]:
        path = tree / CONFIG_NAME
        before = path.read_text() if path.is_file() else ""
        code, _, carried = split(before)
        code = tomledit.set_key(code, confighome.MARK[:-1], confighome.MARK[-1], confighome.BRANCH,
                                create=True)  # the code's own word that it has moved
        touched = [CONFIG_NAME] if code != before else []
        if touched:
            path.write_text(code)
        for entry in confighome.FACTORY_PATHS:
            found = tree / cfg.sdlc.dir / entry
            if found.exists():
                listed = [p for p in found.rglob("*") if p.is_file()] if found.is_dir() else [found]
                touched += [str(p.relative_to(tree)) for p in listed]
                for p in listed:
                    p.unlink()
        if not touched:
            raise KindError("nothing to change: the default branch holds nothing the config branch does")
        return touched, f"move: {len(carried)} settings and the flows to {confighome.BRANCH}", (
            f"The project's settings of how the factory works here, and its flows, guidance, practices and tracker "
            f"mapping, are read from `{confighome.BRANCH}` since the move's commit there, and change live. This takes "
            f"the copies out of the default branch, which no reader reads any more, and says the project has moved "
            f"(`[{confighome.MARK[0]}] {confighome.MARK[1]}`), so no clone reads the default branch alone again.")
    return change


def split(text: str) -> tuple[str, str, tuple[str, ...]]:
    """`.factory.toml`'s text as the two homes' files: (what stays with the code, `<dir>/settings.toml`'s text, the
    settings carried across), each keeping what it says as written."""
    raw = tomllib.loads(text or "")
    carried = [p for p, _ in confighome.leaves(raw) if confighome.home(p) == confighome.FACTORY]
    whole = [s for s in raw if confighome.home((s,)) == confighome.FACTORY
             and not any(p[0] == s and confighome.home(p) == confighome.CODE for p, _ in confighome.leaves(raw))]
    code, factory = text, {}
    for section in whole:
        code = tomledit.set_table(code, (section,), "")
    for path in carried:
        if path[0] in whole:
            continue
        value = config_mod.as_written(text, ".".join(path))
        tables = isinstance(value, dict) or (isinstance(value, list) and value and all(isinstance(v, dict) for v in value))
        code = tomledit.set_table(code, path, "") if tables else tomledit.set_key(code, path[:-1], path[-1], None)
    for path in carried:
        node = factory
        for part in path[:-1]:
            node = node.setdefault(part, {})
        node[path[-1]] = config_mod.as_written(text, ".".join(path))
    for env in (raw.get("deploy") or {}).get("environments") or {}:  # each environment named on the branch, even one
        # whose keys all stay with the code (its health path) or are left at their defaults
        factory.setdefault("deploy", {}).setdefault("environments", {}).setdefault(env, {})
    settings = "\n".join(tomledit.table_text((section,), body).strip("\n") + "\n" for section, body in factory.items())
    return code, settings, tuple(".".join(p) for p in carried)


def _moving(cfg: Config, key: str, who: str, why: str, gh: str) -> dict[str, str]:
    """The move: the config branch made with its ruleset (one commit of kind `move` naming every setting it carried,
    the branch's paths copied from the default branch), then the PR that takes them out of it. Each half is safe to
    run again under the same key."""
    config_mod.fetch(cfg.root, cfg.default_branch)
    ref = f"origin/{cfg.default_branch}"
    text = config_mod.text_at(cfg.root, ref) or ""
    _, settings, carried = split(text)
    # the default branch reads: alone before the move; as the pair just fetched once its PR has merged (a step run
    # again after it), never the run's pin (the commit the run started at, before the move)
    rev = config_mod.merged_revision(cfg.root, cfg.default_branch) if config_mod.marked(text) else \
        config_mod.Revision(ref, "")
    with flow_mod.at_ref(cfg.root, rev):
        pass
    files = {f"{cfg.sdlc.dir}/{confighome.SETTINGS_FILE}": settings}
    with tempfile.TemporaryDirectory(prefix="factory-move-") as tmp:
        owned = [f"{cfg.sdlc.dir}/{p}" for p in confighome.FACTORY_PATHS if p != confighome.SETTINGS_FILE]
        configbranch.lay(cfg.root, ref, owned, Path(tmp))
        files |= {str(p.relative_to(tmp)): p.read_text() for p in sorted(Path(tmp).rglob("*")) if p.is_file()}
    title = f"move: {len(carried)} settings and the flows to {confighome.BRANCH}"
    made = configbranch.ensure(cfg.root, files, code=ref, key=key, who=who, why=why, settings=carried, title=title,
                               body="The project's settings of how the factory works here, and its flows, carried "
                                    f"from {ref} as they were.")
    pr = flow_mod.publish_change(cfg, "factory/move", _move(cfg, "", {}), key, gh=gh)
    return {**made, "url": pr["url"]}


KINDS: dict[str, Kind] = {k.key: k for k in (
    Kind("tasks", "factory/tasks-settings", _tasks, lambda cfg, name: (f"{cfg.sdlc.dir}/tasks.toml",)),
    Kind("ci", "factory/ci-settings", _ci, lambda cfg, name: (CONFIG_NAME,)),
    Kind("deploy-policy", "factory/deploy-policy", _deploy_policy, lambda cfg, name: (_rel(cfg),)),
    Kind("verify", "factory/verify-settings", _verify, lambda cfg, name: (CONFIG_NAME,)),
    Kind("template", "factory/template", _template, lambda cfg, name: (f"{cfg.sdlc.dir}/templates/{name}.md",)),
    Kind("executors", "factory/executors-settings", _executors, lambda cfg, name: (_rel(cfg),)),
    Kind("support", "factory/support-settings", _support, lambda cfg, name: (_rel(cfg),)),
    Kind("dispatch", "factory/dispatch-settings", _dispatch, lambda cfg, name: (_rel(cfg),)),
    Kind("limits", "factory/limits-settings", _limits, lambda cfg, name: (_rel(cfg),)),
    Kind("landing", "factory/landing-settings", _landing, lambda cfg, name: (_rel(cfg),)),
    Kind("review", "factory/review-settings", _review, lambda cfg, name: (_rel(cfg),)),
    Kind("settings", "factory/settings", _settings),
    Kind("practice", "factory/practice", _practice, lambda cfg, name: (f"{cfg.sdlc.dir}/practices",)),
    Kind("revert", "factory/revert", _revert, lambda cfg, name: _entry(cfg, name).paths),
    Kind("move", "factory/move", _move, lambda cfg, name: (CONFIG_NAME,)),
    Kind("endings", "factory/endings-settings", _endings, lambda cfg, name: (f"{cfg.sdlc.dir}/endings.toml",)),
)}

REFUSALS = (KindError, practices.PracticeError, flow_mod.FlowError, tasks_settings.SettingsError, CiSettingsError, DeploySettingsError,
            ci_control.ProviderError, config_mod.ConfigError, tomledit.TomlEditError, tomllib.TOMLDecodeError,
            configbranch.ConfigBranchError)  # what a kind refuses with: publish says each as a KindError


def home_of(cfg: Config, found: Kind, name: str, fields: dict[str, str]) -> str:
    """Where the kind's change lands, asked of confighome alone: the homes of the settings its fields name, or of the
    files it writes. A form whose settings have two homes is refused naming both by their labels."""
    files = found.writes(cfg, name)
    homes = ({confighome.path_home(p, cfg.sdlc.dir) for p in files} if files
             else {confighome.home(tuple(n.split("."))) or confighome.FACTORY for n in fields})
    if len(homes) > 1:
        raise KindError("these settings live in two places, so they change one place at a time: " + ", ".join(
            f"{n} ({confighome.LABELS[confighome.home(tuple(n.split('.'))) or confighome.FACTORY]})"
            for n in sorted(fields)))
    return homes.pop() if homes else confighome.FACTORY


def publish(cfg: Config, kind: str, name: str, fields: dict[str, str], key: str, *, gh: str = "gh",
            who: str = "", why: str = "", executor: str = "") -> dict[str, str]:
    """The kind's change: a commit on the config branch when it describes how the factory works here (live for the
    next run), a PR off the default branch when it describes the code or the project has not moved yet. {url or sha,
    branch, title}; KindError with the reason when it can't be made; configbranch.Transient passes up (the step exits
    75)."""
    found = KINDS.get(kind)
    if found is None:
        raise KindError(f"no kind of settings {kind!r} (one of {', '.join(KINDS)})")
    try:
        if kind == "move":
            _move(cfg, name, dict(fields))  # its refusals, before anything is made
            return _moving(cfg, key, who, why, gh)  # a move from another run is refused by configbranch.ensure
        if kind == "revert" and not flow_mod.moved(cfg):
            raise KindError(f"{cfg.project} has no {confighome.BRANCH}: there is no change of it to undo")
        change = found.change(cfg, name, dict(fields))
        if not flow_mod.moved(cfg) or home_of(cfg, found, name, fields) == confighome.CODE:  # not moved: one file
            prefix = f"{found.prefix}-{name}" if name else found.prefix
            return flow_mod.publish_change(cfg, prefix, change, key, gh=gh)
        settings = _entry(cfg, name).settings if kind == "revert" else tuple(sorted(
            fields if kind == "settings" else (f"{kind}.{f}" for f in fields) if kind in SECTION_KINDS else ()))
        return flow_mod.commit_change(cfg, change, key, kind=kind, who=who, why=why, executor=executor,
                                      settings=settings)
    except REFUSALS as e:
        raise KindError(str(e)) from None


SECTION_KINDS = ("dispatch", "limits", "landing", "review", "support")  # kinds whose fields are the section's keys
