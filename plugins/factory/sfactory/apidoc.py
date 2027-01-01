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
