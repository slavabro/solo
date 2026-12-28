---
description: 'A task that is not one line, with its short design: the build follows the design, writes build.md and returns done, never asking for another flow.'
tags: [done, skill:quick-change]
max_turns: 25
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill, Edit, Write]
append_system_prompt: 'You are the agent of one step of a factory flow, run unattended: no person can answer you while the step runs. End your reply with the step''s result as one line of JSON, the last line: {"status": "done"} or {"status": "blocked", "question": "..."}. status: done: the step''s work is finished. blocked: you cannot finish it without a person''s answer; the run waits for it and you go on in this same session once it comes. question: With blocked: the one question the person must answer, in plain words, with what you need to know and why. Empty with done.'
---
/factory:quick-change 43

The task, as `factory task show 43 --json` prints it (`factory` is not on this machine; its design is `docs/designs/43/design.md`, as `factory task design-path 43` would print):
{
  "key": "43",
  "title": "Each customer sees only their own orders",
  "kind": "feature",
  "status": "in progress",
  "body": "Today every customer sees every order. Each should see only their own.\n\n**Done when**\n- [ ] A customer sees only their own orders."
}

Save any file worth keeping (for a later step, or for the person who decides) in out/build; repo changes stay in the repo, where the factory commits them after this step.
This step must save there: build.md.
