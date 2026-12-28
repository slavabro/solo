"""`factory gh ARGS…`: a `gh` write to the project's GitHub tracker as a flow run (the catalog's gh.run).

The hook in every session routes such a write here; typed by hand it is the same. The arguments are `gh`'s own and
reach it as given, but for a file gh would read: the run never has gh read a file, so this, on the caller's machine
with the caller's rights, sends that one file's text as standard input in its place (`--body-file -`, `-F body=@-`;
around/github.py `through_stdin`). It sends them, the folder it is in and, when a word is one of gh's own words for
reading standard input (`-`, or a word ending in `=-` or `@-`), what it was given on stdin; it waits for the run to end
through engine.act and prints what `gh` printed, on the streams it printed them, and exits with its exit. A refusal (a
read, another subject, another repo, a tracker that is not GitHub, one of gh's own variables for its repo, host or
identity set here, which the engine's gh would not see) or an engine that cannot be reached says why and exits 1.
Reference: docs/factory-sdlc.md.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from ..config import Config

USAGE = "usage: factory gh ARGS…  (a gh write to the project's GitHub tracker, run as a recorded flow run)"


def _words(said: object) -> str:
    """An answer's error in words: the engine's refusal is {"code", "message"}, a run's end is text."""
    return str(said.get("message") or said) if isinstance(said, dict) else str(said or "")


def main(argv: list[str], cfg: Config) -> int:
    from .. import engine

    if not argv:
        print(USAGE, file=sys.stderr)
        return 2
    if argv[0] in ("-h", "--help"):
        print(USAGE)
        return 0
    from .around import github

    if named := [n for n in github.ENVIRONMENT if os.environ.get(n)]:
        print(f"factory gh: {', '.join(named)} is set here, which points gh at another repo, host or identity than the "
              f"engine runs it as: unset it, or run the command with gh itself", file=sys.stderr)
        return 1
    argv, path = github.through_stdin(argv)
    given = {"argv": json.dumps(argv), "cwd": str(Path.cwd())}
    if path:
        try:
            given["stdin"] = (Path.cwd() / Path(path).expanduser()).read_text()
        except (OSError, UnicodeDecodeError) as e:
            print(f"factory gh: could not read {path}: {getattr(e, "strerror", None) or e}", file=sys.stderr)
            return 1
    elif any(github.STDIN.search(w) for w in argv):
        given["stdin"] = sys.stdin.read()
    try:
        got = engine.act(cfg.project, "gh.run", given, wait=True)
    except SystemExit as e:  # no engine installed, or no answer from it: engine.act says which
        print(f"factory gh: {e}", file=sys.stderr)
        return 1
    step = next((o for o in reversed(got.get("outputs") or []) if o.get("step") == "run"), None)
    if step is None:
        print(f"factory gh: {_words(got.get('error')) or 'the run left nothing'}", file=sys.stderr)
        return 1
    try:
        record = json.loads(step.get("summary") or "")
    except ValueError:  # refused before gh ran: the step's ending says why (`why`, the one reader's: runlog.why)
        record = None
    if not isinstance(record, dict) or "exit" not in record:
        print(f"factory gh: {(step.get('why') or {}).get('text') or step.get('summary') or _words(got.get('error'))}", file=sys.stderr)
        return 1
    sys.stdout.write(record.get("stdout") or "")
    sys.stderr.write(record.get("stderr") or "")
    return int(record["exit"])
