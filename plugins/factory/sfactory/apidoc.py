"""The engine's API as a document: rendered from the table's own answer (`GET /api/v1/`, engine/api.py), never
written by hand. `factory doc show api` prints it."""

from __future__ import annotations

from typing import Any


def _table(rows: list[dict[str, Any]], first: str, second: str) -> list[str]:
    """`second` heads the `required` column: for an option or a field the caller must send it, for an answer's key it
    is always there."""
    if not rows:
        return ["None.", ""]
    out = [f"| {first} | {second} | What it is |", "|---|---|---|"]
    out += [f"| `{r['name']}` | {'yes' if r['required'] else 'no'} | {r['says']} |" for r in rows]
    return out + [""]


def render(table: dict[str, Any]) -> str:
    """The table as Markdown: its topics, then each topic's reads (options, answer, example) and actions (fields,
    example), in the table's order."""
    out = ["# The engine's API", "",
           "Generated from the engine's one table (engine/api.py). `factory engine get / topic=<id>` or "
           "`entry=<name>` answers the same as data; every read is `factory engine get PATH key=value`, every action "
           "`factory engine do ACTION key=value [--preview]`, or the API at `/api/v1` with a token.", "",
           "| Topic | What it covers |", "|---|---|"]
    out += [f"| [{t['id']}](#{t['id']}) | {t['says']} |" for t in table["topics"]]
    out.append("")
    for t in table["topics"]:
        out += [f"## {t['id']}", "", t["says"], ""]
        for r in (r for r in table["reads"] if r["topic"] == t["id"]):
            answer = r["answer"]
            out += [f"### `{r['name']}`: GET {r['path']}", "", r["says"], "", "Options:", ""]
            out += _table(r["options"], "Option", "Required")
            out += ["Answer" + (", a list of items with these keys:" if answer["many"] else ":"), ""]
            out += _table(answer["keys"], "Key", "Always there")
            out += ["Example:", "", f"    {r['example']['cli']}", ""]
        for a in (a for a in table["actions"] if a["topic"] == t["id"]):
            out += [f"### `{a['name']}`: POST {a['path']}", "",
                    a["says"] + (" It previews first (POST …/preview)." if a["preview"] else ""), "", "Fields:", ""]
            out += _table(a["fields"], "Field", "Required")
            out += ["Example:", "", f"    {a['example']['cli']}", ""]
        for x in (x for x in table["streams"] if x["topic"] == t["id"]):
            out += [f"### stream `{x['name']}`: GET {x['path']}", "", x["says"], ""]
    return "\n".join(out)
