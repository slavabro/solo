"""`tailnet`: services of a `compose` piece published on this machine's tailnet name over HTTPS (`tailscale serve`),
each on its own port, so one machine serves many systems. The entry without `https` is served at the part's address
(a production instance's, at its port: `factory machine setup … --url https://<machine>.<tailnet>.ts.net:8500`, else
its environment's `url`); the others on the port they name. Setup's check refuses an address that names another
machine and a port that already serves something else; teardown takes off only the ports that serve this part."""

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


class Tailnet:
    name = "tailnet"
    keys = {
        "compose": "the compose piece whose published ports it serves (listed before it)",
        "serve": "what it publishes: a list of { service, port, https }; port is the container's, https the tailnet "
                 "port it is served on (left out on one entry: the part's address)",
    }

    def parse(self, raw: dict[str, Any], where: str, before: dict[str, Piece]) -> dict[str, Any]:
        known(raw, self.keys, where)
        inside = text(raw, "compose", where, required=True)
        if inside not in before or before[inside].kind != compose.Compose.name:
            raise MachineError(f"{where}.compose: {inside!r} is not a compose piece listed before it")
        entries = raw.get("serve")
        if not isinstance(entries, list) or not entries:
            raise MachineError(f"{where}.serve: a list of {{ service, port, https }}, at least one")
        serve, seen = [], set()
        for i, entry in enumerate(entries):
            at = f"{where}.serve[{i}]"
            if not isinstance(entry, dict):
                raise MachineError(f"{at}: a table {{ service, port, https }}")
            known(entry, {"service": "", "port": "", "https": ""}, at)
            port, https = entry.get("port"), entry.get("https")
            if not _port(port):
                raise MachineError(f"{at}.port: the container's port, 1-65535")
            if https is not None and not _port(https):
                raise MachineError(f"{at}.https: the tailnet port it is served on, 1-65535")
            if https in seen:
                raise MachineError(f"{at}: " + (f"https {https} is served twice" if https else
                                                "only one entry is served at the part's address (no https)"))
            seen.add(https)
            serve.append({"service": text(entry, "service", at, required=True), "port": port, "https": https})
        return {"compose": inside, "serve": serve}

    def steps(self, piece: Piece, direction: str, part: Part, host: Host) -> list[Step]:
        s = piece.settings
        if direction == SETUP:
            what = ", ".join(_says(e, part) for e in s["serve"])
            return [Step("check", f"on the tailnet; free for this part: {what}", _check(piece, part), piece.name),
                    Step("start", f"tailscale serve {what}", _serve(piece, part), piece.name)]
        return [Step("stop", f"tailscale serve off: {', '.join(_says(e, part) for e in s['serve'])} (only where it "
                             "serves this part)", _unserve(piece, part), piece.name)]


def _port(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 < value <= LAST_PORT


def _says(entry: dict[str, Any], part: Part) -> str:
    try:
        https: int | str = _https(entry, part)
    except StepFailed:  # said by the check, which refuses it
        https = "the address's port"
    return f"https {https} → {entry['service']}:{entry['port']}"


def _address(part: Part) -> tuple[str, int]:
    """The part's address as (host, port): the one setup gives a production instance (`Part.options["address"]`)."""
    url = part.options.get("address", "")
    if not url:
        raise StepFailed(f"{part.id} has no address (a production instance's): give every serve entry its https port")
    got = urlsplit(url)
    if got.scheme != "https" or not got.hostname:
        raise StepFailed(f"{part.id}'s address {url} is not https://<machine>.<tailnet>.ts.net[:port]: the tailnet "
                         "serves https")
    return got.hostname.lower(), got.port or HTTPS


def _https(entry: dict[str, Any], part: Part) -> int:
    return entry["https"] or _address(part)[1]


def _tailscale() -> str:
    return hostos.find_tool("tailscale") or "tailscale"


def _status(host: Host) -> dict[str, Any]:
    done = must(host.run([_tailscale(), "status", "--json"]), "tailscale status (Tailscale logged in: tailscale up)")
    return json.loads(done.out or "{}")


def served(host: Host) -> dict[int, str]:
    """What this machine serves on its tailnet, by https port: the target of each port's root (`http://127.0.0.1:N`),
    or the TCP target it forwards to."""
    done = must(host.run([_tailscale(), "serve", "status", "--json"]), "tailscale serve status")
    raw = json.loads(done.out or "{}") or {}
    out: dict[int, str] = {}
    for port, handler in (raw.get("TCP") or {}).items():
        if handler.get("TCPForward"):
            out[int(port)] = f"tcp://{handler['TCPForward']}"
    for hostport, web in (raw.get("Web") or {}).items():
        root = (web.get("Handlers") or {}).get("/") or {}
        out[int(hostport.rsplit(":", 1)[1])] = root.get("Proxy") or root.get("Path") or root.get("Text") or "something"
    return out


def _published(piece: Piece, part: Part, host: Host, entry: dict[str, Any]) -> str:
    """Where this machine reaches the entry's service, as the compose project published it: `http://127.0.0.1:N`,
    or "" while it publishes none (not started yet, or no checkout)."""
    if part.checkout is None or not host.exists(part.checkout):
        return ""
    stack = part.piece(piece.settings["compose"])
    done = host.run(compose.argv(stack, part, "port", entry["service"], str(entry["port"])), cwd=part.checkout)
    port = done.out.strip().rsplit(":", 1)[-1] if not done.code else ""
    return f"http://127.0.0.1:{port}" if port.isdigit() and port != "0" else ""


def _check(piece: Piece, part: Part):
    def run(host: Host) -> None:
        me = str((_status(host).get("Self") or {}).get("DNSName", "")).rstrip(".").lower()
        if part.options.get("address") and any(not e["https"] for e in piece.settings["serve"]):
            name = _address(part)[0]
            if me and name != me:
                raise StepFailed(f"{part.id}'s address names {name}, and this machine is {me} on the tailnet: "
                                 f"setup --url https://{me}[:port]")
        now = served(host)
        for entry in piece.settings["serve"]:
            port, target = _https(entry, part), _published(piece, part, host, entry)
            if port in now and now[port] != target:
                raise StepFailed(f"https {port} on {me or 'this machine'} already serves {now[port]}: give "
                                 f"{part.id} another port (setup --url …:PORT, or its serve entry's https), or take "
                                 f"that one off (tailscale serve --https={port} off)")
    return run


def _serve(piece: Piece, part: Part):
    def run(host: Host) -> None:
        for entry in piece.settings["serve"]:
            target = _published(piece, part, host, entry)
            if not target:
                raise StepFailed(f"{entry['service']} publishes no port {entry['port']}: is its compose project up?")
            _call(host, ["serve", "--bg", f"--https={_https(entry, part)}", target])
    return run


def _unserve(piece: Piece, part: Part):
    def run(host: Host) -> None:
        now = served(host)
        for entry in piece.settings["serve"]:
            try:
                port = _https(entry, part)
            except StepFailed:  # a part set up before its instance joined: no address says which port is its
                print(f"    {entry['service']}: no address says which https port serves it: left as it is")
                continue
            target = _published(piece, part, host, entry)
            if port not in now:
                continue  # already off
            if target and now[port] != target:
                print(f"    https {port} serves {now[port]}, not {part.id}: left as it is")
                continue
            _call(host, ["serve", f"--https={port}", "off"])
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
