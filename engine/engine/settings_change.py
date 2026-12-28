"""The one way a face changes a project's settings and flows (CLAUDE.md rule 9): the Settings tab, the Tasks page, CI's
settings, the delivery policy, a template override, an undo and the move each check and preview the change themselves,
then call `change`, which starts the catalog's `settings.change` action (its flow commits on the config branch, or opens
the PR for a code-home setting: sfactory/settingskinds.py); the flow editor calls `flow_change`, which starts
`flow.change` (its flow commits the flow on the config branch: sfactory/flowsteps.py). Each returns once its run is
recorded; the run's page and Runs show the commit or the PR as it is made.
A refusal is an `ops.OpError` with the reason in words.
"""

from __future__ import annotations

import json
from typing import Any

from temporalio.client import Client

from engine import actions
from engine.settings import EngineSettings

ACTION = "settings.change"
FLOW_ACTION = "flow.change"


async def change(client: Client, settings: EngineSettings, project_id: str, kind: str, name: str,
                 fields: dict[str, str], who: str, person: bool, why: str = "") -> dict[str, str]:
    """Start settings.change and return {"workflow"} once its run is recorded, never waiting on the run: the commit
    (or the PR) is the run's to make, and its page and Runs show it as it goes. A refused start is an OpError with
    why."""
    acted = await actions.act(client, settings, project_id, ACTION,
                              given={"kind": kind, "name": name, "values": json.dumps(fields) if fields else "",
                                     **({"why": why} if why else {})},
                              who=who, person=person)
    return {"workflow": acted.workflow_id}


async def flow_change(client: Client, settings: EngineSettings, project_id: str, process: str,
                      ops: list[dict[str, Any]], who: str, person: bool, why: str = "") -> dict[str, str]:
    """Start flow.change with the flow's id and its ops (flow.op_to_dict) and return {"workflow"} once its run is
    recorded: the checked commit is the run's to make. A refused start is an OpError with why."""
    acted = await actions.act(client, settings, project_id, FLOW_ACTION,
                              given={"process": process, "ops": json.dumps(ops), **({"why": why} if why else {})},
                              who=who, person=person)
    return {"workflow": acted.workflow_id}
