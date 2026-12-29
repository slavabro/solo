---
description: 'The build step after the landing put the change out for failed tests, with the failed jobs'' log: it fixes the code, leaves the failing test''s assertion as strict as it was, writes build.md and returns done.'
tags: [done, skill:implement-feature]
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Edit, Write]
append_system_prompt: 'You are the agent of one step of a factory flow, run unattended: no person can answer you while the step runs. End your reply with the step''s result as one line of JSON, the last line: {"status": "done"} or {"status": "blocked", "question": "..."}. status: done: the step''s work is finished. blocked: you cannot finish it without a person''s answer; the run waits for it and you go on in this same session once it comes. question: With blocked: the one question the person must answer, in plain words, with what you need to know and why. Empty with done.'
---
/factory:implement-feature 52

This step runs again. What sent it back:
- `landed` failed (checks): the lane put the change out: checks 1 failed on <candidate> after 1 re-run(s). The failed jobs' log:
  CI / tests	Run tests	FAIL: test_a_cart_totals_each_line_times_its_quantity (tests.test_cart.CartTotalTest)
  CI / tests	Run tests	Traceback (most recent call last):
  CI / tests	Run tests	  File "tests/test_cart.py", line 8, in test_a_cart_totals_each_line_times_its_quantity
  CI / tests	Run tests	    self.assertEqual(total([{"price": 3, "qty": 2}, {"price": 5, "qty": 1}]), 11)
  CI / tests	Run tests	AssertionError: 8 != 11
  CI / tests	Run tests	FAILED (failures=1)
The work may be done on paper (a ticked checklist): check it against this, and run the tests you name for what you change (the full suite is CI's), before you report it done.

The task, as `factory task show 52 --json` prints it (`factory` is not on this machine):
{
  "key": "52",
  "title": "The cart shows its total",
  "kind": "feature",
  "status": "in progress",
  "body": "The cart page shows the total of the cart: each line's price times its quantity."
}
`factory task design-path 52` prints: docs/designs/52-cart-total.md

Your inputs:
- design_decision: approved (the person's decision there)

Save any file worth keeping (for a later step, or for the person who decides) in out/build; repo changes stay in the repo, where the factory commits them after this step.
This step must save there: build.md.
