"""`tailnet`: services of a `compose` piece published at the part's address on this machine's tailnet name over HTTPS
(`tailscale serve`), one service per path. A system has one address, so one port of the machine: its other services
are paths under it (`/` the app, `/temporal` its workflow UI, which sees the whole path and so is told its base
path), and one machine serves many systems, each on its own port. The address is a production instance's (`factory machine setup … --url https://<machine>.<tailnet>.ts.net:8500`,
else its environment's `url`). Setup's check refuses an address that names another machine and a port that already
serves anything that is not this part's; teardown takes off only this part's paths."""

from __future__ import annotations

import getpass
import json
from typing import Any
from urllib.parse import urlsplit

from ... import hostos
from ..core import SETUP, Host, MachineError, Part, Piece, Step, StepFailed, known, must, text
from . import compose

HTTPS = 443  # source: RFC 9110 §4.2.2 (the port an https:// address without one names)
LAST_PORT = 65535  # source: RFC 9293 §3.1 (a TCP port is 16 bits)
ROOT = "/"


class Tailnet:
    name = "tailnet"
    keys = {
        "compose": "the compose piece whose published ports it serves (listed before it)",
        "serve": "what it publishes at the part's address: a list of { service, port, path }; port is the container's, "
                 "path where it is served under the address (default /)",
    }

    def parse(self, raw: dict[str, Any], where: str, before: dict[str, Piece]) -> dict[str, Any]:
        known(raw, self.keys, where)
        inside = text(raw, "compose", where, required=True)
        if inside not in before or before[inside].kind != compose.Compose.name:
            raise MachineError(f"{where}.compose: {inside!r} is not a compose piece listed before it")
        entries = raw.get("serve")
        if not isinstance(entries, list) or not entries:
            raise MachineError(f"{where}.serve: a list of {{ service, port, path }}, at least one")
        serve, paths = [], set()
        for i, entry in enumerate(entries):
            at = f"{where}.serve[{i}]"
            if not isinstance(entry, dict):
                raise MachineError(f"{at}: a table {{ service, port, path }}")
            known(entry, {"service": "", "port": "", "path": ""}, at)
            port = entry.get("port")
            if isinstance(port, bool) or not isinstance(port, int) or not 0 < port <= LAST_PORT:
                raise MachineError(f"{at}.port: the container's port, 1-{LAST_PORT}")
            path = text(entry, "path", at, default=ROOT)
            if not path.startswith(ROOT) or (path != ROOT and path.endswith("/")) or " " in path:
                raise MachineError(f"{at}.path: where it is served under the address, from /, e.g. /temporal")
            if path in paths:
                raise MachineError(f"{at}.path: {path} is served twice")
            paths.add(path)
            serve.append({"service": text(entry, "service", at, required=True), "port": port, "path": path})
        return {"compose": inside, "serve": serve}

    def steps(self, piece: Piece, direction: str, part: Part, host: Host) -> list[Step]:
        what = ", ".join(f"{_where(part)}{e['path']} → {e['service']}:{e['port']}" for e in piece.settings["serve"])
        if direction == SETUP:
            return [Step("check", f"on the tailnet; the address's port is free or this part's: {what}",
                         _check(piece, part), piece.name),
                    Step("start", f"tailscale serve {what}", _serve(piece, part), piece.name)]
        return [Step("stop", f"tailscale serve off: {what} (only what serves this part)", _unserve(piece, part),
                     piece.name)]


def _where(part: Part) -> str:
    """The address as the dry run says it."""
    try:
        host, port = address(part)
    except StepFailed:  # said by the check, which refuses it
        return "(no address)"
    return f"{host}:{port}"


def address(part: Part) -> tuple[str, int]:
    """The part's address as (host, port): a production instance's, as setup gives it (`Part.options["address"]`)."""
    url = part.options.get("address", "")
    if not url:
        raise StepFailed(f"{part.id} has no address: only a production instance has one (its environment's url, or "
                         "setup --url)")
    got = urlsplit(url)
    if got.scheme != "https" or not got.hostname or got.path not in ("", ROOT):
        raise StepFailed(f"{part.id}'s address {url} is not https://<machine>.<tailnet>.ts.net[:port]: the tailnet "
                         "serves https, one port per system, its services as paths under it")
    return got.hostname.lower(), got.port or HTTPS


def _tailscale() -> str:
    return hostos.find_tool("tailscale") or "tailscale"


def served(host: Host) -> dict[int, dict[str, str]]:
    """What this machine serves on its tailnet: by port, each path's target (`http://127.0.0.1:N`); a port that
    forwards TCP has one entry under "" (its target `tcp://…`)."""
    done = must(host.run([_tailscale(), "serve", "status", "--json"]), "tailscale serve status")
    raw = json.loads(done.out or "{}") or {}
    out: dict[int, dict[str, str]] = {}
    for port, handler in (raw.get("TCP") or {}).items():
        if handler.get("TCPForward"):
            out.setdefault(int(port), {})[""] = f"tcp://{handler['TCPForward']}"
    for hostport, web in (raw.get("Web") or {}).items():
        handlers = out.setdefault(int(hostport.rsplit(":", 1)[1]), {})
        for path, h in (web.get("Handlers") or {}).items():
            handlers[path] = h.get("Proxy") or h.get("Path") or h.get("Text") or "something"
    return out


def _published(piece: Piece, part: Part, host: Host, entry: dict[str, Any]) -> str:
    """Where this machine reaches the entry's service, as the compose project published it: `http://127.0.0.1:N`
    and its path (tailscale serve takes the path off a request and puts the target's on: the service sees the whole
    path, so it is told its base path), or "" while it publishes none (not started yet, or no checkout)."""
    if part.checkout is None or not host.exists(part.checkout):
        return ""
    stack = part.piece(piece.settings["compose"])
    done = host.run(compose.argv(stack, part, "port", entry["service"], str(entry["port"])), cwd=part.checkout)
    port = done.out.strip().rsplit(":", 1)[-1] if not done.code else ""
    path = entry["path"] if entry["path"] != ROOT else ""
    return f"http://127.0.0.1:{port}{path}" if port.isdigit() and port != "0" else ""


def _mine(piece: Piece, part: Part, host: Host) -> dict[str, str]:
    """This part's paths and the target each would have now ("" while its service publishes no port)."""
    return {e["path"]: _published(piece, part, host, e) for e in piece.settings["serve"]}


def _strangers(now: dict[str, str], mine: dict[str, str]) -> dict[str, str]:
    """What the port serves that is not this part's: a path it doesn't serve, or one pointing elsewhere."""
    return {p: t for p, t in now.items() if p not in mine or (mine[p] and t != mine[p])}


def _check(piece: Piece, part: Part):
    def run(host: Host) -> None:
        name, port = address(part)
        status = must(host.run([_tailscale(), "status", "--json"]), "tailscale status (logged in: tailscale up)")
        me = str((json.loads(status.out or "{}").get("Self") or {}).get("DNSName", "")).rstrip(".").lower()
        if me and name != me:
            raise StepFailed(f"{part.id}'s address names {name}, and this machine is {me} on the tailnet: setup "
                             f"--url https://{me}[:port]")
        others = _strangers(served(host).get(port, {}), _mine(piece, part, host))
        if others:
            said = ", ".join(f"{p or 'tcp'} → {t}" for p, t in sorted(others.items()))
            raise StepFailed(f"https {port} on {me or 'this machine'} already serves {said}: one port is one system's. "
                             f"Give {part.id} another (setup --url https://{name}:PORT), or take that one off "
                             f"(tailscale serve --https={port} off)")
    return run


def _serve(piece: Piece, part: Part):
    def run(host: Host) -> None:
        port = address(part)[1]
        for entry in piece.settings["serve"]:
            target = _published(piece, part, host, entry)
            if not target:
                raise StepFailed(f"{entry['service']} publishes no port {entry['port']}: is its compose project up?")
            _call(host, ["serve", "--bg", f"--https={port}", f"--set-path={entry['path']}", target])
    return run


def _unserve(piece: Piece, part: Part):
    def run(host: Host) -> None:
        try:
            port = address(part)[1]
        except StepFailed:  # a part set up before its instance joined: no address says which port is its
            print(f"    {part.id}: no address says which port serves it: left as it is")
            return
        now, mine = served(host).get(port, {}), _mine(piece, part, host)
        for path, target in sorted(now.items()):
            if path not in mine:
                continue
            if mine[path] and target != mine[path]:
                print(f"    https {port}{path} serves {target}, not {part.id}: left as it is")
                continue
            _call(host, ["serve", f"--https={port}", f"--set-path={path}", "off"])
    return run


def _call(host: Host, args: list[str]) -> None:
    """`tailscale serve …`; where tailscaled (run as root) refuses this user, it is made tailscaled's operator once."""
    done = host.run([_tailscale(), *args])
    if done.code and "ccess denied" in done.err + done.out:
        user = getpass.getuser()
        print(f"    tailscale refuses {user}: making {user} its operator (sudo)")
        must(host.run(["sudo", _tailscale(), "set", f"--operator={user}"], tty=True),
             f"sudo tailscale set --operator={user}")
        done = host.run([_tailscale(), *args])
    must(done, f"tailscale {' '.join(args)}")
