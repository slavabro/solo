"""`python -m engine.logsetup MODULE [ARG…]`: how an engine service runs (a build's worker, the Desk: their argv,
sfactory/engine.py `engine_argv`). Its logging is started first: the service log's one format (sfactory/servicelog.py),
each record with the Temporal work it was written in as fields, and the Temporal core's own lines forwarded into it,
so the log holds one format and the `logs` read can ask it by run and by level. Then MODULE runs as `python -m MODULE
ARG…` would. Being a service is what gives a process this logging: the same module run by hand writes to its terminal
as it always has."""

from __future__ import annotations

import argparse
import logging
import runpy
import sys
from collections.abc import Mapping
from typing import Any

from temporalio import activity, workflow
from temporalio.runtime import LogForwardingConfig, LoggingConfig, Runtime, TelemetryConfig

from engine.factory import cliparse
from engine.factory import servicelog as factory_servicelog

CORE = "temporalio.core"  # the logger the Temporal core's lines come in under


def temporal_context(record: logging.LogRecord) -> Mapping[str, Any] | None:
    """The Temporal work a record was written in: what Temporal's own loggers put on it (activity.logger's
    `temporal_activity`, workflow.logger's `temporal_workflow`), else the activity running in this context (a plain
    logger, or a print, inside an activity); None outside any."""
    done = getattr(record, "temporal_activity", None)
    if isinstance(done, Mapping):
        return {"workflow": done.get("workflow_id"), "execution": done.get("workflow_run_id"),
                "activity": done.get("activity_type"), "attempt": done.get("attempt")}
    flow = getattr(record, "temporal_workflow", None)
    if isinstance(flow, Mapping):
        return {"workflow": flow.get("workflow_id"), "execution": flow.get("run_id")}
    if activity.in_activity():
        info = activity.info()
        return {"workflow": info.workflow_id, "execution": info.workflow_run_id, "activity": info.activity_type,
                "attempt": info.attempt}
    return None


def start() -> None:
    """A service's logging, at its start and before it makes any Temporal client: the Temporal core's lines forwarded
    to CORE at the level the SDK logs them by default (LoggingConfig.default), and every record a line of the service
    log's format with its Temporal work as fields, which Temporal's loggers then no longer append to the message."""
    Runtime.set_default(Runtime(telemetry=TelemetryConfig(logging=LoggingConfig(
        filter=LoggingConfig.default.filter, forwarding=LogForwardingConfig(logger=logging.getLogger(CORE))))))
    activity.logger.activity_info_on_message = False
    workflow.logger.workflow_info_on_message = False
    factory_servicelog.setup(temporal_context)


def main(argv: list[str]) -> None:
    """Run MODULE with ARG… as a service: its logging started (`start`), then the module as `python -m` runs it, its
    own argv what it would be had it been run so."""
    parser = cliparse.Parser(prog="engine.logsetup", description=__doc__.splitlines()[0])
    parser.add_argument("module", help="the module the service runs, e.g. engine.desk")
    parser.add_argument("args", nargs=argparse.REMAINDER, help="its arguments, as it takes them")
    asked = parser.parse_args(argv)
    start()
    sys.argv = [asked.module, *asked.args]
    runpy.run_module(asked.module, run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main(sys.argv[1:])
