"""A change to a product's delivery policy (policy.py) as new `.factory.toml` text, with what it changes in words.

A change is fields named `<where>.<key>` (`release` at the project's level): `production.gate = "ask"`,
`production/canary.gate = ""` (the canary group's own value removed: its instances follow their environment again). Each is checked by its
setting's own entry, then the whole `[deploy]` is read back by the reader every run uses: what is written is what
runs, or nothing is.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import confighome, tomledit
from . import policy
from .settings import DeploySettings, DeploySettingsError, parse


@dataclass(frozen=True)
class Change:
    where: str  # "" (the project), an environment, or environment/group (a label)
    setting: policy.Setting
    before: Any
    after: Any

    @property
    def field(self) -> str:
        return f"{self.where}.{self.setting.key}" if self.where else self.setting.key

    def words(self) -> dict[str, str]:
        """The change as a person reads it before saying yes: where, what, before → after, and what it will mean."""
        s = self.setting
        return {"where": self.where or "the project", "setting": s.label, "before": s.words(self.before),
                "after": s.words(self.after), "means": s.means(self.after), "field": self.field,
                "was": str(self.before)}


def current(deploy: DeploySettings, where: str, setting: policy.Setting) -> Any:
    """A setting's value at a place, as runs read it (a group's own, else its environment's)."""
    if not where:
        return getattr(deploy, setting.key)
    env_name, _, label = where.partition("/")
    env = deploy.environment(env_name)
    if env is None:
        raise DeploySettingsError(f"no environment {env_name!r}")
    return env.setting(setting.key, (label,)) if label else getattr(env, setting.key)


def _table(where: str) -> tuple[str, ...]:
    if not where:
        return ("deploy",)
    env, _, label = where.partition("/")
    return ("deploy", "environments", env) + (("groups", label) if label else ())


def _level(where: str) -> str:
    return policy.PROJECT if not where else policy.GROUP if "/" in where else policy.ENVIRONMENT


def _value(setting: policy.Setting, raw: str) -> Any:
    if setting.options:
        return raw
    try:
        return int(raw)
    except ValueError:
        raise DeploySettingsError(f"{setting.label}: a whole number of {setting.unit or 'units'}") from None


def apply(text: str, fields: dict[str, str], path: Path | str = ".factory.toml",
          beside: str | None = None) -> tuple[str, list[Change]]:
    """The policy fields applied to `text`, the file the policy is written in: (new text, what changed). Once the
    project has moved `[deploy]` lives in two files, so `beside` is the code's `.factory.toml` (its record, services
    and health paths, and the environments they name), read together with `text` (confighome.merged) for what is there
    before and after, and never written: only the factory's keys land in `text`, each table made when it has none yet.
    A group given "", or its environment's value, keeps no value of its own (its instances follow their environment).
    DeploySettingsError says what is wrong."""
    code = tomllib.loads(beside).get("deploy") if beside else None

    def read(t: str) -> DeploySettings:
        own = tomllib.loads(t).get("deploy")
        if beside is None:
            return parse(own, path)
        return parse(confighome.merged(code or {}, own or {}) if code or own else None, path)

    before = read(text)
    if not before.declared:
        raise DeploySettingsError(f"{path} declares no [deploy]" if beside is None else
                                  f"neither {confighome.CODE_FILE} nor {path} declares a [deploy]")
    new, changes = text, []
    for name, raw in sorted(fields.items()):
        where, _, key = name.rpartition(".")
        setting = policy.BY_KEY.get(key)
        if setting is None or _level(where) not in setting.levels:
            raise DeploySettingsError(f"{name}: not a setting that can be set there "
                                      f"(settings: {', '.join(s.key for s in policy.SETTINGS)})")
        now = read(new)  # as changed so far: an environment's change comes first
        was = current(now, where, setting)
        inherited = current(now, where.partition("/")[0], setting) if _level(where) == policy.GROUP else None
        try:
            after = inherited if raw == "" and inherited is not None else setting.check(_value(setting, raw))
        except ValueError as e:
            raise DeploySettingsError(f"{setting.label}: {e}") from None
        if after == was:
            continue  # already so
        try:  # a group's value equal to its environment's is not kept: it follows the environment again
            new = tomledit.set_key(new, _table(where), key, None if after == inherited else after,
                                   create=beside is not None)  # an environment named only beside it: its table here
        except tomledit.TomlEditError as e:
            raise DeploySettingsError(str(e)) from None
        changes.append(Change(where, setting, was, after))
    got = read(new)
    for c in changes:  # read back as written: the reader and the writer agree, or nothing is written
        if current(got, c.where, c.setting) != c.after:
            raise DeploySettingsError(f"{c.field} could not be written as read; nothing changed")
    return new, changes

