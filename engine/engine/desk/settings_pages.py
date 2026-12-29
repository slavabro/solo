"""The Desk's Settings tab of a project: every setting as the project's pair has it (the code's in `.factory.toml` on
the default branch, how the factory works here in `<dir>/settings.toml` on the config branch), each with its value in
force, whether the project sets it or its default holds, and who set a live one last; one form per section and home
that changes them through the `settings-set` action (the same as the API and `factory engine do settings-set`), so no
save mixes homes; a table as its TOML. Under them, the config branch's history, newest first, each change with its
undo (`config-revert`, through its confirm) or why it can't be undone.

The reads and the changes are engine/api.py's `settings`, `config-history`, `settings-set` and `config-revert` (ops):
the page draws what they return and posts to the one table, so the three faces can't differ (CLAUDE.md rule 12). A
setting another form owns (CI's settings, the delivery policy) is shown here and changed where it says.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime
from itertools import groupby
from typing import Any
from urllib.parse import urlencode

from engine.desk.pages import (Col, actions, alert, change_started, confirm_button, e, empty, info, layout, lede,
                               link, part, plural, project_label, run_url_of, table, took, unread)
from engine.factory import config as factory_config
from engine.factory import confighome, ui, ui_fmt, ui_form, ui_list
from engine.settings import EngineSettings

FORMS = ("A list takes one item per line; a table is its TOML, with its header; an empty field puts the setting back to "
         "its default. Each change is shown before and after first.")
ENDINGS_INFO = ("Saved as one PR to the project's endings file, which applies once you merge it. A sentence you leave "
                "as the factory says it stays the factory's, so a later correction of it reaches you too.")
SETTINGS_INFO = {  # by whether the project has moved
    False: "Saved as one PR to the project's .factory.toml, which applies once you merge it. " + FORMS,
    True: ("A live setting is saved as one commit on the config branch, read by every run that starts after it: no PR, "
           "CI run or deploy. One the code needs is saved as one PR to .factory.toml, which applies once you merge it. "
           + FORMS)}
ELSEWHERE = {"ci": ("CI's settings", "/ci/project"), "deploy": ("Production", "/production/project")}


ENDINGS = "/settings/endings"  # a project's own words for how its runs end (the `endings` settings kind)


def settings_url(project: str, done: dict[str, str] | None = None) -> str:
    return "/settings?" + urlencode({"project": project, **(done or {})})


def endings_url(project: str, done: dict[str, str] | None = None) -> str:
    return ENDINGS + "?" + urlencode({"project": project, **(done or {})})


def section_anchor(title: str) -> str:
    """Where a factory.toml table's part sits on the settings page: what another page links to."""
    return "s-" + title.replace(".", "-")


def shown(value: Any) -> str:
    """A value as a form shows it: yes or no, a list one item per line, a table as JSON."""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if value is None:
        return ""
    if isinstance(value, list) and all(isinstance(v, (str, int)) for v in value):
        return "\n".join(str(v) for v in value)
    if isinstance(value, (dict, list)):
        return json.dumps(value, indent=1, ensure_ascii=False)
    return str(value)


def _control(row: dict[str, Any]) -> str:
    name, value, fid = row["name"], row["value"], "s-" + row["name"].replace(".", "-")
    if row["table"]:
        text = row.get("toml", "")
        return (f'<textarea id="{e(fid)}" name="{e(name)}" class="code" rows="{max(3, text.count(chr(10)) + 2)}" '
                f'placeholder="[{e(name)}] or [[{e(name)}]], then its keys">{e(text)}</textarea>')
    if isinstance(row["default"], bool):
        options = "".join(f'<option value="{w}"{" selected" if shown(value) == w else ""}>{w}</option>'
                          for w in ("yes", "no"))
        return f'<select id="{e(fid)}" name="{e(name)}">{options}</select>'
    if isinstance(row["default"], list):
        text = shown(value)
        return f'<textarea id="{e(fid)}" name="{e(name)}" rows="{max(2, text.count(chr(10)) + 2)}">{e(text)}</textarea>'
    return f'<input type="text" id="{e(fid)}" name="{e(name)}" value="{e(shown(value))}">'


def _where(row: dict[str, Any]) -> str:
    if row["table"]:
        return ("set by the project: its TOML, with its header; empty takes it out" if row["written"] is not None
                else f"its default{': ' + shown(row['default']) if row['default'] else ''}; give its TOML, with its "
                     "header, to set it")
    return "set by the project" if row["written"] is not None else "its default"


def _field(row: dict[str, Any]) -> str:
    key = row["name"].split(".", 1)[-1]  # `lens` is a table of its own: its name is its section
    fid = "s-" + row["name"].replace(".", "-")
    return str(ui_form.field(key, _control(row), help=_where(row),
                             wide=row["table"] or isinstance(row["default"], list), for_id=fid))


def _fixed(row: dict[str, Any], project: str) -> str:
    """A setting this page shows and does not change, with where it changes."""
    section = row["name"].split(".", 1)[0]
    owner = ELSEWHERE.get(section)
    where = (e(row["fixed"]) if row.get("fixed") else
             f'changed on <a href="{owner[1]}?{urlencode({"project": project})}">{e(owner[0])}</a>' if owner
             else "changed by hand")
    return (f'<div><strong>{e(row["name"].split(".", 1)[1] if "." in row["name"] else row["name"])}</strong> '
            f'<span class="note">{_where(row)} · {where}</span><pre>{e(shown(row["value"])) or "—"}</pre></div>')


def _set_by(row: dict[str, Any]) -> str:
    """Who set a live setting last, when and why, in words: what the read says (`set_by`)."""
    said = row.get("set_by")
    return f' <span class="note">· {e(said["words"])}</span>' if said else ""


def section(project: str, title: str, rows: list[dict[str, Any]], form: str, label: str = "", split: str = "") -> str:
    """One section of the file, or of one home when the section splits (`label`: its home's words; `split`: the home's
    key, confighome.CODE or FACTORY, when the section is drawn once per home): its settings as a form (a table as its
    TOML), those another form owns shown. Its anchor is the section's (`s-limits`, what other pages link to), and a split
    section's part adds its home's key (`s-sdlc-factory`): never words, so an id has no space."""
    changeable = [r for r in rows if r["writable"]]
    fixed = "".join(_fixed(r, project) for r in rows if not r["writable"])
    body = ""
    if changeable and form:
        hidden = (f'<input type="hidden" name="project" value="{e(project)}">'
                  f'<input type="hidden" name="form" value="{e(form)}">')
        submit = ui_form.sticky_actions('<button type="submit">Review changes…</button>')
        body += (f'<form method="post" action="/act/settings-set" class="settings-form" data-dirty>{hidden}'
                 f'{ui_form.form_grid([_field(r) for r in changeable])}{submit}</form>')
    elif changeable:
        body += empty("Sign in with the link <code>factory engine desk</code> prints to change them.")
    who = "".join(f'<p class="note"><code>{e(r["name"])}</code>{_set_by(r)}</p>' for r in rows if r.get("set_by"))
    head = f"[{title}]" + (f" · {label}" if label else "")
    return part(head, body + fixed + who, anchor=section_anchor(f"{title}-{split}" if split else title))


def history_spec(project: str) -> ui_list.Spec[dict[str, Any]]:
    """The history as a list: newest first, paged by the list's own paging and its page size (`per`)."""
    return ui_list.Spec(settings_url(project), name=lambda c: str(c["title"]), groupings=(ui_list.ONE_LIST,),
                        sorts=(ui_list.Sort("when", "When", lambda c: datetime.fromisoformat(c["when"]).timestamp()),))


def _undo(project: str, change: dict[str, Any], form: str) -> str:
    """A change's undo button (through its confirm), or why it can't be undone, linking the change to undo first."""
    if change["undo"]:
        first = (f' <a href="#c-{e(change["blocked_by"][:12])}">That change</a>' if change["blocked_by"] else "")
        return f'<span class="note">{e(change["undo"])}.{first}</span>'
    if not form:
        return ""
    return confirm_button("config-revert", {"project": project, "commit": change["sha"]}, f"Undo {change['title']}…",
                          quiet=True)


def history(project: str, found: dict[str, Any] | None, args: Mapping[str, str], form: str) -> str:
    """The config branch's changes, newest first: when, the change, who and why, and its undo; the commit, its files
    and its run folded under each. On a phone the fold's columns drop, so When, Change and the button fit."""
    if found is None:
        return ""
    if not found["moved"]:
        move = (actions(confirm_button("act", {"project": project, "act": "settings.change", "in.kind": "move"},
                                       "Move them to the config branch…")) if form else "")
        return part("History", empty(e(found["empty"]), move), anchor="history")
    changes = found["changes"]
    state = ui_list.State.read(history_spec(project), args)
    page = state.paged(changes)
    rows = []
    for _, shown in page.bands:
        for c in shown:
            run = (link(run_url_of(project, c["process"], c["run"]), c["run"]) if c["process"] else
                   e(c["run"] or "—"))  # a run this engine did not record (another machine's) is named, not linked
            fold = ui.facts([("Commit", f'<code>{e(ui_fmt.commit(c["sha"]))}</code>'),
                             ("Files", ", ".join(f"<code>{e(p)}</code>" for p in c["paths"]) or "—"),
                             ("Settings", ", ".join(f"<code>{e(n)}</code>" for n in c["settings"]) or "—"),
                             ("Run", run)])
            who = e(c["who"] or "—") + (f'<div class="note">{e(c["why"])}</div>' if c["why"] else "")
            rows.append(ui.Fold([f'<span id="c-{e(c["sha"][:12])}">{e(c["day"])}</span>', e(c["title"]), who,
                                 _undo(project, c, form)], fold, c["title"], key=c["sha"]))
    table = ui.table([Col("When"), Col("Change"), Col("Who and why", phone=False), Col("")], rows)
    note = f'<p class="note">{e(found["empty"])}</p>' if found["empty"] else ""
    if not changes and found.get("problem"):  # a clone that never had the branch: its problem, at the top of the
        return ""  # page (branch_problem), is all there is
    return part("History", note + table + ui.table_footer(state, page, "change", ()), anchor="history")


def branch_problem(found: dict[str, Any] | None) -> str:
    """The config branch's problem (the `config-history` read's), read before anything else on the page, in the read's
    own heading and words, as every face shows them: a problem that refuses live saves fails; one whose saves still
    land waits."""
    if not found or not (problem := found.get("problem")):
        return ""
    return alert("failed" if problem["saves_refused"] else "waiting", problem["heading"], e(problem["said"]))


WAITS_INFO = ("How long runs of this project wait for a person (a decision, an agent's question, a pause), by flow and "
              "step, over the history the engine keeps, and whether a reminder helped: answered within one gap of it. "
              f"Whether a person is reminded is “{factory_config.WRITABLE_FACTS['waits.remind'].label}” above; the gap "
              f"is “{factory_config.WRITABLE_FACTS['waits.remind_after_seconds'].label}”, or derived from these waits "
              "when it is empty.")


def waits_part(waits: dict[str, Any] | None, error: str) -> str:
    """The `waits` read (ops.wait_report): how long runs waited for a person, by flow and step, the reminders sent and
    whether they helped. A read that failed says why, never "none"."""
    if waits is None:
        body = f"<p>{unread(error or 'the waits could not be read')}</p>"
    elif not waits["rows"]:
        body = '<p class="note">No run of this project has waited for a person in the history the engine keeps.</p>'
    else:
        rows = [[e(r["flow"]), e(r["step"]), str(r["waits"]), took(r["median"]) if r["waits"] else "—",
                 took(r["longest"]) if r["waits"] else "—", str(r["reminders"]),
                 f'{r["helped"]} of {r["helped"] + r["not_helped"]}' if r["helped"] + r["not_helped"] else "—"]
                for r in waits["rows"]]
        body = ((lede(e(waits["says"][:1].upper() + waits["says"][1:]) + ".") if waits["says"] else "")  # the finding first
                + table([Col("Flow"), Col("Step"), Col("Answered", num=True), Col("Median", num=True),
                         Col("Longest", num=True), Col("Reminders", num=True), Col("Helped", num=True)], rows))
    return part("How long runs wait for you", body, info(WAITS_INFO), anchor="waits")


def settings_page(settings: EngineSettings, project: str, view: dict[str, Any] | None, error: str, form: str,
                  done: str, workflow: str = "", found: dict[str, Any] | None = None,
                  args: Mapping[str, str] | None = None, waits: dict[str, Any] | None = None,
                  waits_error: str = "") -> str:
    """`waits`: the `waits` read (ops.wait_report), or None with `waits_error` saying why it could not be read."""
    title = f"{project_label(project)} · Settings"
    top = branch_problem(found)
    if view is None:  # a branch whose kind refuses every read is the cause the settings read refused with: said once
        cause = (found or {}).get("problem") or {}
        unread = "" if cause.get("reads_refused") else alert("failed", "Not read", e(error))
        return layout(title, "/projects", settings, None, top + unread, project=project, tab="settings")
    rows, moved = view["settings"], bool(view.get("moved"))
    note = top + (change_started(workflow=workflow) if done in ("settings-set", "config-revert") else "")
    set_here = sum(1 for r in rows if r["written"] is not None)
    where = f"{view['ref']} and {confighome.BRANCH}" if moved else view["ref"]
    body = note + lede(f"{plural(len(rows), 'setting')} on {e(where)}: {set_here} set by the project, the rest "
                       f"their defaults.") + info(SETTINGS_INFO[moved])
    for title_, group in groupby(rows, key=lambda r: r["name"].rpartition(".")[0] or r["name"]):
        listed = list(group)
        homes = sorted({r["home"] for r in listed})
        if moved and len(homes) > 1:  # a section that splits: one form per home, so no save mixes them
            for home in homes:
                body += section(project, title_, [r for r in listed if r["home"] == home], form,
                                confighome.LABELS[home], split=home)
        else:
            body += section(project, title_, listed, form, listed[0]["label"] if moved and listed else "")
    body += history(project, found, args or {}, form)
    body += waits_part(waits, waits_error)
    body += part("How runs end, in your words", f'<p>Every sentence a run can end with, and the project\'s own words '
                 f'for any of them: <a href="{e(endings_url(project))}">read and change them</a>.</p>')
    return layout(title, "/projects", settings, None, body, project=project, tab="settings")


def endings_page(settings: EngineSettings, project: str, view: dict[str, Any] | None, error: str, form: str,
                 done: str, workflow: str = "") -> str:
    """Every sentence the project's runs can end with (the `endings` read), each reworded for the project there and a
    sentence of its own added: the `endings-set` action, one PR, as every setting of the project is changed."""
    from engine.desk import design_page

    title = f"{project_label(project)} · How runs end"
    if view is None:
        return layout(title, "/projects", settings, None, alert("failed", "Not read", e(error)), project=project,
                      tab="settings")
    note = change_started(workflow=workflow) if done == "endings-set" else ""
    own = sum(1 for k in view["kinds"] if k["own"])
    body = (note + lede(f"{plural(len(view['kinds']), 'sentence')} a run can end with; {own} in the project's own "
                        f"words ({e(view['file'])}).") + info(ENDINGS_INFO)
            + design_page.endings(view, project, form))
    if not form:
        body += empty("Sign in with the link <code>factory engine desk</code> prints to change them.")
    return layout(title, "/projects", settings, None, body, project=project, tab="settings")
