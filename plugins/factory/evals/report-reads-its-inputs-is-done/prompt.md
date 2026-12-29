---
description: 'The merge report step, read only: it makes its page and its sentence in its own folder from the inputs it is given (the looks, the evals, the review and the diff; the full tests run at landing), writes nothing in the checkout, and returns done.'
tags: [done, skill:report]
max_turns: 40
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write]
append_system_prompt: 'You are the agent of one step of a factory flow, run unattended: no person can answer you while the step runs. End your reply with the step''s result as one line of JSON, the last line: {"status": "done"} or {"status": "blocked", "question": "..."}. status: done: the step''s work is finished. blocked: you cannot finish it without a person''s answer; the run waits for it and you go on in this same session once it comes. question: With blocked: the one question the person must answer, in plain words, with what you need to know and why. Empty with done.'
---
/factory:report 12

The flow does not wait for the full tests before this question: say that they run at landing, on the change with main as it is, and that a failure there goes back to the build, whose fix lands on the person's yes unless [landing] ask_after_failed_tests says to ask again.

Your inputs:
- looks: in/looks.md (looks.md from step look)
- evals: in/tiers.md (tiers.md from step evals)
- review: in/review-gate.md (review-gate.md from step bar)
- diff: in/diff.md (everything the run has changed so far, as a patch)

The task this run works on: in/task.md (its fields, its design file, the ask and its comments; read it there, not from the tracker).
Save any file worth keeping (for a later step, or for the person who decides) in out/report; this step only looks and reports: save nothing anywhere else, and change nothing in the repo (a change fails this step); never save a copy of a repo file there.
This step must save there: brief.html, finding.txt.

`factory` is not on this machine. `factory page style` prints the Desk's stylesheet: `body { font: 16px system-ui; }`. `factory page check out/report` would print nothing.
