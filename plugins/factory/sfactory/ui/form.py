"""Inputs, settings and forms: one grid, one field, tick boxes, one sticky action row, the busy state of a submit. Tokens only (sfactory/ui/tokens.py); a
text box is TAP high and SIZES["input"] on a phone (ui.CSS), so no page sizes an input."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from . import html as ui


def field(label: str, control: str, *, help: str = "", wide: bool = False, for_id: str = "") -> str:
    """One labelled setting: its label above, its control (HTML the caller built, carrying `id=for_id`), its help below.
    With `for_id` the label is tied to the control, so tapping it focuses the control and a screen reader names it;
    without, the label is a heading for a group (tick boxes). `wide` takes the row."""
    tag = "label" if for_id else "div"
    target = f' for="{ui.e(for_id)}"' if for_id else ""
    note = f'<span class="help">{ui.e(help)}</span>' if help else ""
    return f'<div class="setting{" wide" if wide else ""}"><{tag}{target}>{ui.e(label)}</{tag}>{control}{note}</div>'


def form_grid(fields: Iterable[str], action: str = "", token_field: str = "", submit: str = "") -> str:
    """Fields in as many columns as fit, one column on a phone, then the submit row. With `action`, a POST form."""
    inner = f'<div class="settings">{"".join(fields)}</div>{submit}'
    if not action:
        return inner
    return f'<form class="settings-form" method="post" action="{ui.e(action)}">{token_field}{inner}</form>'


@dataclass(frozen=True)
class Choice:
    value: str
    name: str
    does: str


def choice_grid(group: str, legend: str, choices: Sequence[Choice], picked: str = "", find: str = "",
                required: bool = False) -> str:
    """Pick one of a few by name and one line of what it does (the add-step page). Radio inputs, so no script to pick.
    `find` (a label, e.g. "Find a step") adds the search box desk.js already serves (`data-filter`): it hides the
    choices that do not match with the `hidden` attribute, which FORM_CSS keeps honoured on a grid cell. `required`:
    the form is not sent until one is picked (several grids of one `group` are one choice)."""
    need = " required" if required else ""
    cells = "".join(
        f'<label class="choice"><input type="radio" name="{ui.e(group)}" value="{ui.e(c.value)}"{need}'
        f'{" checked" if c.value == picked else ""}><span class="choice-name">{ui.e(c.name)}</span>'
        f'<span class="choice-does">{ui.e(c.does)}</span></label>' for c in choices)
    box = (f'<input type="search" class="filter" aria-label="{ui.e(find)}" placeholder="{ui.e(find)}" data-filter="label.choice">'
           if find else "")
    return (f'<fieldset class="choices"><legend>{ui.e(legend)}</legend>{box}'
            f'<div class="choice-grid">{cells}</div></fieldset>')


def checks(group: str, legend: str, items: Sequence[tuple[str, str, bool]], named: bool = False) -> str:
    """Tick boxes (value, word, ticked): one TAP-high row each, the box 20 px, the whole row the target. `named`: each
    item's first part is its own field's name instead of a value of `group` (a form that needs every box ticked)."""
    rows = "".join(f'<label class="check"><input type="checkbox" name="{ui.e(v if named else group)}"'
                   + ("" if named else f' value="{ui.e(v)}"')
                   + f'{" checked" if on else ""}>{ui.e(w)}</label>' for v, w, on in items)
    return f'<fieldset class="checks"><legend>{ui.e(legend)}</legend>{rows}</fieldset>'


def inline_form(action: str, token_field: str, controls: str) -> str:
    """A one-line POST form beside other content (move a step, pick a place): its controls TAP high."""
    return f'<form class="inline" method="post" action="{ui.e(action)}">{token_field}{controls}</form>'


def add_link(href: str, label: str) -> str:
    """"+ Add …": a quiet link that adds a thing where it shows, TAP high."""
    return f'<a class="add" href="{ui.e(href)}">+ {ui.e(label)}</a>'


def danger_zone(body: str) -> str:
    """The destructive action of a panel or form (remove, delete), set apart below a rule."""
    return f'<div class="danger-zone">{body}</div>'


def pending_changes(head: str, items: Iterable[str], actions: str) -> str:
    """Changes made but not yet published (the flow designer's draft): a sticky bar with how many, the list folded,
    and its actions (Review, Publish, Discard). `head` and `items` are HTML the caller escaped."""
    return (f'<section class="pending" aria-label="Changes not published"><div class="pending-head">{head}{actions}'
            f'</div><details><summary>Show the changes</summary><ul class="plain">{"".join(items)}</ul></details>'
            f'</section>')


def sticky_actions(*buttons: str) -> str:
    """The submit row of a long form: stays in view, above the phone's bottom bar."""
    return f'<div class="sticky-actions">{"".join(buttons)}</div>'


@dataclass(frozen=True)
class ImagesState:
    """What the part shows drawn on the server: nothing on a real page (the script adds rows); a sample's images, drop
    target and refusal, so a look sees the states the script makes, from the same markup."""
    added: tuple[tuple[str, str], ...] = ()  # (name, thumbnail src from 'self')
    dropping: bool = False
    refused: str = ""  # a refusal's words, drawn as the script draws one (`note refused`)


@dataclass(frozen=True)
class ImagesWords:
    """What the part says, from the owner of the images' rules (engine/attachments.py `words`), no action named in it:
    the room as a person reads a file's size, and the refusals the script says, `{name}` filled in by it."""
    room: str  # "1.5 MB"
    wrong_type: str  # "{name}: only … images can be added."
    too_big: str  # "{name} does not fit: …"
    too_many: str = ""  # "{name}: no more than … images can be added at once."


def _row(name: str, src: str) -> str:
    """One added image: thumbnail, name, Remove. The `<template>` the script clones is this row, empty."""
    return (f'<li class="images-row"><img class="images-thumb" src="{ui.e(src)}" alt="">'
            f'<span class="images-name">{ui.e(name)}</span>'
            '<button type="button" class="images-remove secondary">Remove</button></li>')


def images_field(name: str, label: str, help: str, room: int, types: Sequence[str], words: ImagesWords,
                 shown: ImagesState = ImagesState(), box: bool = False, most: int | None = None) -> str:
    """An `images` input: label, help (the given help, then how to add one and the room), a small "+", a status line
    and the list of added images. One hidden field holds the value. The script (ui JS) adds from pick, from a drop on
    the part or on the form's words box (its textarea, named by its label in what it says) and from a paste into it,
    through one path; clones `_row` from the part's `<template>` for each; sets the part's `dropping` class while a file
    is dragged over; checks each against `room` (base64 bytes, with the typed words) and the count against `most`
    (when given), saying a refusal in `words` with the status line marked `refused`; and catches a file dropped
    elsewhere on the page. `box`: the form has a words box the help names. Without script the control is absent and
    the form still sends words."""
    add = "Add one with +, or drop or paste it on the box." if box else "Add one with +, or drop it here."
    how = (f"{help.rstrip('.')}. " if help else "") + f"{add} Up to about {words.room} in all."
    say = shown.refused or ("Drop the image here to add it." if shown.dropping else "")
    mark = " refused" if shown.refused else ""
    return field(label, (
        f'<div class="images-field{" dropping" if shown.dropping else ""}" data-images data-room="{room}" '
        f'data-types="{ui.e(",".join(types))}" data-says-type="{ui.e(words.wrong_type)}" '
        f'data-says-big="{ui.e(words.too_big)}"'
        + (f' data-most="{most}" data-says-many="{ui.e(words.too_many)}"' if most is not None else "") + '>'
        f'<input type="hidden" name="{ui.e(name)}" value="">'
        '<button type="button" class="images-add quiet" aria-label="Add an image">+</button>'
        f'<input type="file" class="images-pick" accept="{ui.e(",".join(types))}" multiple hidden>'
        f'<span class="note{mark}" role="status" aria-live="polite" data-images-say>{ui.e(say)}</span>'
        f'<template>{_row("", "")}</template>'
        f'<ul class="images-list">{"".join(_row(n, src) for n, src in shown.added)}</ul></div>'), help=how, wide=True)


FORM_CSS = """
form.settings-form{margin:0 0 var(--space-m)}
.settings{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:var(--space-m) var(--space-l);
margin:var(--space-xs) 0}
.setting{display:flex;flex-direction:column;gap:var(--space-xs);min-width:0}
.setting.wide{grid-column:1/-1}
.setting>label,.setting>div:first-child{font-size:var(--size-note);color:var(--muted)}
.setting select,.setting input[type=text],.setting textarea{width:100%}
.setting .help{font-size:var(--size-label);color:var(--muted);max-width:60ch}
fieldset.choices{border:0;padding:0;margin:0 0 var(--space-m)}
fieldset.choices legend{font-size:var(--size-label);font-weight:600;color:var(--muted);margin-bottom:var(--space-s)}
.choice-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:var(--space-s)}
label.choice{display:grid;grid-template-columns:auto 1fr;gap:2px var(--space-s);align-items:start;
padding:var(--space-s) var(--space-m);border:1px solid var(--border);border-radius:var(--radius);cursor:pointer;
background:var(--card);min-height:var(--tap)}
label.choice:has(input:checked){border-color:var(--ink)}
label.choice input{grid-row:1/3}
label.choice[hidden]{display:none}
.choice-name{font-weight:600}
.choice-does{font-size:var(--size-note);color:var(--muted);grid-column:2}
.sticky-actions{position:sticky;bottom:0;display:flex;flex-wrap:wrap;align-items:center;gap:var(--space-m);
padding:var(--space-m) 0;background:var(--bg);border-top:1px solid var(--border)}
fieldset.checks{border:0;padding:0;margin:0}
fieldset.checks legend{font-size:var(--size-note);color:var(--muted)}
label.check{display:flex;gap:var(--space-s);align-items:center;min-height:var(--tap)}
label.check input{width:20px;height:20px}
form.inline{display:inline-flex;flex-wrap:wrap;align-items:center;gap:var(--space-xs);margin:0}
form.inline select,form.inline button{min-height:var(--tap)}
a.add{display:inline-flex;align-items:center;min-height:var(--tap);font-size:var(--size-note)}
.danger-zone{margin-top:var(--space-m);padding-top:var(--space-s);border-top:1px solid var(--border)}
section.pending{position:sticky;top:0;z-index:20;background:var(--card);border:1px solid var(--ink);
border-radius:var(--radius);padding:var(--space-s) var(--space-m);margin-bottom:var(--space-m)}
.pending-head{display:flex;flex-wrap:wrap;align-items:center;gap:var(--space-s) var(--space-m)}
button[aria-busy="true"]::before{content:"";display:inline-block;width:.8em;height:.8em;margin-right:.45em;
vertical-align:-.1em;border:2px solid currentColor;border-right-color:transparent;border-radius:50%;
animation:spin .8s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}
@media (prefers-reduced-motion:reduce){button[aria-busy="true"]::before{animation:none;border-right-color:currentColor}}
@media (max-width:900px){.sticky-actions{bottom:var(--top-height)}}
@media (max-width:640px){.settings{grid-template-columns:1fr}}
.setting:has(>.images-field){display:none}
.setting:has(>.images-field.ready){display:flex}
.images-field{display:flex;flex-wrap:wrap;align-items:center;gap:var(--space-xs) var(--space-s);border-radius:var(--radius)}
.images-add{min-width:var(--tap);min-height:var(--tap);padding:0 var(--space-s);line-height:1;flex:none}
.images-field>.note{flex:1 1 12em;min-width:0}
.images-field>.note.refused{color:var(--ink);background:color-mix(in srgb,var(--warn) 18%,var(--card));
padding:2px var(--space-xs);border-radius:var(--radius)}
.images-field>.note.refused::before{content:"⚠ "}
.images-list{list-style:none;margin:0;padding:0;display:flex;flex-wrap:wrap;gap:var(--space-s);flex-basis:100%}
.images-list:empty{display:none}
.images-row{display:flex;align-items:center;gap:var(--space-s);max-width:100%;min-width:0;
border:1px solid var(--border);border-radius:var(--radius);padding:2px 2px 2px var(--space-xs);background:var(--card)}
.images-thumb{width:32px;height:32px;object-fit:cover;flex:none}
.images-name{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0;max-width:16em;
font-size:var(--size-note)}
.images-remove{min-height:var(--tap);flex:none}
.images-field.dropping{outline:2px dashed var(--ink);outline-offset:4px}
form:has(textarea) .images-field.dropping{outline:none}
form:has(.images-field.dropping) textarea{outline:2px dashed var(--ink);outline-offset:2px}
"""
