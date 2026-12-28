# #827: A step that goes on in its own session is told its new attempt's folder

**Design:** approved

## Description

An agent step that goes on in its own session (after the machine slept, after a failure outside the change, or after a person's yes with nothing sent back) is told only to go on. What changes with the attempt, its folder and the files it must make there, is told only by the step's first prompt, so the session saves the file in the earlier attempt's folder and the new attempt fails "did not make build.md" after hours of work. The attempt's lines become one function that `flow.context` and the three go-on prompts all use, a conformance test holds every session-continuing branch of `flow_next`, and the "did not make" sentence names the folder it looked in.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/flow.py` | Modify | `attempt_lines` owns the attempt-dependent lines of `context`; `WORLD_GO_ON` and `SLEPT_GO_ON` become `go_on_after_world` / `go_on_after_sleep`; `goes_on` carries the lines; the missing-file endings pass the folder. |
| 2 | `engine/engine/activities/flows.py` | Modify | `flow_next` builds the three go-on prompts with the new attempt's lines. |
| 3 | `plugins/factory/sfactory/endingsources.py` | Modify | `StepFact.where`, required for `missing_file`, named in the ending. |
| 4 | `plugins/factory/sfactory/endings.toml` | Modify | `step.missing_file` names `where` and says where it looked. |
| 5 | `tests/test_flow.py` | Modify | Tests of `attempt_lines`, `context` and `goes_on` on a fixture project. |
| 6 | `engine/tests/test_flow_next_attempt.py` | Create | The conformance test over every session-continuing branch of the real `flow_next`. |
| 7 | `engine/tests/test_flow_engine.py` | Modify | The two assertions on the go-on constants use the new functions. |
| 8 | `engine/tests/test_scenarios.py` | Modify | The assertion on `WORLD_GO_ON` uses the new function. |
| 9 | `tests/test_endings_sources.py` | Modify | The `missing file` case carries `where` and the new names. |
| 10 | `tests/fixtures/endings/real_failures.json` | Modify | The recorded missing-file fact gains `where`; its sentence follows the catalogue. |

## Technical Design

**Root cause.** `flow.context` mixes what is the same across attempts (inputs, approval notes, the task file) with what the attempt owns (the folder `outputs.folder(run, step, attempt)` and the files to make there or in the repo). A prompt that continues a session into a new attempt gets only a sentence, so the attempt's facts are missing. The class is "an attempt fact told in one prompt only"; the fix gives it one owner.

**Prior art.** Temporal passes a new attempt its own `activity.info().attempt` as a fact of the activity, not of the first call; the same here: the attempt's facts are derived from the attempt number each time a prompt is built, never carried over from the first prompt.

| Decision | Choice | Rationale |
|---|---|---|
| Owner | `flow.attempt_lines(project, entry, run, attempt)`: the three lines of `context` that depend on the attempt (the save folder, "must save there", "must write in the repo") | One owner; `context` calls it, so the first prompt is unchanged. |
| Go-on sentences | `WORLD_GO_ON` and `SLEPT_GO_ON` become functions of the same arguments, returning the sentence and `attempt_lines`; `goes_on` appends them to what it returns | Every continuation into a new attempt says the new folder. A bare constant could not. |
| An answer to the step's question | Unchanged | Same attempt (`flow_next` `nxt["open"]`): its folder is already in the session. |
| Conformance | One test enumerates the branches by driving the real `flow_next` with a run in each state and asserts: when `resume` is true and the answer branch was not taken, the prompt contains `outputs.folder(run, step, attempt)` | A new continuing branch fails it unless it carries the lines. |
| Ending | `StepFact.where` (the attempt's folder) is a name of `step.missing_file`; the sentence is "{step} did not leave {files} in {where}, which it must make." | The fact is known where the ending is built; no probe or copy. A file saved elsewhere is seen at once. |

No agent step changes: the prompts are built by code.

## Code Examples

```python
# plugins/factory/sfactory/flow.py  (replaces the three attempt lines at the end of `context`, and the two constants)
def attempt_lines(project: sdlc.Project, entry: dict[str, Any], run: runlog.Run, attempt: int) -> list[str]:
    """What an agent is told that depends on the attempt, told by every prompt that begins or continues a session into
    it: where to keep files, the ones it must make there, the ones it must write in the repo."""
    out = outputs.folder(run.id, entry["id"], attempt)
    lines = [f"Save any file worth keeping (for a later step, or for the person who decides) in {out}; repo "
             "changes stay in the repo, where the factory commits them after this step: never save a copy of a "
             "repo file there, the commit is its record."]
    from_repo = sdlc.made_from_repo(entry.get("makes", []), entry.get("inputs", {}))
    if own := [m for m in entry.get("makes", []) if m not in from_repo]:
        lines.append("This step must save there: " + ", ".join(own) + ".")
    if from_repo:
        lines.append("This step must write in the repo: " + ", ".join(from_repo.values()) + "; the factory keeps "
                     "it as committed after this step.")
    return lines


def go_on_after_world(project: sdlc.Project, entry: dict[str, Any], run: runlog.Run, attempt: int) -> str:
    """What the step's own session is told when the world failed its last try: go on, in this attempt's folder."""
    return "\n".join(["Your session was stopped by a failure outside the change (the machine slept, a network, the "
                      "engine), not by your work. Go on with the step from where you stopped. This is a new attempt: "
                      "its folder is not the earlier one's."] + attempt_lines(project, entry, run, attempt))


def go_on_after_sleep(project: sdlc.Project, entry: dict[str, Any], run: runlog.Run, attempt: int) -> str:
    """What the step's own session is told when the machine slept through its last try."""
    return "\n".join(["Your session was cut off while the machine slept, not by your work. Go on with the step from "
                      "where you stopped. This is a new attempt: its folder is not the earlier one's."]
                     + attempt_lines(project, entry, run, attempt))
```

In `context`, replace `out = ...` use and the three blocks (`lines.append(f"Save any file ...` through the `from_repo` block) with `lines.extend(attempt_lines(project, entry, run, attempt))`, keeping the `filed_tasks` block (it needs `out`, so it keeps `out = outputs.folder(run.id, entry["id"], attempt)`) in its place before the extend. `goes_on` takes `attempt: int` and ends:

```python
# plugins/factory/sfactory/flow.py  (goes_on: signature and last line)
def goes_on(project: sdlc.Project, run: runlog.Run, entry: dict[str, Any], attempt: int) -> str:
    ...  # body unchanged up to the last line
    said = feedback(project, run, entry)
    return "\n".join([said, "This is a new attempt: its folder is not the earlier one's."] + attempt_lines(
        project, entry, run, attempt)) if said else ""
```

```python
# engine/engine/activities/flows.py  (flow_next, the three branches after the answered one)
                elif after_world:  # the world failed its last try, not the work: its own session goes on from there
                    prompt, fallback = factory_flow.go_on_after_world(project, entry, run, int(nxt["attempt"])), prompt
                elif after_sleep:  # the machine slept through its last try: its own session goes on, at once
                    prompt, fallback = factory_flow.go_on_after_sleep(project, entry, run, int(nxt["attempt"])), prompt
                elif not nxt["open"] and (going_on := factory_flow.goes_on(project, run, entry, int(nxt["attempt"]))):
                    # back with nothing sent back (a wider scope a person approved): its session does what is left
                    prompt, fallback = going_on, prompt
```

```python
# plugins/factory/sfactory/endingsources.py  (StepFact and StepSource.ending)
@dataclass(frozen=True)
class StepFact:
    step: str
    how: str
    cls: str
    lines: int
    files: str = ""
    said: str = ""
    evidence: str = ""
    where: str = ""  # the folder a missing file was looked for in (`missing_file` only)

    def __post_init__(self) -> None:
        if self.how not in StepSource.HOWS:
            raise ValueError(f"no step kind `step.{self.how}`: add it to endings.toml and StepSource.HOWS")
        if self.how == "missing_file" and not self.where:
            raise ValueError("a missing file says where it looked: StepFact(where=...)")
# StepSource.ending: names = {"step": fact.step, **({"files": fact.files, "where": fact.where} if fact.how == "missing_file" else {})}
```

```toml
# plugins/factory/sfactory/endings.toml
[[kind]]
id = "step.missing_file"
source = "command"
classes = ["change"]
names = ["step", "files", "where"]
tone = "failed"
says = "{step} did not leave {files} in {where}, which it must make."
sample = { step = "Build", files = "build.md", where = "/outputs/run/build-3" }
```

The five `missing_file` call sites in `flow.py` pass `where=str(outputs.folder(run.id, step, attempt))`: `_close_outputs` (`out`), `check_record` (the attempt of the step's latest row in `run.steps`), the script gate (`out`), and the two others in `check`/`_close_script` paths found by `grep 'missing_file' flow.py`.

## Principles

- principles.reuse: `context`, `flow_next`'s existing branches and the endings catalogue (`endings.toml`, `StepFact`) are reused; no new mechanism.
- principles.a-flow: Prompts and endings are engine code under flows; no flow, step or process changes.
- principles.generic: Reads only the step's `makes`, `inputs` and attempt; names no project.
- principles.root-cause: The attempt's facts get one owner every continuing prompt uses, held by a conformance test over every branch.
- principles.simple: One function, three call sites, one fact on one ending; no new setting or type.
- principles.prior-art: Temporal derives `attempt` per activity run; read, same shape taken.
- principles.scales: Any step, flow or number of attempts: the lines derive from the entry and attempt.
- principles.a-setting: No value to tune.
- principles.one-owner: `attempt_lines` owns the lines; `context` and the go-on prompts derive them.
- principles.one-pattern: No page.
- principles.decision-first: No report; the ending's sentence leads with what and where.
- principles.no-magic-values: Behaviour follows the attempt number and the run state; no timer or guess.
- principles.code-over-agent: Prompts are assembled by code; no agent step touched.

## Constraints & Verification

- The first prompt of a step is byte-identical to today's (`context` output unchanged).
- The answer to a step's own question keeps its text.
- `missing_file` without `where` raises at construction, so a new call site cannot omit it.
- No shim keeping `WORLD_GO_ON` / `SLEPT_GO_ON`: the constants are removed and their three test uses updated.
- The `engine/` mypy check passes (`cd engine && python -m mypy engine`).

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | attempt lines are the context's | `tests/test_flow.py` | unit | `context(...)` contains every line of `attempt_lines(...)`; the folder is the attempt's. |
| 2 | go-on after the world names the new folder | `tests/test_flow.py` | unit | A run with a failed attempt 1 (cause world): `go_on_after_world(..., attempt=2)` names the `-2` folder and the files to make, not the `-1` folder. |
| 3 | go-on after sleep names the new folder | `tests/test_flow.py` | unit | Same for `go_on_after_sleep`. |
| 4 | `goes_on` after a yes names the new folder | `tests/test_flow.py` | unit | A routed word then a person's yes: the returned text names the new attempt's folder; "" when sent back is unchanged. |
| 5 | every continuing branch names the attempt | `engine/tests/test_flow_next_attempt.py` | conformance | For the real `flow_next` over fixture runs in each state (world, sleep, yes, answered, fresh): when `resume` is true and the answer branch was not taken, the prompt contains `outputs.folder(run, step, attempt)` and every file in `makes`; the answered branch keeps its text. |
| 6 | missing file says where | `tests/test_endings_sources.py` | contract | The case carries `where`; `SourceContract` passes; no `where` raises. |
| 7 | recorded failures still read | `tests/test_endings_sources.py` | fixture | `real_failures.json` yields the new sentence. |

Fixtures: `make_project` (`tests/test_flow.py`), the engine test base of `engine/tests/test_flow_engine.py`; no agent is run.

## Implementation Checklist

1. [x] Add `attempt_lines`, `go_on_after_world` and `go_on_after_sleep` to `plugins/factory/sfactory/flow.py`; make `context` use `attempt_lines`; give `goes_on` the attempt and its lines; remove the two constants.
2. [x] Add `where` to `StepFact` in `plugins/factory/sfactory/endingsources.py` and name it for `missing_file`.
3. [x] Change `step.missing_file` in `plugins/factory/sfactory/endings.toml` (names, sentence, sample).
4. [x] Pass `where` at every `missing_file` call site in `plugins/factory/sfactory/flow.py`.
5. [x] Call the three functions in `flow_next` in `engine/engine/activities/flows.py`.
6. [x] Update the constants' uses in `engine/tests/test_flow_engine.py` and `engine/tests/test_scenarios.py`.
7. [x] Update `tests/test_endings_sources.py` and `tests/fixtures/endings/real_failures.json` for `where`.
8. [x] Add the unit tests to `tests/test_flow.py`.
9. [x] Create `engine/tests/test_flow_next_attempt.py`.
10. [x] Run the tests named in Testing Approach and fix what they report.

## Acceptance Criteria

- [x] A step cut short by sleep, failed by the world, or gone on after a yes is told its new attempt's folder and files to make (`flow.go_on_after_sleep`, `go_on_after_world`, `goes_on`; tests 2 to 4).
- [x] Every session-continuing branch of `flow_next` carries the attempt's folder, held by `engine/tests/test_flow_next_attempt.py`.
- [x] `step.missing_file`'s sentence names the folder it looked in (`endings.toml`; test 6).
- [x] `context`'s first prompt is unchanged (test 1).

## Open Questions

- [ ] Should a file found in an earlier attempt's folder be adopted by code instead of failing the step? Recommended: no, because the root cause is the missing instruction; adopting would hide a step that wrote to the wrong place.
- [ ] A fixed snippet "This is a new attempt" is told even when the folder is unchanged in name? Recommended: yes; a go-on prompt always begins a new attempt, so the claim is true by construction.

Built with the approval's five notes; where the build differs from the text above, and why (recommended answer, taken):

- [ ] The owner of "what must be made, and where" is `flow.to_make(run, entry, attempt, names=None)` returning `flow.Made` (name, path, where, in_repo): a file the step saves is looked for in the attempt's folder, one it writes in the repo (`sdlc.made_from_repo`) in the worktree. `attempt_lines` (the prompt) and `flow.not_made` (the missing-file ending) both read it; `check`'s "Save … in …; change nothing else." for a discussed step reads it too, and `check` hands `check_record` the names and the attempt, not the text. Recommended: keep (approval note 1).
- [ ] No raise for a missing `where`: `where` is an optional name of `step.missing_file` with `says_without` = the old sentence, so a record kept before reads as it did; the three call sites (`_close_outputs`, `check_record`, the gate's unwritten results in `_execute`) pass `to_make`'s items to `not_made`, so no call site supplies a place of its own. `where` holds each file with the kind of place it was looked for in, the files of one place together ("build.md in its folder and docs/a.md in the repo"), and the sentence is "{step} did not leave {where}, which it must make." Recommended: keep (approval note 2).
- [ ] After the review's bar: an ending's names are its identity (`flowstats.record_key` groups failed attempts by kind and names) and are not redacted, so `where` names the kind of place only ("its folder", "the repo": "attempt" is a word the catalogue bans), the same in every attempt and run; the folders themselves, with the home folder written `~`, are the engine's words, its quote ("Looked for build.md in ~/…/build-3."; `StepSource.BY`, the kind's `source = "engine"`). A quote does not cross a workflow boundary and the kind keeps no evidence, so the discussed-step check's ending (`check_record`, recorded by `flow_end`) keeps the sentence without the quote; the person still has the attempt on the step's row. `check_record` with no `attempt` in `check`'s result names no folder of its own (`to_make(…, None)`), never attempt 0's. Recommended: keep.
- [ ] `tests/fixtures/endings/real_failures.json` is left as recorded (Files row 10 not changed): its rows are the real records of 20–27 Dec, which had no `where`; with no raise they now prove an old record still reads its old sentence. The new sentence is held by `tests/test_endings_sources.py`. Recommended: keep.
- [ ] The filed-tasks line ("This run filed … write this JSON to <the attempt's result file>") is inside `attempt_lines`, not before it: it names the attempt's own result file, and in its place the first prompt stays byte-identical (the design put it before the attempt's lines, which would have moved it). Recommended: keep.
- [ ] The go-on prompts state the attempt and its folder, not a claim: the said sentence, then "Attempt 3: save any file worth keeping … in …/build-3; …" and the files to make (`flow._continued`), per approval note 5; no "This is a new attempt" line.
- [ ] Tests outside the Files table changed because they assert the old sentence, now with the place: `tests/test_outputs.py` (attempt folder, and the worktree for a repo file), `tests/test_report_steps.py`, `tests/test_script_outcomes.py` (the gate's result). `engine/tests/test_scenarios.py`'s stand-in agent now keeps what its session began with (skill, task, folder) by session ID, as a real session does: it read the task from the prompt's first line, which in a resumed session is the go-on sentence. `engine/tests/test_flow_engine.py` gained `EngineCase.gone_on`, the go-on text from the run's own project. Recommended: keep.
- [ ] The in-session runner continues no session into a new attempt (`flow.begin` gives each attempt its whole `context`), so the conformance test's code rule covers every FlowNext that resumes a session: it reads `engine/engine`, the only code that builds a FlowNext, and allows a resumed prompt only from the flow's public go-on prompts (`go_on_after_world`, `go_on_after_sleep`, `goes_on`) or `answer_prompt`, whose text `tests/test_flow.py` holds by output; it names no private helper.
