---
name: run
description: Runs one of the project's SDLC processes in the engine and drives it from this session — starts it with `factory engine flow run`, watches it with `factory engine flow watch`, asks the principal at each wait and answers with the command the watch returns — then reports each step's result and cost. Use when asked to run a process or flow (e.g. "run feature delivery for task 2.61"), or when the user types /factory:run.
argument-hint: "PROCESS [--task ID]"
metadata:
  department: engineering
---

# Run a process

Every run executes in the engine, on the process as merged on the default branch (reference: `factory doc show
factory-sdlc`, "Where a run executes: the engine"). Its agent steps run there on the project's `[agent]` client; you
start the run, watch it, and carry each decision between the run and the principal. Arguments: `$ARGUMENTS` =
`PROCESS [--task ID]`; without a process, show `ls .factory/processes` and ask.

## 1. Start

`factory engine flow run --repo . --process PROCESS --task ID` (a flow that takes inputs, such as Move tasks' file,
gets each as `--data NAME=VALUE`). It prints the run's id and its plan. Tell the principal the plan in one line per
step: its id and what it does. A start that is refused says why (the engine's worker not running: `factory engine
start`; a busy subject; a missing setting): show that line and stop.

## 2. Watch and answer

Run `factory engine flow watch RUN` in the background (the harness tells you when it returns; never poll). It returns
when the run waits for a person, ends or fails, and prints JSON:

- `state` `waits`: the wait's `kind`, `step`, `says`, `asks`, `since`, and `command`, the exact command that answers it.
  - `person` (a decision): run `factory brief RUN --step STEP` and show its text as it prints (the views, the kept
    files in full, the form's answers and its boxes). Ask with AskUserQuestion: the step's name and what it shows,
    with the outcomes the `command` lists as options (never `timeout`). When the brief has a form with boxes, ask
    first, as a multi-select, which boxes hold: approve only when every box holds (`--ticked`), else answer
    `changes`. `revise` and `changes` need the person's words, sent as `--note`: ask for them first.
  - `agent-question` (a step is blocked on a question): show `asks` as it is and ask the principal; answer with the
    `command` and their words as `--note`. For a step that failed the same way again, the outcomes are `continue`
    and `stop`.
  - `paused` (a person paused the step): say who, why and since when (`says`); unpause only when the principal says
    so, with the `command`.
  - Run the `command` with the principal's reply in place of `OUTCOME` (and `--note "<their words>"` when it takes
    words), then watch again.
- `state` `still`: the face's bound passed with nothing new: watch again.
- `state` `ended` or `failed`: go to the report.

A wait stays in `factory inbox` and on the Desk until answered: the principal may answer it there instead, and the
next watch returns past it.

## 3. Rules

- Never skip, reorder or repeat a step yourself, and never edit `.factory/` during a run: the engine runs every step.
- To talk a waiting revision through with the agent that wrote the work: `factory engine flow discuss RUN`.
- To stop early: `factory engine flow stop RUN`.

## 4. Report

`factory sdlc run outputs RUN` prints what each step left: its result, commit, files by kind and kept files. Give
one line per step from it: its result, attempts, model and what it changed or kept. Then the failed actions, if any
(`factory sdlc run status RUN` says why the run ended), and the cost: `factory sdlc show PROCESS --spend --since 1d`
(tokens per step, cost marked plan or billed).
