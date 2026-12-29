# Review: #875 — A review finding reaches the person only after the build answered it

**Design:** [design.md](design.md)

## What This Does

Each review finding stays with the build until the build has answered it, so you stop sending the review's own findings back by hand.

- Each finding keeps a key from one review to the next. Code makes the key from what the finding is about (its reviewer, the defect it names and its file), never its words or line numbers, so the same finding reworded or moved keeps its key. A code reviewer must name the defect. A reviewer that raises a finding again names the earlier key.
- Only a finding the reviewer names as raised again, or one with no defect named (the gate's own specs check, keyed by its words), carries the build's answer to you. A finding the reviewer calls new keeps the count of a matching earlier key, but goes to the build: you never see a finding the build did not have.
- The build answers each finding by its key in a small typed file (`answers.json`): "fixed" with what it changed, or "stands" with why. When the bar sent nothing, code keeps an empty file, so the build agent never writes one by hand. When the bar sent findings and the build kept no file, the build's own check fails naming them, so the same session answers them before any review round is spent.
- The bar step routes each finding by its key:
  - A new finding goes to the build.
  - A finding the build did not answer goes back to the build as "not answered".
  - A finding goes to you only when the build answered it and the review still holds it, or when it has gone back as many times as the bound allows.
- The bound is a project setting, `[review] finding_returns`. By default a finding goes back twice: once as new, once as not answered. You can see and change it in the Desk, the API and the CLI.
- At the merge question, each open finding says which case it is, with the build's answer beside it when there is one: answered and still held; reached the bound; or new (only when the bound is 0).

## Modified Files

- `plugins/factory/sfactory/lenses.py`
  A finding keeps its key when a lens reports it `again` (and only then carries the build's answer), or by its defect and file (its count, never enough to skip the build: such a finding goes to the build before it can reach you). A code lens must name the defect. `factory lenses --answers` keeps the empty answers file only when the bar sent the build nothing. Adds the build's typed answers (`answers.json`), the bar's record of sends (`bar.json`) and the routing of each finding by key (`route`, `routed`). `render` shows each open finding with why it is open. A re-run lens sees its earlier findings with their keys and the build's answers.
- `plugins/factory/sfactory/cli.py`
  `review_bar` routes each finding by key from the run's record and fails only for the findings the build has not yet had. `answered_at` moves to `lenses`, and `sent_back` is deleted.
- `plugins/factory/sfactory/config.py`
  Adds `[review] finding_returns` (how many times one finding goes back to the build unanswered before the person is asked) with its check and its value in force (derived default).
- `plugins/factory/sfactory/settingskinds.py`
  The `review` kind's words name the new key, which it already writes as a section field.
- `plugins/factory/sdlc/blocks/review-bar.toml`
  The block's `does` says the bar routes by key, not once per answer from the person. This is a shipped block, not this repo's rules.
- `plugins/factory/skills/implement-feature/SKILL.md`
  The build answers each finding by key in `answers.json`, not in prose in `build.md`. When the bar sent nothing, the factory keeps the empty file. Factory skill.
- `plugins/factory/skills/quick-change/SKILL.md`
  The same instruction for the quick flow's build. Factory skill.
- `plugins/factory/skills/review-code/SKILL.md`
  One sentence: a re-run lens's prompt holds its earlier findings with their keys and the build's answers. Factory skill.
- `docs/factory-sdlc.md`
  The bar paragraph and the delivery flow's one-line summary describe per-finding routing.
- `docs/factory-toml.md`
  `[review] finding_returns` with its derived default; the key goes in the "where each setting lives" row.
- `tests/test_gate_contract.py`
  Contract and flow tests for keys, answers, routing and the bound. The two once-per-answer tests are replaced.
- `tests/test_gate_lenses.py`
  `review.finding_returns` accepts 0 or more and refuses anything else.
- `tests/test_settings_kinds.py`
  The `review` kind writes `finding_returns` (0, and empty for the default).
- `plugins/factory/sdlc/flows/feature-delivery.json`
  The build makes `answers.json`, and the review gate reads it as an input, so "nothing changed" sees the answers. A shipped flow.
- `plugins/factory/sdlc/flows/quick-change.json`
  The same for the quick flow, whose build also names the action that keeps the empty answers file.
- `plugins/factory/sdlc/blocks/implement-feature.toml`
  After the build, code keeps the empty answers file when the build kept none. A shipped block.
- `plugins/factory/sdlc/blocks/quick-change.toml`
  The same for the quick flow's build block.
- `engine/tests/test_scenarios.py`
  The stand-in build answers by key, and keeps no file when the bar sent nothing; the stand-in reviewer names its defect.
- `engine/tests/test_flows_desk.py`
  The build's drawer says it must make `build.md` and `answers.json`.
- `tests/test_reentry.py`
  A fixture flow whose build keeps its answers by code after the agent, as the shipped build blocks do.

Totals: 0 new, 20 modified, 0 deleted

## Key Decisions

- Why does an answer from you (changes, revise) start each finding's count again? You have seen the findings, and your words go to the build. That is also how a round starts today.
- Why does a finding the build marked "fixed", which the review still holds, go to you rather than back to the build? The ask says so: the build answered it, so you judge its answer.
- Why does a new finding that matches an earlier one's defect and file go to the build, even when the build answered the earlier one? The match may be another problem given the same name. Its answer was to a different finding, so the build must see this one. It keeps the earlier count, so a reworded finding still reaches you at the bound.
- Why is the default bound 2, and not a chosen number? The bar sends a finding back for two reasons: it is new, or it was not answered. The engine already allows one retry for each distinct cause of a failure, so the default is one send for each reason.

## Open Questions

- Should a check right after the build refuse a broken `answers.json`? Recommended: no. The bar already sends those findings back as "not answered" and says what is wrong with the file.
- A reviewer that finds something new on every round of new code keeps the loop going, because the bound counts per finding. Decided: no cap on honest new findings. Each such round changes the code. The engine already asks you when a build comes back with nothing changed, and the review now reads the build's `answers.json` as an input (code keeps an empty one when the bar sent nothing), so a build that changes neither its code nor its answers counts as nothing changed. The run's budget is the other end.
- Split the task? Recommended: no. Its parts (the key, the answers, the routing and the setting) only work together.

## Approval

- [ ] Approved: proceed to implementation
- [ ] Changes requested
