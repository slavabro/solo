"""The one stylesheet and the one script the Desk serves, and its preview too (desk/preview.py): what a look shows is
what the Desk draws. The script carries the live module's browser client and its regions binding
(factory_runtime/live/bindings/web), as the runtime ships them, ahead of the pages' own script, which calls them."""

from __future__ import annotations

import hashlib

from factory_runtime.live.bindings import web

from engine.desk import backlog_pages, pages
from engine.factory import ui, ui_detail, ui_form, ui_frame

STYLE: str = (ui.CSS + ui_frame.FRAME_CSS + ui_form.FORM_CSS + ui_detail.DETAIL_CSS + backlog_pages.STYLE)
SCRIPT: str = str(ui.JS) + web.script(web.REGIONS) + pages.SCRIPT + backlog_pages.SCRIPT
# What a sample draws as an added image's thumbnail (desk/samples.py, design_page.py): a stand-in screenshot, served from
# 'self' (`/sample-picture.svg`) by the Desk and its preview, so a look sees it under the Desk's own policy.
SAMPLE_PICTURE = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">'
    '<rect width="64" height="64" fill="silver"/><rect x="6" y="8" width="52" height="8" fill="gray"/>'
    '<rect x="6" y="22" width="34" height="5" fill="gray"/><rect x="6" y="31" width="44" height="5" fill="gray"/>'
    '<rect x="6" y="44" width="20" height="12" fill="dimgray"/></svg>')
SAMPLE_PICTURE_PATH = "/sample-picture.svg"
# The Desk's icon, the one every page names (pages.document), so no browser asks for a `/favicon.ico` no one answers.
ICON = ('<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 32 32">'
        '<rect width="32" height="32" rx="6" fill="dimgray"/><rect x="8" y="9" width="16" height="3" fill="white"/>'
        '<rect x="8" y="15" width="11" height="3" fill="white"/>'
        '<rect x="8" y="21" width="14" height="3" fill="white"/></svg>')
# Every file the Desk serves by its path, the one table the Desk (server.py) and its preview (preview.py) answer from:
# path -> (body, content type).
FILES: dict[str, tuple[str, str]] = {"/desk.css": (STYLE, "text/css"), "/desk.js": (SCRIPT, "text/javascript"),
                                     SAMPLE_PICTURE_PATH: (SAMPLE_PICTURE, "image/svg+xml"),
                                     pages.ICON_PATH: (ICON, "image/svg+xml")}
# Each file's content, named: a page asks for a file by its path and this (`address`), so the address names the content
# and a browser that holds it never asks again; a new build's file has a new address.
VERSIONS: dict[str, str] = {path: hashlib.sha256(body.encode()).hexdigest()[:16] for path, (body, _) in FILES.items()}
VERSION_KEY = "v"


def address(path: str) -> str:
    """The address a page names a served file by: its path and its content's name."""
    return f"{path}?{VERSION_KEY}={VERSIONS[path]}"


def named(path: str, args: dict[str, str]) -> bool:
    """A request for `path` named the content the Desk holds for it, so its answer can be kept for good."""
    return args.get(VERSION_KEY) == VERSIONS.get(path)
