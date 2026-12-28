"""The one stylesheet and the one script the Desk serves, and its preview too (desk/preview.py): what a look shows is
what the Desk draws. The script carries the live module's browser client and its regions binding
(factory_runtime/live/bindings/web), as the runtime ships them, ahead of the pages' own script, which calls them."""

from __future__ import annotations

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
