# Eval cases: a real agent with the factory's skills

What a stand-in agent cannot prove: that a real agent, given a skill the way a flow step gives it, ends with the step's
result (`{"status": "done"}`, or `{"status": "blocked", "question": "..."}`, sfactory/agentresult.py `SCHEMA`) and
says blocked when it should, instead of guessing or leaving a file unwritten. The `quick-change-`, `draft-task-`,
`complete-feature-`, `implement-feature-` and `support-` cases are each taken from a failure of the week of 15 to 22 Dec
(docs/designs/delivery-flow.md; the plan's item 11). The `design-task-` case checks that the design is written where
`factory task design-path` says and no copy is kept in the folder for kept files. The `magic-value-design-` cases run
`lens-practice` with the principles practice on the two excerpts of its own fixture
(`skills/practice-principles/references/fixture.md`): it marks `principles.no-magic-values` blocking in the one that
polls where an event exists, and flags no magic value in the one that waits on the event.

Every case is a paid run of `claude plugin eval` (docs: code.claude.com/docs/en/plugin-evals), so none runs in CI.
They are the `evals` test tier in `.factory.toml`: a change to what its cases read (a skill, a case, `agentresult.py`)
reaches it on the engine's machine. The full test suite and the health check ask every tier whatever changed
(`tiers: all`): the step tells the tier's command so (`gate.EVERY`) and it runs every case. Elsewhere, by hand or in a
flow's agent step, run that tier's command from the repo root (it is the one owner of the flags): it runs the cases
the work in hand reads, committed or not, and `--case '<glob>'` (or `--tag`) added to it runs the ones you name instead.

Which cases a change runs (`sfactory/evalselect.py`, through which the tier's command runs: `factory evals run --`):
- Every case is tagged with the skills it reads, as `skill:<name>` in its `tags`: the skill its prompt calls
  (`/factory:<name>`) and any practice or fixture skill it loads (the `magic-value-design-` cases: `skill:lens-practice`
  and `skill:practice-principles`). tests/test_evals.py fails a case without the tag of the skill it calls, or a tag
  naming no skill of the plugin.
- A change runs the cases that read a skill whose folder it touched (`--tag skill:<name>` for each; a case with two
  runs when either changes), and a case whose own folder it touched with the cases that read the same skills.
- A change to what every case reads runs every case: `sfactory/agentresult.py` (the `SCHEMA` each prompt repeats) or a
  file directly in this folder (this contract, a shared scaffold). So does a change git cannot tell.
- Anything else (a doc, a skill no case reads; a flow or a block, which the tier's `when` leaves out too) runs none:
  the step passes, and its record says why in place of the tier's result (`gate.ran_nothing`, docs/factory-toml.md).
- The plugin is the folder the command evaluates (`claude plugin eval <folder>`), which must be the project's own.

A case that ran and failed follows the flow's once-per-cause rule (the `evals` step's `on_fail: back_to build`): back to
the build once with the case's report, and the same failure again asks the person. The case's own graders say what
passes: no threshold across cases, no retry.

How a case stands in for a step:
- The prompt is the step's own: the skill's slash command and the task key, then what the engine tells every agent
  step (`sfactory/flow.py` `context`: the inputs, where to keep files, the files the step must make).
- `factory` is not on the run's machine, so the prompt carries what `factory task show` would print. What
  `factory practices show <practice>` prints is long (the digest, the design checks that say which breach is blocking,
  the project's part), and a lens in a real review reads all of it: the scaffold writes it to a file in the repo, by
  the plugin's own code, and the prompt names the file (the `magic-value-design-` cases). Left to find the practice's
  files itself, a lens reads the checks in some runs and not in others, and its severities follow.
- A real step runs with `FACTORY_RUN` set, and a skill reads it to know no one can answer. A case cannot set it (the
  eval's `env` passes only `EVAL_*` names) and most grant no `Bash` to read it, so a case whose skill keys on it says
  in the prompt what `env` would print: `FACTORY_RUN=...` (the `design-task-` and `magic-value-design-` cases).
- The engine asks for the result through the client's structured output (`--json-schema`); an eval run cannot pass
  that flag, so `append_system_prompt` gives the same schema's words and asks for it on the reply's last line, which
  is how the engine reads a client without structured output (agentresult `text`). tests/test_evals.py keeps the
  words the same as `SCHEMA`'s.
- That holds for a case of a skill a flow step runs (a shipped block names it as its `skill`): it is tagged `done` or
  `blocked` and has the `result-` grader of that answer. A skill no step runs (a lens, a review's subagent) has no
  step result: its case asks for none, has no such tag or grader, and grades what the skill itself ends with (the
  lens's `Looked at:` line). tests/test_evals.py holds both rules, from the blocks.
- `scaffold.sh` makes the repo the step works in; it runs only with `--scaffold`. A case built on a practice's
  fixture reads the excerpt from that file in the plugin, found from the scaffold's own path, so the fixture is the one
  source, and the scaffold stops when it cannot find it. The scaffold also writes the repo facts the fixture takes as
  given, which a reviewer checks the excerpt against: for the principles fixture, the support flow with its
  `run.failed` event (and its `cause`), its L1 operation list and its escalation to the project's owner, the run log
  that owns each failure and its cause, and the dispatch flow that owns the queue of runs to start (`docs/flows/`,
  written by the poll case's scaffold, which the clean case runs with its excerpt's heading). These facts say no more
  than the excerpts assume: a fact the clean excerpt would have to work around (an operation like the one it adds, a
  count) is a finding against it.
- A case that says a lens found nothing grades only what it claims (no blocking finding of any rule, and no major one
  of the magic-value rule; a minor is a nit that sends no design back, and a reviewer files one under some rule's id
  now and then), and that the lens reported (its `Looked at:` line). A finding is of the rule its line names as its rule id
  (`- [severity] <place>: <rule id>: ...`), not of a rule its place or its words mention. tests/test_evals.py runs these hand-written graders on sample
  reports, a finding and a clean one.
- A grader asserts a file's absence with `file_exists` and `exists: false` (the design-task case: no `design.md` in
  the kept folder).

`results/` is each run's output and is not kept.
