"""A run's Temporal history, read from Temporal as it holds it and never copied: an execution as the reads name it,
one page of an execution's events, and an event in Temporal's own JSON form (protobuf's JSON mapping, the shape
`temporal workflow show --output json` prints), its payloads decoded by the engine's data converter and every text
redacted. Which executions drive a run is ops.run_executions's."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from google.protobuf import json_format
from temporalio.api.common.v1 import Payload, WorkflowExecution
from temporalio.api.history.v1 import HistoryEvent
from temporalio.api.workflowservice.v1 import GetWorkflowExecutionHistoryRequest
from temporalio.client import Client
from temporalio.converter import DataConverter

from engine.factory import endings as factory_endings


@dataclass(frozen=True)
class Execution:
    """One Temporal execution that drives a run, as visibility lists it."""

    workflow: str = field(metadata={"says": "its workflow id"})
    execution: str = field(metadata={"says": "its Temporal run id"})
    type: str = field(metadata={"says": "its workflow type, e.g. FlowWorkflow"})
    status: str = field(metadata={"says": "Temporal's status: RUNNING, COMPLETED, FAILED, CONTINUED_AS_NEW, …"})
    started: str = field(metadata={"says": "when it started, ISO UTC"})
    closed: str | None = field(metadata={"says": "when it closed, ISO UTC (null: open)"})
    parent: str | None = field(metadata={"says": "the workflow that started it (null: none)"})
    events: int = field(metadata={"says": "how many events its history holds"})


async def page(client: Client, execution: Execution, token: bytes, per: int) -> tuple[list[HistoryEvent], bytes]:
    """One page of an execution's history from `token` (b"": its first event), `per` events as Temporal pages them (by
    whole event batches, so a page can hold a few more: none is cut), and Temporal's token of the page after it (b"":
    the end). A page Temporal answers empty with a token after it is asked on: the token is Temporal's own word that
    more is there."""
    while True:
        answer = await client.workflow_service.get_workflow_execution_history(GetWorkflowExecutionHistoryRequest(
            namespace=client.namespace, execution=WorkflowExecution(workflow_id=execution.workflow,
                                                                   run_id=execution.execution),
            maximum_page_size=per, next_page_token=token))
        if answer.history.events or not answer.next_page_token:
            return list(answer.history.events), answer.next_page_token
        token = answer.next_page_token


async def event_json(event: HistoryEvent, converter: DataConverter, home: str) -> dict[str, Any]:
    """An event as Temporal's JSON holds it (camelCase keys, enums by name; a failure whole: message, source,
    stackTrace, cause, its info), each payload decoded by the engine's data converter (its codec, then its JSON) where
    it can be and else left as Temporal holds it, and every text redacted as every face's ending text is
    (endings.redact): a stack trace names the machine's paths and a failure can carry a command's credentials."""
    said: dict[str, Any] = await _decoded(json_format.MessageToDict(event), converter, home)
    return said


def _is_payload(value: dict[str, Any]) -> bool:
    """A Payload in MessageToDict's output: its metadata (the encoding among it) and its data, nothing else."""
    metadata = value.get("metadata")
    return isinstance(metadata, dict) and "encoding" in metadata and set(value) <= {"metadata", "data",
                                                                                     "externalPayloads"}


async def _decoded(value: Any, converter: DataConverter, home: str) -> Any:
    if isinstance(value, dict):
        if _is_payload(value):
            return await _payload(value, converter, home)
        return {k: await _decoded(v, converter, home) for k, v in value.items()}
    if isinstance(value, list):
        return [await _decoded(v, converter, home) for v in value]
    return _text(value, home)


async def _payload(value: dict[str, Any], converter: DataConverter, home: str) -> Any:
    try:
        [plain] = await converter.decode([json_format.ParseDict(value, Payload())])
    except Exception:  # noqa: BLE001 — a payload the engine's converter can't read is answered as Temporal holds it
        return _text(value, home)
    return _text(plain, home)


def _text(value: Any, home: str) -> Any:
    """`value` with every string in it redacted (endings.redact), its shape kept."""
    if isinstance(value, str):
        return factory_endings.redact(value, home)
    if isinstance(value, dict):
        return {k: _text(v, home) for k, v in value.items()}
    if isinstance(value, list):
        return [_text(v, home) for v in value]
    return value
