"""`python -m engine.desk`: serve the Solo Desk where engine.toml's `listen` says (127.0.0.1:8245 by default)
until stopped."""

from __future__ import annotations

import logging
import sys

from engine import settings as settings_mod
from engine.desk.server import Desk, make_server
from engine.factory import install

LOG = logging.getLogger("engine.desk")  # its failure lines, at their level (a print is INFO)


def main() -> int:
    settings = settings_mod.load()
    if problem := settings.address_problem():
        LOG.error("factory desk: not serving: %s (engine.toml)", problem)
        return 1
    host, port = settings.listen_host, settings.listen_port
    install.desk_token()  # made now, so `factory engine status` and the desk agree from the first visit
    desk = Desk()
    try:
        server = make_server(desk, port, host)
    except OSError as e:
        desk.close()
        LOG.error("factory desk: can't listen on %s: %s (listen in engine.toml)", settings.listen, e.strerror)
        return 1
    print(f"factory desk: serving on {settings.listen} as {settings.desk_url}; open the link `factory engine desk` "
          "prints", file=sys.stderr)
    desk.listen()  # the stores' and the worker's change notices, so an open page hears of a change at once
    desk.warm()
    desk.report_self()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        desk.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
