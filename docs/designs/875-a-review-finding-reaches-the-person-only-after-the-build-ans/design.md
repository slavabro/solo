# #875: A review finding reaches the person only after the build answered it

**Design:** approved

## Description

The review's bar (`factory step bar`, `cli.review_bar`) sends findings back to the build once per answer from the person
(`sent_back(run, step, answered_at(run))`). Whatever the next review holds then goes to the merge question, whether or
not the build ever saw it or answered it. So the person sends the review's own findings back by hand (tasks 789, 786, 783, 806, 808, 820).
The root cause is that the bound counts rounds, but the fact that matters belongs to each finding: has the build had
this finding, and what did it answer? The fix keys each finding from one review to the next, has the build answer each
key in a typed file, and has the bar route each finding by its key: to the build until the build answers it or it
reaches a bound, which is a setting. Only a finding the build answered, or one that reached the bound, goes to the
person, and the reason is shown beside it.

## Files to Create/Modify

| # | File | Action | Description |
|---|------|--------|-------------|
| 1 | `plugins/factory/sfactory/lenses.py` | Modify | A code review's finding has a key code makes from what it is about (`about`, `fingerprint`: its lens, rule and file), and keeps an earlier key when a re-run lens names it `again` (marked `SAME`, so the build's answer goes with it) or reports one about the same rule and file (its count, below the bound: `matched`, so it goes to the build before it can reach the person). A code lens must name its `rule`. `keep_answers` (`factory lenses --answers`) keeps an empty `answers.json` when the bar sent the build nothing since its last send (`owed_answers`), and fails naming the keys when it sent some and the build kept none. Adds the build's typed answers (`answers.json`), the bar's record of sends (`bar.json`) and the routing of each finding by key (`route`, `routed`). `render` shows each open finding with why it is open. A re-run lens sees its earlier findings with their keys and the build's answers. |
| 2 | `plugins/factory/sfactory/cli.py` | Modify | `review_bar` routes each finding by key from the run's record and fails only for the findings the build has not yet had. `answered_at` moves to `lenses`, and `sent_back` is deleted. |
| 3 | `plugins/factory/sfactory/config.py` | Modify | Adds `[review] finding_returns` (how many times one finding goes back to the build unanswered before the person is asked) with its check and its value in force (derived default). |
| 4 | `plugins/factory/sfactory/settingskinds.py` | Modify | The `review` kind's words name the new key, which it already writes as a section field. |
| 5 | `plugins/factory/sdlc/blocks/review-bar.toml` | Modify | The block's `does` says the bar routes by key, not once per answer from the person. This is a shipped block, not this repo's rules. |
| 6 | `plugins/factory/skills/implement-feature/SKILL.md` | Modify | The build answers each finding by key in `answers.json`, not in prose in `build.md`; when the bar sent nothing, the factory keeps the empty file. Factory skill. |
| 7 | `plugins/factory/skills/quick-change/SKILL.md` | Modify | The same instruction for the quick flow's build. Factory skill. |
| 8 | `plugins/factory/skills/review-code/SKILL.md` | Modify | One sentence: a re-run lens's prompt holds its earlier findings with their keys and the build's answers. Factory skill. |
| 9 | `docs/factory-sdlc.md` | Modify | The bar paragraph and the delivery flow's one-line summary describe per-finding routing. |
| 10 | `docs/factory-toml.md` | Modify | `[review] finding_returns` with its derived default; the key goes in the "where each setting lives" row. |
| 11 | `tests/test_gate_contract.py` | Modify | Contract and flow tests for keys, answers, routing and the bound. The two once-per-answer tests are replaced. |
| 12 | `tests/test_gate_lenses.py` | Modify | `review.finding_returns` accepts 0 or more and refuses anything else. |
| 13 | `tests/test_settings_kinds.py` | Modify | The `review` kind writes `finding_returns` (0, and empty for the default). |
| 14 | `plugins/factory/sdlc/flows/feature-delivery.json` | Modify | The build `makes` `answers.json`, and the gate reads it as input `answers` beside `author`, so the engine's "nothing changed" sees the answers. A shipped flow, not this repo's rules. |
| 15 | `plugins/factory/sdlc/flows/quick-change.json` | Modify | The same for the quick flow's build and gate; its build's own `after` list starts with `factory lenses --answers "$FACTORY_OUT"`. |
| 16 | `engine/tests/test_scenarios.py` | Modify | The stand-in build answers by key in `answers.json`; when the bar sent it nothing it keeps none, and the block's after action keeps the empty file. The stand-in code lens names its `rule`. |
| 17 | `engine/tests/test_flows_desk.py` | Modify | The build's drawer says it must make `build.md` and `answers.json`. |
| 18 | `plugins/factory/sdlc/blocks/implement-feature.toml` | Modify | Its default `after` keeps the build's answers by code (`factory lenses --answers "$FACTORY_OUT"`), after the design's check and before the project's gate. A shipped block, not this repo's rules. |
| 19 | `plugins/factory/sdlc/blocks/quick-change.toml` | Modify | The same after action, first in its default `after`. |
| 20 | `tests/test_reentry.py` | Modify | The fixture flows gain `kept-answers`: the gate fixture whose build runs `factory lenses --answers "$FACTORY_OUT"` after the agent, as the shipped build blocks do. |

## Technical Design

### Before and after

Before: the bar fails at most once after each answer from the person (`cause="the review's findings at the bar"`,
`facts={"answer": seq}`). After that it passes, and every finding at the bar is "open" for the person. A finding's `id` is a digest of
its words, so a lens that rewords a finding makes a new id, and nothing ties one round's findings to the next.

After: each finding is routed by its **key**, using the run's record since the person last answered (`lenses.answered_at`):

```
gate (review.json: findings with keys)            build (answers.json: {key: fixed|stands, why})
        │                                                  ▲
        ▼                                                  │ fails: the findings for the build, by key
bar ── lenses.route(at_bar, sent_of(...), answers_of(...), returns(cfg)) ──┐
        │ every finding answered or at the bound                           │
        ▼                                                                  │
review-gate.md: "Open at the bar", each with why ── merge question        bar.json {"sent": [keys]} (the record of sends)
```

For each finding at the bar, `lenses.route` decides, in this order:

| The record says | Goes to | Why shown |
|---|---|---|
| The build answered its key since it last went there | person | answered and still held, with the build's answer |
| Not answered, that key sent fewer than `returns(cfg)` times, whatever round it was first raised in | build | new (never sent) or not answered (sent n times) |
| Not answered, that key sent `returns(cfg)` times | person | at the bound (or new, when the bound is 0) |

The bar fails when any finding goes to the build. The failure lists only those findings, each with its key, plus the
`answers.json` shape. Its facts are `{"answer": seq, "sent": "key:n …"}`, where each key's count goes up by one every
time it is sent. So no two sends have the same cause, and the engine's rule (`flow._failed_again`) never asks the
person about a send. When no finding goes to the build, the bar passes, and the person's findings lead the
`## Review gate` block, each with why it is open. The merge question shows that block (`approve-merge` reviews
`review-gate.md`, and `report-merge` reads it). That block is how "the merge page says for each finding which of the
three it is".

### How a finding keeps its key

- A finding's key is its identity, made by code from what it is about, never from its words or its lines: in a code
  review, a digest of its lenses, the rule it names and its file (`about`: the rule, case and spacing aside, and the
  first path its place names, its lines left out; `fingerprint`). Code-scanning tools track one issue across runs the
  same way, by a fingerprint of rule and location, never by the reporter's wording or line number. A second finding of
  the same kind in one report is told apart by its count, as theirs is. A code lens names the defect in a new field,
  `rule` (code mode only, like `again`, and required there: a practice's rule id, else a short name for this defect
  that no other finding of that lens on that file has, now or earlier). A finding with no rule (the gate's own
  SPECS_CHECK, one an older report carries) is no identity of a file: its `fingerprint` digests its words, and it is
  never matched by `about`. Design mode keeps `finding_id` (a digest of the words), since its marks stand by id.
- The review report gives each finding an `id`, and `key(f)` reads it.
- In an incremental review, a re-run lens (code mode) is shown its earlier findings, each with its key and the build's
  answer to it (`_again`, fed by `_rereview` from `answers_of`). The lens is asked to report again any finding that
  neither the change nor the answer resolves, with `"again": "<key>"`.
- `build_report` (`_keyed`) turns a valid `again` into the finding's `id`. It is valid only when it is one of that
  lens's own earlier keys; any other `again` is dropped. A finding named by `again` is marked `SAME` in the report,
  and so is a carried finding: only a `SAME` finding carries the build's answer to its key to the person (`route`). A
  finding the re-run lens calls new that matches one of that lens's earlier findings by rule and file (`about`) takes
  that earlier key, and so its count, but not its answer, which was given to a finding the lens did not name: it goes
  to the build while under the bound, with that answer named beside it. Each earlier key is taken once. A finding with no earlier key gets its own `fingerprint` after the merge. `merged` groups findings by
  `id` when one is set, and otherwise by place and words, as before. Carried lenses keep their earlier findings and ids,
  as they do today.
- Design mode is unchanged. A design review's marks (`applied`, `why`) stand by id. If a design finding reported again
  took its earlier key, it would also take the earlier "applied" mark. So only code mode carries keys; the bar exists
  only in code mode.

### The build's answers: a typed file

`answers.json` sits in the build's folder for kept files:
`{"answers": [{"key": "…", "answer": "fixed|stands", "why": "…"}]}` (`lenses.ANSWERS_SHAPE`, the one owner of the
shape; the bar's failure message and the skills point to it). The bar reads the answers from the run's record
(`answers_of`: every `answers.json` that any step kept after the person's last answer, so a revision's file counts the
same as a build's). The gate also declares the build's file as its input `answers`, only so that the engine's "nothing
changed" sees it (next section); the bar does not read that input. The build agent writes the file when the bar sent
it findings; when the bar sent it nothing since its last send (`owed_answers`, from the run's record), code keeps an
empty one (`{"answers": []}`, `keep_answers`, the build block's after action `factory lenses --answers
"$FACTORY_OUT"`), so the build `makes` it in every round and no agent writes a constant file. When the bar sent it keys
and it kept no file, that after action fails naming the keys, so the same session answers them: no review round and
no count is spent on a file it forgot. An answer that does not fit the shape counts as no answer. The newest file's problems are named in the next
send-back, so the build can fix them.

`build.md` keeps everything it holds today except the `## Answers to the review` section. The gate's `author` input
(`build.md`) is unchanged.

### The bound

`[review] finding_returns`: how many times one finding (one key) may go to the build unanswered, since the person last
answered, before it goes to the person, whatever round it was first raised in. Its default is **derived**,
not chosen. The bar sends a finding back for one of two causes (`config.BAR_SENDS_BACK`: new, then not answered). The engine runs work again once for each distinct cause of a failure before it asks the person
(`flow._failed_again`, and `principles.no-magic-values`: "one retry per distinct cause"). So the default is
`len(BAR_SENDS_BACK)` (`Review.returns()`), which is 2. 0 is allowed: nothing goes to the build, and every finding at the bar reaches the person
as new.

The setting lives in the existing `[review]` section (`config.Review`, home `factory`: live on the config branch). That
gives it all its faces with no new code. `config.declared()` lists it, the `settings` read shows it (`settings.toml:*`),
and the `settings-set` action and the `review` settings kind change it. `IN_FORCE` shows the derived value, not
`null`. `engine/tests/test_every_face.py` holds it to all of these.

### What ends a loop of honest new findings

There is no cap on new findings. A review that finds something new in new code is work for the build. What ends that
loop already exists: the engine asks the person when an agent step comes back with nothing it reads changed
(`flow._no_progress`, which compares the tree and the step's declared inputs, `flow._reads`), and the run's budget. For
that rule to see this loop, the build's answers are part of what the gate reads: the shipped flows declare
`answers: {"from": "build", "file": "answers.json"}` on the gate beside `author`, and the build `makes` `answers.json`
(code keeps `{"answers": []}` when the bar sent it nothing), since a `from` input names a file its step makes. So "nothing changed"
is true only when the code, `build.md` and the answers all stayed the same. The bar still reads the answers from the
run's record (`answers_of`), so a revision's answers count too.

### Decisions

| Decision | Choice | Rationale |
|---|---|---|
| Unit of the loop | The finding's key, scoped to the time since the person's last answer | This is the fact the ask names. A person's `changes` or `revise` starts a new round for every finding, as it does today: they have seen the findings and their words go to the build. |
| How the key crosses rounds | Code makes the key from what the finding is about (lens, rule, file); a re-run lens's `again` names the finding, and a finding it calls new that matches an earlier one of that lens by rule and file takes that key's count | A finding's words and lines change from one review to the next, so neither can be the key; code-scanning tools fingerprint rule and location for the same reason, so the rule names one defect and is required. A key the lens makes up is dropped. Rewording is stopped by identity, not by counting rounds, so the bound stays per finding. That a finding goes to the build first is held by `route`, not by the identity (next row). |
| What a match by rule and file carries | The key's count up to `bound` - 1, never its answer: only a finding that is the one answered goes to the person as answered (not `matched`: the lens names it `again`, a carried one, `SAME`, or one with no rule, keyed by its own words, as the gate's own SPECS_CHECK finding is) | A match by rule and file can be another defect the lens gave the same name, and the earlier finding may have used every send. Carrying the answer, or the whole count, would hand the person a finding the build never had. Capping the count keeps a reworded finding from resetting it and still sends it to the build; a lens that rewords without `again` every round is ended by the engine's "nothing changed" rule and the run's budget, the guards an honest new finding already has. |
| What ends a loop of new findings | The engine's own "nothing changed" rule and the run's budget, with `answers.json` a declared input of the gate | A cap on rounds would hand the person findings the build never saw, the outcome this task exists to stop. Declaring the answers makes "nothing changed" true only when the answers did not change either. |
| Where the answers live | `answers.json` in the build's kept files, read by the bar from the run's record; the gate declares it as input `answers` only for "nothing changed" | It is typed, so code reads it (`principles.code-over-agent`). Reading the record makes `build`, `revise-merge` and the quick flow's build count alike. The build `makes` the file so the gate may declare it, and code keeps the empty one (an after action), so no agent is held to write a constant. |
| Where sends are recorded | `bar.json` kept by each bar attempt | This is the run's own record, the same way `_gate_reports` reads `review.json`. Replaying the routing from older reports would re-derive state that was already decided. |
| Answered and still held | Goes to the person straight away | This is what the ask says: the build answered it, so the person judges the answer, which is shown beside the finding. |
| Shape problems in answers | Named in the next send-back, with no check added after the build | The bar already sends back "not answered", so a new check would be a second path for the same outcome. |
| Mockup | None | The change is a markdown block's lines, not a page. |

### Code Examples

```python
# plugins/factory/sfactory/lenses.py — imports (replace the existing two lines)
from collections.abc import Callable, Mapping
from dataclasses import dataclass
```

```python
# plugins/factory/sfactory/lenses.py — the finding's shape a lens answers (replace ANSWER; AGAIN is code mode's)
ANSWER = ('{"findings": [{"severity": "blocking|major|minor", "place": "<path:line or section>", '
          '"finding": "<what is wrong>", "fix": "<what to do>"%s}], "looked_at": "<what you read>", '
          '"summary": "<what the change does, in two or three sentences>"}')
AGAIN = (', "rule": "<the one defect it is: a practice\'s rule id, else a short name for this defect that no other '
         'finding of yours on that file has, now or in your earlier findings>", '
         '"again": "<in a re-review, the key of your earlier finding this one reports again; else leave it out>"')


def answer_shape(mode: str) -> str:
    return ANSWER % (AGAIN if mode == "code" else "")
# answer_problems(answer, code=False): in code mode a finding's `rule` is required text, as `place` and `finding` are
```

```python
# plugins/factory/sfactory/lenses.py — the build's empty answers, kept by code (`factory lenses --answers FOLDER`)
def owed_answers(run: Any) -> list[str]:
    # the keys of the bar's newest SENT file since `answered_at(run)` that no ANSWERS kept since that send answers
    ...


def keep_answers(out: Path, owed: list[str] | tuple[str, ...] = ()) -> str:
    path = out / ANSWERS
    if path.is_file() and path.stat().st_size > 0:
        return f"{ANSWERS}: the build's, kept"
    if owed:  # the bar sent this build keys and it kept no file: the step fails, the same session answers them
        raise ValueError(f"no {ANSWERS} in {out}, and the review's bar sent this build ... to answer by key: `K`, ...")
    out.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"answers": []}) + "\n")
    return f"{ANSWERS}: no answer, kept (the bar sent this build nothing)"
# main: --answers passes owed_answers(runlog.get($FACTORY_RUN)) ([] by hand), prints the ValueError and exits 1
```

```python
# plugins/factory/sfactory/lenses.py — after `ran_at`, before `render`: the bar's record of each finding

ANSWERS = "answers.json"  # what a build the bar sent findings to keeps: its answer to each, by the finding's key
ANSWER_KINDS = ("fixed", "stands")
ANSWERS_SHAPE = ('{"answers": [{"key": "<the finding\'s key>", "answer": "fixed|stands", "why": "<what you changed, '
                 'or why it stands, with the file and line or the test that shows it>"}]}')
SENT = "bar.json"  # what the bar keeps at each attempt: {"sent": the keys of the findings it sent to the build}
BUILD, PERSON = "build", "person"  # where a finding at the bar goes
NEW, UNANSWERED, ANSWERED, BOUND = "new", "not answered", "answered", "at the bound"  # why it goes there
# NEW, UNANSWERED = config.BAR_SENDS_BACK: the causes the bar sends a finding to the build for; the bound in force is
# `cfg.review.returns()` (config.Review), not a function here


def key(finding: dict[str, Any]) -> str:
    """A finding's key, kept from review to review: its `id` (`build_report`: a finding a lens reports `again` keeps the
    earlier one's), else its digest (`finding_id`)."""
    return str(finding.get("id") or finding_id(finding))


def answered_at(run: Any) -> int:
    """The record's place (a step row's `seq`) of the person's latest answer that sent the work back (`changes` or
    `revise`, as `flow.review_plan` reads their words), or 0 when they have sent nothing back."""
    return max((r.seq for r in run.steps if r.result in ("changes", "revise")), default=0)


def read_answers(path: Path) -> tuple[dict[str, dict[str, str]], list[str]]:
    """The build's answers in an ANSWERS file, by key ({key: {"answer", "why"}}), and why any of them is off
    ANSWERS_SHAPE: an answer off its shape is no answer."""
    found, why = read_report(path)
    if found is None:
        return {}, [why]
    items = found.get("answers")
    if not isinstance(items, list):
        return {}, ["`answers` is a list of objects"]
    answers: dict[str, dict[str, str]] = {}
    problems: list[str] = []
    for n, item in enumerate(items, 1):
        if not (isinstance(item, dict) and isinstance(item.get("key"), str) and item["key"].strip()):
            problems.append(f"answer {n}: `key` names the finding")
        elif item.get("answer") not in ANSWER_KINDS:
            problems.append(f"answer {n} ({item['key']}): `answer` is one of {', '.join(ANSWER_KINDS)}")
        elif not (isinstance(item.get("why"), str) and item["why"].strip()):
            problems.append(f"answer {n} ({item['key']}): `why` says it")
        else:
            answers[item["key"].strip()] = {"answer": item["answer"], "why": item["why"].strip()}
    return answers, problems


def sent_of(run: Any, step: str, since: int) -> tuple[dict[str, int], dict[str, int]]:
    """From the run's record after its place `since`: the times the bar `step` sent each finding to the build (the keys
    in each SENT file its attempts kept), and the place (a step row's `seq`) of the last time."""
    from . import outputs, runlog

    counts: dict[str, int] = {}
    last: dict[str, int] = {}
    for o in runlog.outputs(run.id):
        if o["step"] != step or o["seq"] <= since or SENT not in {k.get("name") for k in o.get("kept") or []}:
            continue
        read = read_report(outputs.folder(run.id, o["step"], int(o["attempt"])) / SENT)[0] or {}
        for k in read.get("sent") or []:
            counts[str(k)] = counts.get(str(k), 0) + 1
            last[str(k)] = o["seq"]
    return counts, last


def answers_of(run: Any, since: int) -> tuple[dict[str, tuple[int, dict[str, str]]], list[str]]:
    """From the run's record after its place `since`: the build's latest answer to each finding, by key, with the place
    of the attempt that kept it ({key: (seq, answer)}, from every ANSWERS file a step kept: a build's, a revision's),
    and what is off its shape in the newest of those files, in words for the build."""
    from . import outputs, runlog

    found: dict[str, tuple[int, dict[str, str]]] = {}
    problems: list[str] = []
    for o in runlog.outputs(run.id):
        if o["seq"] <= since or ANSWERS not in {k.get("name") for k in o.get("kept") or []}:
            continue
        answers, said = read_answers(outputs.folder(run.id, o["step"], int(o["attempt"])) / ANSWERS)
        problems = [f"{ANSWERS} of {o['step']} (attempt {o['attempt']}): {p}" for p in said]
        found.update({k: (o["seq"], a) for k, a in answers.items()})
    return found, problems


@dataclass(frozen=True)
class Route:
    """Where one finding at the bar goes (`route`): to the build or the person, why, the times it went to the build
    before, and the build's answer when it gave one ({} when not)."""

    finding: dict[str, Any]
    key: str
    to: str  # BUILD or PERSON
    why: str  # NEW, UNANSWERED, ANSWERED or BOUND
    sent: int
    answer: dict[str, str]


def route(at: list[dict[str, Any]], sent: Mapping[str, int], answered: Mapping[str, dict[str, str]],
          bound: int, before: Mapping[str, dict[str, str]] | None = None) -> list[Route]:
    """Each finding at the bar, routed by its key: one the build answered since it last went there (`answered`) goes to
    the person, the answer beside it; one it has not answered goes to the build, new or not answered, while it went
    there fewer than `bound` times (`returns`), and to the person once it reached the bound. Nothing is judged from a
    finding's words."""
    out: list[Route] = []
    for f in at:
        k = key(f)
        n = sent.get(k, 0)
        # an answer to its key given to another finding goes along, for `routed`: a matched one's, or one given before
        # the key last went to the build (`before`, from the bar: that send was for a matched finding)
        earlier = dict(answered.get(k) or (before or {}).get(k) or {})
        if k in answered and not matched(f):  # named `again`, carried, or keyed by its own words: the answer is its own
            out.append(Route(f, k, PERSON, ANSWERED, n, dict(answered[k])))
        elif (min(n, max(bound - 1, 0)) if matched(f) else n) < bound:  # held by rule and file alone: the build
            out.append(Route(f, k, BUILD, UNANSWERED if n else NEW, n, earlier))  # has it before the person can
        else:
            out.append(Route(f, k, PERSON, BOUND if n else NEW, n, earlier))
    return out


def _times(n: int) -> str:
    return f"{n} time{'s' if n != 1 else ''}"


def matched(finding: dict[str, Any]) -> bool:
    return not finding.get(SAME) and bool(about(finding)[0])  # its key by rule and file alone, never named `again`


def routed(routes: list[Route], bound: int) -> list[str]:
    """Each routed finding as one line: its key, the finding (`lines`), and why it goes where it goes."""
    out: list[str] = []
    for r, line in zip(routes, lines([r.finding for r in routes])):
        # `said`: an answer on its key; `earlier`: " The build's answer on its key (<said>) was to an earlier finding
        # the review did not name again, so it is not this finding's." when there is one
        if r.why == ANSWERED:
            why = f"Still held after the build answered it ({r.answer['answer']}): {r.answer['why'].rstrip('.')}."
        elif r.sent and r.to == BUILD and matched(r.finding):
            why = (f"Matched by rule and file to an earlier finding that went to the build {_times(r.sent)}; the review "
                   "did not name it again, so it goes to the build before it can reach the person." + earlier)
        elif r.why == BOUND and said:  # the key's count holds the sends of the earlier finding the build answered
            why = (f"At the bound: its key went to the build {_times(r.sent)}, counting the sends of an earlier finding "
                   f"on it that the build answered ({said}) and the review did not name again; this finding has no "
                   f"answer of its own (`[review] finding_returns` = {bound}).")
        elif r.why == BOUND:
            why = (f"At the bound: it went to the build {_times(r.sent)} and was never answered "
                   f"(`[review] finding_returns` = {bound}).")
        elif r.why == UNANSWERED:
            why = f"Not answered: it went to the build {_times(r.sent)} before." + earlier
        elif r.to == BUILD:
            why = "New." + earlier
        else:
            why = f"New: the bound (`[review] finding_returns` = {bound}) sends nothing to the build."
        out.append(f"- `{r.key}` {line[2:]} {why}")
    return out


def counted(routes: list[Route]) -> str:
    """How many routed findings there are of each why, in words: `2 answered and still held, 1 at the bound`."""
    said = {ANSWERED: "answered and still held", BOUND: "at the bound", NEW: "new", UNANSWERED: "not answered"}
    return ", ".join(f"{n} {said[w]}" for w in (ANSWERED, BOUND, NEW, UNANSWERED)
                     if (n := sum(r.why == w for r in routes)))
```

```python
# plugins/factory/sfactory/lenses.py — render (replace the whole function)
def render(report: dict[str, Any], bar: tuple[str, ...], open_lines: list[str] | None = None,
           ran_at: dict[str, int] | None = None) -> str:
    """The `## Review gate` block the PR's body carries, from the report: what was reviewed, each lens's verdict,
    the findings at the bar and those left. `open_lines`: the findings at the bar the person decides at the merge
    question (`routed`: each with why, the build's answer beside one it answered), which lead the block. `ran_at`: the
    attempt each lens ran at, from the run (`ran_at`); without it (outside a run) no attempt is named."""
    at, below = at_bar(report, bar), below_bar(report, bar)
    head, base = report.get("head", "?"), report.get("base", "?")
    why = str(report.get("why") or "").strip().rstrip(".")
    how = (f" {str(report['review']).capitalize()}" + (f", because {why}" if why else "") + "."
           if report.get("review") else "")
    when = ran_at or {}
    out = ["## Review gate", ""]
    if open_lines:
        out += ["**Open at the bar:** each is yours to decide at the merge question: the build answered it and the "
                "review still holds it, or it reached the bound.", "", *open_lines, ""]
    out += [f"Reviewed `{head}` against `{base}`.{how} The bar: every finding in the change, and "
            f"{', '.join(bar)} anywhere.", "", "**Lenses:**"]
    for e in report.get("lenses", []):
        ran = "carried forward" if e.get("carried") else "ran"
        if e["name"] in when:
            ran += f" {'from' if e.get('carried') else 'at'} attempt {when[e['name']]}"
        ran += f", because {e['why']}" if e.get("why") else ""
        out.append(f"- {e['name']}: {ran}: {verdict(report, e['name'])}")
    skipped = "; ".join(f"{s.get('name')}: {s.get('why', '')}" for s in report.get("skipped", []) if isinstance(s, dict))
    out.append(f"**Lenses skipped:** {skipped or 'none'}")
    if report.get("complete") is False:
        out.append("**The lens list was incomplete: every lens of the mode ran.**")
    out += ["", "### Verdict", "", ("Request changes: findings at the bar remain." if at else
                                    "Approve: no finding at the bar.")]
    if report.get("summary"):
        out += ["", "### What it changes", "", str(report["summary"])]
    if not open_lines:
        out += ["", "### At the bar", "", *(lines(at) or ["none"])]
    out += ["", "### Left, filed", "", *(lines(below) or ["none"])]
    return "\n".join(out) + "\n"
```

```python
# plugins/factory/sfactory/lenses.py — _again (replace the whole function)
def _again(name: str, rereview: dict[str, Any], earlier: dict[str, Any] | None) -> str:
    """What a lens that runs again in an incremental review is told: what moved, the person's words, its own earlier
    findings and where the author answered them. In code mode each earlier finding carries its key and the build's
    answer to it (`rereview["answers"]`, by key), and a finding the lens reports again names that key (`again`), so the
    bar knows it from round to round. A lens that was not in the earlier review reviews it all."""
    if rereview.get("review") != "incremental" or earlier is None or not any(
            e.get("name") == name and e.get("reported") is True for e in earlier.get("lenses", [])):
        return ""
    mine = [f for f in earlier.get("findings", []) if name in f.get("lenses", [])]
    author = rereview.get("author", "")
    code = rereview.get("mode") != "design"
    what = "the change" if code else "the design"
    if code:
        answers = rereview.get("answers") or {}
        listed = [f"- `{key(f)}` {line[2:]}"
                  + (f" The build: {answers[key(f)]['answer']}, {answers[key(f)]['why'].rstrip('.')}."
                     if key(f) in answers else " The build gave no answer to it.")
                  for f, line in zip(mine, lines(mine))]
    else:
        listed = lines(mine)
    return (f"This is a re-review. Since the last review {what} moved as "
            f"`git diff {rereview.get('since', '')} HEAD` shows, and the person said: {rereview.get('words') or 'nothing'}. "
            "Your earlier findings: " + ("\n" + "\n".join(listed) + "\n" if mine else "none. ")
            + (f"The author answered them in `{author}`. " if author else "The author said nothing on them. ")
            + "Say for each whether the change resolves it or the author's reason holds; report again, at its "
            "severity, each that neither does" + (", with `again`: its key" if code else "") + ". Then review what "
            "moved, and report on an untouched part only what the move breaks.")
```

```python
# plugins/factory/sfactory/lenses.py — answer_problems (replace the whole function)
def answer_problems(answer: object) -> list[str]:
    """Why a lens's answer is off its shape (ANSWER), [] when it keeps it."""
    if not isinstance(answer, dict):
        return ["the answer is not a JSON object"]
    found = []
    findings = answer.get("findings")
    if not isinstance(findings, list) or not all(isinstance(f, dict) for f in findings):
        return ["`findings` is a list of objects (empty when there are none)"]
    for n, item in enumerate(findings, 1):
        if item.get("severity") not in SEVERITIES:
            found.append(f"finding {n}: `severity` is one of {', '.join(SEVERITIES)}")
        for key_ in ("place", "finding"):
            if not (isinstance(item.get(key_), str) and item[key_].strip()):
                found.append(f"finding {n}: `{key_}` says it")
        for key_ in ("fix", "again"):
            if not isinstance(item.get(key_, ""), str):
                found.append(f"finding {n}: `{key_}` is text")
    if not (isinstance(answer.get("looked_at"), str) and answer["looked_at"].strip()):
        found.append("`looked_at` says what the lens read")
    lessons = answer.get("lessons", [])
    if not isinstance(lessons, list) or not all(isinstance(x, dict) for x in lessons):
        return [*found, "`lessons` is a list of objects"]
    for n, lesson in enumerate(lessons, 1):
        if not (isinstance(lesson.get("reason"), str) and lesson["reason"].strip()):
            found.append(f"lesson {n}: `reason` says it in a few words")
        found += [f"lesson {n}: `{k}` is text" for k in ("words", "rule", "same_as")
                  if not isinstance(lesson.get(k, ""), str)]
    return found
```

```python
# plugins/factory/sfactory/lenses.py — _keyed (new, before `merged`) and merged (replace the whole function)
SAME = "again"  # the report's mark on a finding that is its earlier one by the lens's word, or carried as it stood


def _keyed(findings: list[dict[str, Any]], name: str, earlier: list[dict[str, Any]]) -> list[dict[str, Any]]:
    free = {key(f): about(f) for f in earlier}
    out = [{**{k: v for k, v in f.items() if k != "again"}, "lenses": [name]} for f in findings]
    for f, said in zip(out, findings):
        if (again := said.get("again")) in free:  # named: that finding, its answer with it
            del free[again]
            f["id"], f[SAME] = again, True
    for f in out:  # called new: the first free earlier key about the same rule and file, never an empty rule
        what = about(f)
        if "id" not in f and what[0] and (k := next((k for k, a in free.items() if a == what), None)) is not None:
            del free[k]
            f["id"] = k
    return out


def merged(findings: list[dict[str, Any]], order: list[str]) -> list[dict[str, Any]]:
    """One finding per key (an `id` it carries: a finding reported again, or one a carried lens holds) or else per
    place and problem (the same words, case and spacing aside), at the highest severity any lens gave it, naming every
    lens that raised it (in `order`); blocking first. Nothing is judged or dropped."""
    by: dict[str | tuple[str, str], dict[str, Any]] = {}
    for f in findings:
        kept = by.setdefault(f.get("id") or _same(f), {**f, "lenses": []})
        kept["lenses"] = [n for n in order if n in {*kept["lenses"], *f["lenses"]}]
        kept["severity"] = min(kept["severity"], f["severity"], key=SEVERITIES.index)
        kept["fix"] = kept.get("fix") or f.get("fix", "")
    return sorted(by.values(), key=lambda f: SEVERITIES.index(f["severity"]))
```

```python
# plugins/factory/sfactory/lenses.py — build_report (replace the whole function)
def build_report(cfg: config_mod.Config, out: Path, save: bool = True) -> dict[str, Any]:
    """`factory lenses --report`: the review's report (REPORT) from the plan and the answers, saved in `out` (unless
    not `save`: what a check compares the kept report with). A lens
    the plan carries stands with its findings as the earlier report has them; in code mode, a requirement whose cited
    test the change edits while it leaves the requirement alone is the gate's own finding (SPECS_CHECK), and a finding a
    lens reports `again` keeps the key of its earlier one (`_keyed`), so the bar knows it from round to round. Each
    finding has its `id` (that key, else `finding_id`); the marks the earlier report and a report already in `out` hold
    on an id (MARKS: a design review's `applied` and `why`) are kept, and nothing else of it: the findings are the
    answers'. Raises ValueError while `check_lenses` finds the run not done."""
    if problems := check_lenses(out):
        raise ValueError("; ".join(problems))
    plan = read_plan(out)[0]
    assert plan is not None
    earlier = read_report(Path(plan["earlier"]))[0] if plan.get("earlier") else None
    code = plan.get("mode", "code") == "code"
    entries, findings, summary, lessons = [], [], "", []
    for e in plan["lenses"]:
        if e["rerun"]:
            answer = json.loads(Path(e["answer"]).read_text())
            lessons += answer.get("lessons", [])
            entries.append({"name": e["name"], "reported": True, "why": e["rerun_why"], "looked_at": answer["looked_at"]})
            # a design review's marks stand by id: only the code mode carries a key, so no mark passes to a finding
            mine = {key(f) for f in (earlier or {}).get("findings", []) if e["name"] in f.get("lenses", [])} \
                if code else set()
            findings += [_keyed(f, e["name"], mine) for f in answer["findings"]]
            summary = summary or str(answer.get("summary") or "")
            continue
        before = next((x for x in (earlier or {}).get("lenses", []) if x.get("name") == e["name"]), {})
        entries.append({"name": e["name"], "reported": True, "carried": True, "why": e["rerun_why"],
                        **({"looked_at": before["looked_at"]} if before.get("looked_at") else {})})
        findings += [{**f, "lenses": [e["name"]]} for f in (earlier or {}).get("findings", [])
                     if e["name"] in f.get("lenses", [])]
    root = Path(plan["root"])
    if code and (root / cfg.specs.dir).is_dir():
        entries.append({"name": SPECS_CHECK, "reported": True,
                        "looked_at": f"the `Proven by:` lists in {cfg.specs.dir}/"})
        from . import specs
        findings += [{"lenses": [SPECS_CHECK], "severity": "major", "place": f"{spec} `{slug}`",
                      "finding": f"the change edits {test.partition('::')[0]}, which this requirement cites as its "
                                 "proof, and leaves the requirement as it was",
                      "fix": "say in the requirement what the test now proves, or why it still proves it as written"}
                     for spec, slug, test in specs.citing(root, cfg.specs.dir, cfg.tasks_id_pattern, plan["files"])
                     if spec not in plan["files"]]
    if save:  # a check that compares builds it in memory and keeps nothing
        _keep_lessons(plan, out, lessons)
    order = [e["name"] for e in entries]
    # the marks stand by id: the earlier report's (a carried finding was judged there), then this one's
    marks = {**(_marks(Path(plan["earlier"])) if plan.get("earlier") else {}), **_marks(out / REPORT)}
    found = [{**f, "id": f.get("id") or finding_id(f)} for f in merged(findings, order)]
    report = {"head": plan["head"], "base": plan["base"], "review": plan["review"], "why": plan["why"],
              "complete": plan["complete"], "summary": summary or str((earlier or {}).get("summary") or ""),
              "lenses": entries, "skipped": [{"name": s["name"], "why": s["why"]} for s in plan["skipped"]],
              "findings": [{**f, **marks.get(f["id"], {})} for f in found]}
    if code:  # where each finding is, against the diff the lenses read: the bar's to hold
        report = scoped(report, root)
    if save:
        (out / REPORT).write_text(json.dumps(report, indent=2) + "\n")
    return report
```

```python
# plugins/factory/sfactory/lenses.py — _rereview (replace the whole function)
def _rereview(cfg: config_mod.Config, chosen: list[dict[str, Any]], mode: str = "code") -> dict[str, Any] | None:
    """In a flow's step that ran before (FACTORY_RUN, FACTORY_STEP): what it reviews again (`flow.review_plan`), in
    the review's `mode`, with the build's answers by key since the person last answered (`answers_of`)."""
    from . import flow, runlog

    run = runlog.get(os.environ.get("FACTORY_RUN", ""))
    step = os.environ.get("FACTORY_STEP", "")
    if run is None or not step:
        return None
    with flow.at_ref(cfg.root, config_mod.revision(cfg.root, cfg.default_branch, run.id)) as project:
        plan = flow.review_plan(project, run, step, cfg.root, chosen, mode)
    answers = {k: a for k, (_, a) in answers_of(run, answered_at(run))[0].items()}
    # the author's account (the step's input `author`) and the answers, handed to a lens only beside its own findings
    return plan and {**plan, "author": os.environ.get("FACTORY_IN_AUTHOR", ""), "answers": answers, "run": run.id,
                     "subject": run.subject}
```

```python
# plugins/factory/sfactory/cli.py — review_bar (replace it, and delete `answered_at` and `sent_back` below it)
def review_bar(cfg: config_mod.Config, run: Any, given: Callable[[str], str]) -> str:
    """The `bar` step: the review gate's report (input `review`) held to the bar (input `fix`; `lenses.at_bar`: every
    finding in the change, and the bar's severities anywhere), each finding routed by its key (`lenses.route`) from
    the run's record since the person last answered (`lenses.answered_at`): the times the bar sent it to the build
    (`lenses.sent_of`, the SENT file each attempt keeps) and the build's answer to it since the last time
    (`lenses.answers_of`). One the build has not answered goes back, new or not answered, until it went back
    the bar sent the build findings `cfg.review.returns()` times since the person last answered; one the build answered that the review still holds, or one at the bound, is the
    person's. Any finding for the build fails the step, listed by key, so its `on_fail` sends them back; that
    failure's facts are the keys and their counts, so no two sends are one cause and the engine's rule never asks for
    one. With none for the build it passes, the person's findings open at the head of the `## Review gate` block
    (review-gate.md), each with why. What is outside the change and below the bar is one task for later (tasks.json,
    filed by the step that files what the run kept). The summary."""
    import os

    from . import delivery, lenses
    from .tasks import steps as task_steps

    if run is None:
        raise delivery.DeliveryError("this runs inside a flow run (no FACTORY_RUN)")
    report, why = lenses.read_report(Path(given("review"))) if given("review") else \
        (None, f"give the review gate's {lenses.REPORT} (input `review`)")
    if report is None:
        raise delivery.DeliveryError(why)
    bar = lenses.bar_of(given("fix"))
    step = os.environ.get("FACTORY_STEP", "")
    since = lenses.answered_at(run)
    sent, last = lenses.sent_of(run, step, since)
    found, problems = lenses.answers_of(run, since)
    answered = {k: a for k, (seq, a) in found.items() if seq > last.get(k, since)}  # given since it last went back
    before = {k: a for k, (_, a) in found.items() if k not in answered}  # given to a finding sent before the last send
    bound = cfg.review.returns()
    routes = lenses.route(lenses.at_bar(report, bar), sent, answered, bound, before)
    back = [r for r in routes if r.to == lenses.BUILD]
    out = Path(os.environ.get("FACTORY_OUT") or Path.cwd())
    (out / lenses.SENT).write_text(json.dumps({"sent": [r.key for r in back]}) + "\n")
    (out / "review-gate.md").write_text(lenses.render(report, bar, [] if back else lenses.routed(routes, bound),
                                                      lenses.ran_at(_gate_reports(run, Path(given("review"))))))
    left = lenses.lines(lenses.below_bar(report, bar))
    (out / task_steps.KEPT_TASKS).write_text(json.dumps({"tasks": [{
        "title": task_steps.left_title(cfg, run),
        "body": "\n".join(left) + f"\n\n{task_steps.LEFT} run `{run.id}`.\n"}] if left else []}))
    if back:
        raise delivery.DeliveryError(
            f"{len(back)} finding{'s' if len(back) != 1 else ''} at the review's bar for the build (in the change, or "
            f"{', '.join(bar)}). Fix each, or say why it stands: answer each by its key in {lenses.ANSWERS} in your "
            f"folder for kept files, as {lenses.ANSWERS_SHAPE}; one left without an answer comes back to you, and the "
            "next review reads your answers:\n" + "\n".join(lenses.routed(back, bound))
            + "".join(f"\n{p}" for p in problems),
            cause="the review's findings at the bar",
            facts={"answer": str(since), "sent": " ".join(f"{r.key}:{r.sent + 1}" for r in back)})
    if routes:
        return (f"{len(routes)} finding{'s' if len(routes) != 1 else ''} at the bar for you at the merge question "
                f"({lenses.counted(routes)}): the block shows them first, each with why")
    return f"Nothing at the review's bar (in the change, or {', '.join(bar)})"
```

```python
# plugins/factory/sfactory/config.py — class Review (replace the whole class)
@dataclass
class Review:
    """What a "You decide" step shows when it sets nothing (D-31): a starting set from the catalog, or views, and how
    much; an optional form (a template's name). `factory sdlc check` checks the names against the catalog. And how a
    review runs: lenses at once, and how many times one finding goes back to the build unanswered (the bar)."""

    set: str = ""
    views: list[str] = field(default_factory=list)
    detail: str = ""
    form: str = ""
    lenses_at_once: int | None = None  # lenses a review runs at once (`factory lenses --changed`); none: every one chosen
    finding_returns: int | None = None  # times one finding goes to the build unanswered before the person is asked
    # (`factory step bar`); none: derived, `Review.returns()`
```

```python
# plugins/factory/sfactory/config.py — just above IN_FORCE (new), and one entry added to IN_FORCE after "budgets"
# built: Review.returns() holds the derived default and BAR_SENDS_BACK the causes; config imports nothing from lenses


#   inside IN_FORCE, after the "budgets" entry:
#   "review.finding_returns": lambda c, raw: c.review.returns(),
```

```python
# plugins/factory/sfactory/config.py — in parse, right after the review.lenses_at_once check
    if cfg.review.finding_returns is not None and (type(cfg.review.finding_returns) is not int
                                                   or cfg.review.finding_returns < 0):
        raise ConfigError(f"{path}: review.finding_returns is a whole number, 0 or more")
```

```python
# plugins/factory/sfactory/settingskinds.py — the review kind's words (replace the `_review` line)
_review = _section("review", config_mod.Review, "what a review shows, how many lenses it runs at once, and how many "
                   "times one finding goes back to the build unanswered", "Reviews")
```

The module docstring's `review` line in `settingskinds.py` becomes:
`review         [review] in .factory.toml: what a "You decide" step shows, lenses_at_once (empty: every lens a review chose) and finding_returns (empty: derived)`.

`review-bar.toml` `does` becomes: "Reads the review gate's report (input `review`, its review.json) and holds it to the
bar: every finding on a file the change touched, and those of the severities in input `fix` anywhere (blocking always).
It changes nothing in the work. Each finding at the bar is routed by its key from the run's record: one the build has
not answered goes back to the build (new, or not answered) while the bar has sent the build findings fewer than `[review] finding_returns` times; one the
build answered by its key in answers.json that the review still holds, or one at that bound, goes to the person.
Findings for the build fail it and print, so its `on_fail` sends them back. With none for the build it passes, the
person's findings open at the head of the `## Review gate` block (review-gate.md), each with why. It keeps bar.json
(the keys it sent) and what is outside the change and below the bar as one task for later (tasks.json)." `makes` stays
as it is: `bar.json` is a record, not an input of any step.

`implement-feature/SKILL.md` line 32 and the matching sentence in `quick-change/SKILL.md` become: "When the review's bar
sent it back, the paragraph lists the findings at the bar, each with its key: fix each, or, when you hold it stands, say
why. Answer every one by its key in `answers.json` in your folder for kept files, in the shape the paragraph gives
(`fixed` with what you changed, or `stands` with why, and the file and line or the test that shows it). One you leave
without an answer comes back to you as not answered; one you answered that the next review still holds goes to the
person with your answer beside it." `review-code/SKILL.md` line 43's sentence ending "where the author answered them"
becomes "its earlier findings, each with its key and the build's answer to it".

`docs/factory-sdlc.md`: in the bar paragraph (lines 122–126), the sentences from "Findings at the bar go back to the
build" to "however a reviewer words it" are replaced. The new text describes per-key routing: the build answers by key
in `answers.json`; one with no answer goes back as not answered, up to `[review] finding_returns`; one answered and
still held, or at the bound, goes to the merge question, shown first with why; a lens names `again` with the key of a
finding it reports again; and a person's `changes` or `revise` starts each finding's count again. Line 1148's summary
of the bar becomes "back to build by each finding's key until the build answers it or it reaches `[review]
finding_returns`; what the build answered and the review still holds goes on, open, to your merge approval".

`docs/factory-toml.md`, `[review]` block, after `lenses_at_once`:
`finding_returns = 2           # times one finding goes back to the build unanswered before you are asked; default: one per cause the bar sends it back for (new, not answered)`.
The "where each setting lives" row becomes `` | `[review]` | `detail`, `finding_returns`, `form`, `lenses_at_once`, `set`, `views` | live: config branch | ``.

## Principles

- principles.reuse: This reuses the review report's `id` as the key, the bar step and its `on_fail`, the run's
  kept-file record (`runlog.outputs`, the way `_gate_reports` reads `review.json`), the existing `[review]` settings
  section with its `review` kind and `settings-set` action, the engine's cause-and-facts rule (`_failed_again`), a
  declared gate input (`answers` from the build) so the engine's own "nothing changed" rule (`flow._no_progress`,
  `flow._reads`) sees the answers, and a block's `after` actions for the empty file code keeps. Weighed and rejected: a
  cap on rounds (it handed the person findings the build never had), a new check after the build that refuses a file
  off its shape (the bar already sends such a finding back as not answered), and replaying old reports instead of
  `bar.json` (it would re-derive what was already decided). New: two kept files, `answers.json` and `bar.json`. No
  existing record holds the build's typed answers or the bar's sends per key.
- principles.a-flow: No engine code changes. The routing happens in the bar step's script, and the route back is still
  the flow's `on_fail`. The shipped flows' JSON changes only to declare the answers: the build `makes` `answers.json`,
  the gate reads it as input `answers`, and the quick flow's build, which sets its own `after`, names the after action
  that keeps the empty file (the feature flow's build takes it from its block). A project changes the bound through its
  settings, or `fix` through the step's input.
- principles.generic: Nothing here names a project or a flow. Any flow with a `bar` step and any build skill that
  writes `answers.json` works, and so do the shipped feature-delivery and quick-change flows, and every flow that
  extends them.
- principles.root-cause: The root cause is that the bound counts rounds after each answer from the person, while the
  fact that matters is per finding (did the build have it, and what did it say). Routing by key covers the whole class:
  a finding the build did not name and one first raised in a later review are both "not answered" or "new" by
  construction, whatever their wording.
- principles.simple: There are two kept files, one setting and one routing function. The table of three outcomes is
  the ask's own list. Shape problems in answers are only named in the next send-back, and no new check or page is
  added. The flows' JSON gains one declared input and one made file, and the build blocks one after action.
- principles.prior-art: Read: GitHub's "require conversation resolution before merging" and Gerrit's unresolved
  comments, where the unit is the comment and an unanswered one blocks. Taken from them: the unit is the finding, and
  an unanswered one blocks without a person repeating it. Left out: a person resolving each thread; here the build
  answers by key and the person sees only what was answered and is still held, or what reached the bound.
- principles.scales: Routing is per key over a report of any size. The labels are data (`counted`'s map), and a new
  lens or flow needs nothing.
- principles.a-setting: The bound is `[review] finding_returns` in the existing section, with a derived default and a
  test. 0 is allowed (send nothing back).
- principles.one-owner: `lenses.py` owns the key (`key`), the answers shape (`ANSWERS_SHAPE`, which the failure
  message prints and the skills point to) and the record readers. `answered_at` moves there from `cli.py`, so there is
  one copy. The build's answers live only in `answers.json`, and `build.md` loses its answers section.
- principles.one-pattern: No page. The lines are the review block's markdown, drawn by `lenses.render`.
- principles.decision-first: The block leads with the open findings. Each one says why it is the person's (answered
  and still held, with the build's answer; at the bound; new), before the lens verdicts.
- principles.no-magic-values: Routing follows the run's record (sends, answers, the person's last answer). The bound's
  default is derived: one per distinct cause the bar sends a finding back for (`len(config.BAR_SENDS_BACK)`), the same "one retry
  per distinct cause" rule the engine applies (`flow._failed_again`). The tests write records and do not sleep.
- principles.code-over-agent: Code decides where each finding goes, counts the sends, reads the answers, keeps the
  empty answers file when the bar sent nothing, and shows each earlier finding with its rule and answer in the lens's
  prompt. The build agent keeps only the judgment (fix it, or say why it stands). The lens agent keeps only whether a
  finding still holds, names the defect, and names the key it reports again.

## Constraints & Verification

- Names: `lenses.ANSWERS = "answers.json"`, `lenses.SENT = "bar.json"`, `lenses.Route`, `lenses.route`,
  `lenses.routed`, `lenses.counted`, `Review.returns`, `lenses.key`, `lenses.answered_at`, `lenses.sent_of`,
  `lenses.answers_of`, `lenses.read_answers`, `lenses._keyed`, `lenses.SAME`, `lenses.keep_answers` (`factory lenses
  --answers FOLDER`); setting `[review] finding_returns`.
- `cli.answered_at` and `cli.sent_back` are deleted, not re-exported. `cli.review_bar` calls `lenses.answered_at`.
- `lenses.render`'s third parameter becomes `open_lines: list[str] | None`, replacing `open_at_bar: bool`. Every caller
  is updated (`cli.review_bar`, `lenses.main --render`, the tests).
- `runlog`, `outputs` and `flow` are imported lazily inside the functions that read the record, as `_rereview` does
  today. `config.py` imports nothing from `lenses`: `lenses` reads `config.BAR_SENDS_BACK`.
- Errors:
  - A missing or unreadable `answers.json` counts as no answer. Its problems (newest file only) go at the end of the
    send-back.
  - An `again` that is not one of that lens's earlier keys is dropped, and the finding is new.
  - A `bar.json` that cannot be read counts as no sends for that attempt.
  - `finding_returns` below 0 or not an integer raises `ConfigError`, and the `review` kind and `settings-set` refuse
    it.
- The flows' JSON changes only to add the gate's `answers` input, the build's `answers.json` in `makes` and, in the
  quick flow's own build `after`, the action that keeps the empty file; the gate's `author` input stays `build.md`.
- Never carry an answer to a finding the lens did not name `again`: a match by rule and file carries the count only.
- Do not carry keys in design mode: marks stand by id.
- Do not read a finding's words to decide where it goes.

## Testing Approach

| # | Test | File | Kind or tier | Description |
|---|------|------|--------------|-------------|
| 1 | `Bar.test_a_new_finding_after_the_builds_round_goes_to_the_build_not_the_person` | `tests/test_gate_contract.py` | integration (flow, no agent) | Review 1 holds K, so the bar fails. The build answers K `stands` in `answers.json`. Review 2 holds K (same id) and a new N, so the bar fails listing only N ("New."), and K is not in the failure. The build answers N `fixed`. Review 3 holds K only, so the bar passes, and the block's open line for K carries "Still held after the build answered it (stands): …". The next step is `approve-merge`. (AC 1, 3) |
| 2 | `Bar.test_a_finding_the_build_did_not_answer_goes_back_as_not_answered` | `tests/test_gate_contract.py` | integration (flow, no agent) | Review holds K, so the bar fails. The build writes no answers. Same review, so the bar fails again, and the excerpt has "Not answered: it went to the build 1 time before.". The next step is `build`, not a question, and `flow.asks_again` is "". The build again leaves no answer. Same review, so the bar passes (the default bound is 2), and K's line says "At the bound". (AC 2) |
| 3 | `Bar.test_after_the_person_sends_the_work_back_each_finding_counts_again` | `tests/test_gate_contract.py` | integration (flow, no agent) | Replaces `test_after_the_person_sends_the_work_back_the_bar_may_send_back_once_more`. K reaches the person at the bound. The person answers `changes`. The next review holds K, so the bar fails and K goes back as "New." (the counts start again). |
| 4 | `Bar.test_answers_off_their_shape_are_no_answer_and_named` | `tests/test_gate_contract.py` | integration (flow, no agent) | The build keeps `answers.json` with `answer: "maybe"`. The next bar sends K back as not answered, and its excerpt names `answers.json of build (attempt 2): answer 1 (…): \`answer\` is one of fixed, stands`. |
| 5 | `Contract.test_each_finding_is_routed_by_its_key` | `tests/test_gate_contract.py` | unit | `lenses.route` with bound 0, 1 and 2 covers each row of the table (answered goes to the person whatever the count; unanswered under the bound goes to the build, new or not answered; at the bound goes to the person; bound 0 gives "new" to the person). `counted` words are checked against counts worked out by hand. |
| 6 | `Contract.test_the_bound_is_the_setting_else_one_per_cause` | `tests/test_gate_contract.py` | unit | `config.Review.returns()` is `len(config.BAR_SENDS_BACK)` with nothing set, 0 when set to 0, and 5 when set to 5. The `settings` read's value in force (`config.IN_FORCE["review.finding_returns"]`) equals it. |
| 7 | `Contract.test_answers_are_read_by_key_and_off_their_shape_named` | `tests/test_gate_contract.py` | unit | `read_answers` on a good file, on a missing `key`, a bad `answer`, an empty `why`, non-JSON and a missing file. |
| 8 | `Contract.test_a_rerun_lens_sees_its_findings_with_keys_and_the_builds_answers` | `tests/test_gate_contract.py` | unit | `_again` in code mode lists each earlier finding with "`<key>`" and "The build: stands, …" or "The build gave no answer to it.", and asks for `again`. In design mode there are no keys and no `again`. |
| 9 | `GateStep.test_a_finding_reported_again_keeps_its_key` | `tests/test_gate_contract.py` | integration (flow, no agent) | Gate 1: the code lens reports FINDING (id X). The bar fails and the build changes code. Gate 2 (incremental, code lens re-runs): the lens reports a reworded finding with `again: X` and another with `again: "nope"`. The report has the reworded one with id X, and the other with its own digest and no `again` field. |
| 10 | `Contract.test_an_answer_off_its_shape_is_named` (extended) | `tests/test_gate_contract.py` | unit | A non-text `again` is named. |
| 11 | `Contract.test_findings_left_open_at_the_bar_lead_the_block` (updated) | `tests/test_gate_contract.py` | unit | `render(..., open_lines=[...])`: the open lines come before "**Lenses:**", and there is no "### At the bar". |
| 12 | `test_finding_returns_is_a_whole_number_of_zero_or_more` | `tests/test_gate_lenses.py` | unit | `config.parse` accepts 0 and 3, and refuses -1, "2" and 1.5 with "review.finding_returns". |
| 13 | review kind sample and `finding_returns` write | `tests/test_settings_kinds.py` | unit | The `review` kind writes `finding_returns = 0` and takes it out with "", and refuses "-1" and "many". |
| 14 | existing `test_confighome` | `tests/test_confighome.py` | unit | The doc's "where each setting lives" row lists the new key. |
| 15 | existing `test_every_face` | `engine/tests/test_every_face.py` | unit (engine) | `settings.toml:review.finding_returns` is read and changed in every face, with no gap file. (AC 4) |
| 16 | `Bar.test_a_finding_first_raised_in_a_later_round_has_its_own_sends` | `tests/test_gate_contract.py` | integration (flow, no agent) | A finding first raised in round 2 and left unanswered goes back as "not answered" in round 3; one first raised in round 3 goes to the build, not the person; in round 4 the person sees each only answered and held, or at its own bound. Replaces `test_a_lens_that_rewords_its_finding_every_round_still_reaches_the_person`. |
| 17 | `Contract.test_a_findings_key_is_what_it_is_about_not_its_words_or_lines` | `tests/test_gate_contract.py` | unit | The same finding reworded, its lines moved and its rule respelled keeps its key; two rules in one file, another lens or another file are other keys; a second of one kind gets its own; `_keyed` takes `again` first, then rule and file, each earlier key once, never another lens's. |
| 18 | `GateStep.test_a_finding_reworded_and_moved_with_no_again_keeps_its_key` | `tests/test_gate_contract.py` | integration (flow, no agent) | Through the real gate: two rules in one file are two keys; a re-run lens reports one reworded, its lines moved, with no `again`, and the report holds it under its earlier key. |
| 19 | `GateStep.test_the_shipped_gate_reads_the_builds_answers_so_nothing_changed_counts_them` | `tests/test_gate_contract.py` | unit | In `shipped_project()`, feature-delivery's and quick-change's gate declare `answers` from the build's `answers.json`, which the build makes, and the build's `after` runs `factory lenses --answers "$FACTORY_OUT"`. |
| 21 | `GateStep.test_a_new_finding_of_a_rule_the_build_answered_on_that_file_goes_to_the_build_not_the_person` | `tests/test_gate_contract.py` | integration (flow, no agent) | Through the real gate and bar: round 1 raises A (rule `correctness`, `code.py`), the build answers it `fixed`; round 2's lens reports a new B with A's rule and file and no `again`. B takes A's key (its count) without `SAME`, and the bar sends it to the build, naming A's answer as not B's; nothing is "Still held". |
| 22 | `Contract.test_an_answer_goes_to_the_person_only_with_the_finding_the_lens_named_again` | `tests/test_gate_contract.py` | unit | `route`: an answered key goes to the person only on a `SAME` finding; the same key matched by rule and file goes to the build (new, or not answered with its count), its line saying "Matched by rule and file …" and the answer named beside it as an earlier finding's. |
| 23 | `Contract.test_a_finding_with_no_rule_is_never_matched_by_its_file_and_a_code_lens_must_name_one` | `tests/test_gate_contract.py` | unit | Two ruleless findings on one file have two keys (their words), never matched by `about`; `answer_problems(..., code=True)` requires `rule`, design mode does not. |
| 24 | `GateStep.test_code_keeps_an_empty_answers_file_when_the_build_kept_none_and_leaves_the_builds_own` | `tests/test_gate_contract.py` | unit | `factory lenses --answers` keeps `{"answers": []}` when there is no file or an empty one, and leaves the build's own as written. The engine scenario `test_a_clean_task_lands_through_the_lane` shows it through the engine: the stand-in build keeps no answers file and the run lands. |
| 25 | `Contract.test_no_finding_held_by_rule_and_file_alone_reaches_the_person_before_the_build_had_it` | `tests/test_gate_contract.py` | unit | `route`: a finding matched by rule and file (`matched`) goes to the build at and past its key's bound, for bounds 1–3; bound 0 still gives it to the person as new; named `again`, the same key at its bound is the person's. A ruleless finding with an answer on its key is that finding: the person's, "Still held after the build answered it (fixed): …", never an earlier finding's. |
| 26 | `GateStep.test_a_new_finding_of_a_key_at_its_bound_goes_to_the_build_never_the_person` | `tests/test_gate_contract.py` | integration (flow, no agent) | The review's round-3 case through the real gate and bar, at the default bound 2: A goes to the build twice (new, then named `again` and not answered), then is fixed and answered; round 3's lens drops A and raises B with A's rule and file and no `again`. B takes A's key without `SAME`, the bar fails listing B as "Matched by rule and file to an earlier finding that went to the build 2 times; …", and the next step is the build, not the person. Fails with the cap in `route` removed. |
| 27 | `GateStep.test_a_build_the_bar_sent_findings_to_that_keeps_no_answers_fails_naming_them` | `tests/test_gate_contract.py` | integration (flow, no agent) | In the `kept-answers` fixture flow: the first build's check keeps `{"answers": []}` (the bar sent nothing); the bar sends K; the next build keeps no `answers.json`, and its check fails naming `` `K` `` with no file written; once the same session writes the answer, the check passes, and the gate ran once. Fails with `keep_answers` writing the empty file unconditionally. |
| 28 | `Gate.test_a_carried_finding_the_build_answered_stands_reaches_the_person_as_still_held` | `tests/test_gate_lenses.py` | unit | A carried lens's finding with key K stands in the report as `SAME`; with the build's `stands` on K, `route` gives it to the person and `routed` says "Still held after the build answered it (stands): …". Fails with `build_report`'s `SAME` on carried findings removed. |
| 29 | `Contract.test_a_finding_named_again_stays_so_when_another_lens_words_it_the_same` | `tests/test_gate_contract.py` | unit | `merged` of a keyless finding of another lens with the same words and the finding named `again` (K, `SAME`), in both orders, is one finding with K and `SAME`. The first order fails with `merged`'s line passing `SAME` removed. |
| 30 | `Bar.test_the_gates_own_finding_the_build_answered_reaches_the_person_as_still_held` | `tests/test_gate_contract.py` | integration (flow, no agent) | A SPECS_CHECK finding (no rule, keyed by its words, rebuilt the same each round) goes to the build, is answered `stands`, and the next bar passes with it "Still held after the build answered it (stands): …", no "earlier finding". Fails with `route` taking ANSWERED only on `SAME`. |
| 31 | `Contract.test_a_count_that_holds_an_earlier_findings_sends_says_so_at_the_bound` and `GateStep.test_a_new_finding_of_a_key_at_its_bound_goes_to_the_build_never_the_person` (round 4) | `tests/test_gate_contract.py` | unit; integration (flow, no agent) | B, matched to A's answered key and sent once, left unanswered and then named `again`, is at the key's bound: its line says the key went to the build 3 times counting the sends of an earlier finding the build answered (that answer beside it), never "never answered". Under the bound, the earlier answer is named as not its own. The flow case fails with the bar not passing `before`. |
| 32 | `Contract.test_a_finding_with_no_rule_that_joins_one_matched_by_rule_and_file_stays_matched` | `tests/test_gate_contract.py` | unit | `merged` of a ruleless finding and one holding key a by rule and file alone, in both orders, keeps the rule, so it stays `matched` and an answer on a sends it to the build. Fails with `merged` not carrying the rule. |
| 20 | planned prompts (extended) | `tests/test_gate_contract.py`, `tests/test_gate_lenses.py` | integration | The planned code lens prompt holds the code shape with `"again"`; a planned design lens prompt holds the design shape, with no `"again"` and no `"rule"`. |

Rows 1 and 2 are the bug's own tests (testing.red-first). Write them first and see them fail on today's bar, which
passes at its second run since the person's answer, before `review_bar` changes.

Fixtures to reuse: `Session`, `make_project` and `start`/`agent` from `tests/test_reentry.py`; `WithFactory`,
`Bar.reviewed`, `Bar.kept`, `FINDING`, `MINOR`, `REPORTED` and `of_head` from `tests/test_gate_contract.py`. To keep
answers, add a `Bar.answered(run_id, files, answers)` helper: begin `build`, write the files and
`outputs.folder(run_id, "build", attempt) / "answers.json"`, then end ok. Reports given to `Bar.reviewed` carry an
explicit `id` on each finding, so a later review can hold the same key.

## Implementation Checklist

1. [x] Add `finding_returns` to `config.Review`, its check in `parse`, `_finding_returns` and its `IN_FORCE` entry in
   `plugins/factory/sfactory/config.py`.
2. [x] Add the constants and the `returns`, `key`, `answered_at`, `read_answers`, `sent_of`, `answers_of`, `Route`,
   `route`, `routed` and `counted` functions to `plugins/factory/sfactory/lenses.py`, and update its imports.
3. [x] Change `ANSWER`, `answer_problems`, `_again`, `merged`, `build_report` and `_rereview`, and add `_keyed`, in
   `plugins/factory/sfactory/lenses.py`.
4. [x] Change `render` to take `open_lines` in `plugins/factory/sfactory/lenses.py`.
5. [x] Replace `review_bar`, and delete `answered_at` and `sent_back`, in `plugins/factory/sfactory/cli.py`.
6. [x] Update the `review` kind's words and the module docstring in `plugins/factory/sfactory/settingskinds.py`.
7. [x] Update `does` in `plugins/factory/sdlc/blocks/review-bar.toml`.
8. [x] Update the answers instruction in `plugins/factory/skills/implement-feature/SKILL.md`.
9. [x] Update the answers instruction in `plugins/factory/skills/quick-change/SKILL.md`.
10. [x] Update the re-review sentence in `plugins/factory/skills/review-code/SKILL.md`.
11. [x] Update the bar paragraph and the flow summary in `docs/factory-sdlc.md`.
12. [x] Add `finding_returns` to the `[review]` block and the "where each setting lives" row in `docs/factory-toml.md`.
13. [x] Add and update the tests in `tests/test_gate_contract.py` (rows 1–11), deleting
    `test_findings_at_the_bar_go_back_to_the_build_once_and_what_the_next_review_holds_goes_to_the_person` and
    `test_after_the_person_sends_the_work_back_the_bar_may_send_back_once_more`.
14. [x] Add the config test to `tests/test_gate_lenses.py`.
15. [x] Add the `finding_returns` cases to `tests/test_settings_kinds.py`.
16. [x] Run the tests named in Testing Approach (`python3 -m unittest tests.test_gate_contract tests.test_gate_lenses
    tests.test_settings_kinds tests.test_confighome`, and `(cd engine && python -m unittest tests.test_every_face)`)
    and fix what they report.
17. [x] Route by each key's own count again (`route`, `routed`, `sent_of` without rounds, `cli.review_bar`), and say so
    in the `returns` docstring, `plugins/factory/sdlc/blocks/review-bar.toml`, `docs/factory-sdlc.md` and
    `docs/factory-toml.md`.
18. [x] Add `rule` to the code-mode answer shape and its check, and key a code review's findings by `about` and
    `fingerprint`, with `_keyed` matching an earlier key by `again`, then by rule and file, in
    `plugins/factory/sfactory/lenses.py`.
19. [x] Declare the build's answers file in the build's `makes` and as the gate's `answers` input in
    `plugins/factory/sdlc/flows/feature-delivery.json` and `plugins/factory/sdlc/flows/quick-change.json`; the build
    skills keep it every round; the engine stand-ins keep it.
20. [x] Add test rows 16–20, and run them with the suites that read the shipped flows.
21. [x] Carry an earlier key's answer only with a finding its lens names `again` or a carried one (`SAME` in
    `_keyed`, `merged`, `build_report`; `route`, `routed`), and keep only the count on a match by rule and file, in
    `plugins/factory/sfactory/lenses.py`.
22. [x] Require `rule` in code mode, ask for it as the one defect, and never match or fingerprint an empty rule by its
    file (`AGAIN`, `answer_problems`, `check_lenses`, `_answered_before`, `fingerprint`, `_keyed`, `_again`).
23. [x] Keep the empty answers file by code: `keep_answers` and `factory lenses --answers`, the after action in
    `plugins/factory/sdlc/blocks/implement-feature.toml`, `plugins/factory/sdlc/blocks/quick-change.toml` and the quick
    flow's build; drop the constant-file duty from both build skills and the engine stand-in.
24. [x] Add test rows 21–24, update the docs (`docs/factory-sdlc.md`, `plugins/factory/sdlc/blocks/review-bar.toml`), and run the suites that read
    the shipped flows and blocks.
25. [x] Hold "no finding reaches the person before the build had it" in `route`, whatever the identity: a finding
    held by rule and file alone (`matched`) counts its key's sends up to `bound` - 1 (`plugins/factory/sfactory/lenses.py`).
26. [x] Say it in `routed`: "Matched by rule and file … goes to the build before it can reach the person", and at the
    bound with an answer on its key, that the answer was to an earlier finding, never "was never answered".
27. [x] Decide the empty answers file from the run's record (`owed_answers`, `keep_answers`, `factory lenses
    --answers`): empty only when the bar sent the build nothing since its last send, else fail naming the keys; the
    docstrings, the build blocks' comments, `plugins/factory/sdlc/blocks/review-bar.toml` and `docs/factory-sdlc.md` say so; the engine stand-in
    build answers the keys the bar sent it.
28. [x] Add test rows 25–29 (and the `kept-answers` fixture flow in `tests/test_reentry.py`), each seen to fail with
    its line removed.
29. [x] Carry the answer to the person whenever the finding is the one answered (`route`: ANSWERED on `not matched`,
    so a finding with no rule, keyed by its own words, is its own), keep a key held by rule and file `matched` when a
    ruleless finding joins it (`merged`), and say at the bound when the key's count holds an earlier finding's sends
    (`route`'s `before`, from `cli.review_bar`; `routed`) (`plugins/factory/sfactory/lenses.py`,
    `plugins/factory/sfactory/cli.py`); `docs/factory-sdlc.md`, `plugins/factory/sdlc/blocks/review-bar.toml` and the
    engine stand-in's comments say so.
30. [x] Add test rows 30–32 and change row 25's ruleless case, each seen to fail with its line removed.

## Acceptance Criteria

- [x] A review that raises a new finding after the build's round sends it to the build, not to the person:
      `cli.review_bar` fails listing it as "New.", proven by `Bar.test_a_new_finding_after_the_builds_round_goes_to_the_build_not_the_person` (an engine flow test, no agent).
- [x] A finding the build did not answer by key goes back as "not answered" until that finding went back `config.Review.returns()` times,
      whatever round it was first raised in, and the person never sees it before then:
      `Bar.test_a_finding_the_build_did_not_answer_goes_back_as_not_answered`, `Bar.test_a_finding_first_raised_in_a_later_round_has_its_own_sends`.
- [x] A finding answered and still held reaches the person with the build's reason beside it: its line in
      `review-gate.md` reads "Still held after the build answered it (<answer>): <why>." (test row 1).
- [x] The bound is the declared setting `[review] finding_returns` (`config.Review`), defaulting to
      `len(config.BAR_SENDS_BACK)`, shown in force by the `settings` read and held by `engine/tests/test_every_face.py`.
- [x] `review-gate.md` says, for each open finding, which of the three it is: answered and still held, at the bound,
      or new (`lenses.routed`; test rows 1, 2 and 5).
- [x] A finding a lens reports `again` keeps its earlier key in `review.json`; an `again` that is not the lens's own
      earlier key is dropped (test row 9). A finding reworded, its lines moved, with no `again`, keeps its key by its
      rule and file; two rules in one file are two keys (test rows 17, 18). Such a match carries the key's count, never
      its answer: a new finding of a rule the build answered on that file goes to the build, not the person (rows 21,
      22), even at the key's bound (rows 25, 26).
- [x] `cli.sent_back` and `cli.answered_at` no longer exist; `lenses.render` has no `open_at_bar` parameter.

## Open Questions

- [x] Does a person's answer (`changes`, `revise`) start each finding's count again? Decided: yes. Counts and answers
      are read since `lenses.answered_at(run)`, as the round is today. The person saw the findings and their words go
      to the build, and test row 3 holds it.
- [x] Does a finding answered "fixed" that the review still holds go back to the build once more, or to the person?
      Decided: to the person, as the ask says. The build answered it, so the person judges the answer, which is shown
      beside it.
- [x] What is the bound's default? Decided: derived, `len(SENDS_BACK)` = 2. Each cause the bar sends a finding back
      for (new, not answered) runs once, as the engine's rule runs each distinct cause of a failure once
      (`flow._failed_again`).
- [ ] Should a check after the build refuse an `answers.json` off its shape, so the same session fixes it?
      Recommended: no. The bar already sends such a finding back as not answered and names the problem, and a check
      would be a second path to the same outcome. Add one only if runs show builds that keep writing a broken file.
- [x] A reviewer that raises a fresh finding on every round, or rewords an old one without `again`. Decided by the
      person at the merge question (build 6), replacing build 3's round cap, which handed the person a finding first
      raised in round 3 unseen by the build: the bound is per finding (`n < bound` for each key) in any round.
      Rewording is stopped by identity: a code review's key is made by code from the finding's lens, rule and file
      (`fingerprint`), and a re-run lens's finding that matches an earlier one by rule and file is that key, with its
      count. Honest new findings have no cap: the engine's "nothing changed" rule, which now sees the build's answers
      (the gate's `answers` input), and the run's budget end that loop. Held by test rows 16–19.
- [x] Where the bound's default lives. Decided at the bar (build 3): `config` owns it. `config.BAR_SENDS_BACK` holds
      the causes, and `config.Review.returns()` gives the bound in force. `IN_FORCE` calls it, and `lenses` takes its
      `NEW`, `UNANSWERED` from that tuple. `lenses.returns`, `lenses.SENDS_BACK` and `config._finding_returns` are gone,
      so config no longer imports lenses.
- [x] Only code mode asks a lens for `again`. Decided at the bar (build 3): `lenses.answer_shape(mode)` adds the field
      in code mode only. In code mode the re-review prompt puts the build's answers beside each finding and names
      `build.md` only as the build's report of its round. Design mode still says "The author answered them in …".
- [x] How `merged` treats keys. Decided at the bar (build 3): it groups by place and words as before, and a key only
      joins findings. A finding without a key that matches one with a key takes that key. Two different keys stay
      apart. In one answer, only the first finding that names an earlier key (`again`) takes it. A second one keeps
      its own digest and words (`_keyed` now takes the lens's whole list of findings), so nothing is dropped.
- [x] The gate's prompt holds the build's answers, read from the run's record, but `flow._reads` (the no-progress
      rule) sees only declared inputs. Decided by the person (build 6): declare `answers.json` as the gate's `answers`
      input, and the build `makes` it (code keeps `{"answers": []}` when nothing came back), so "nothing changed" is
      true only when the answers did not change either. No engine code changes: the flows' JSON declares it.
- [x] Is `rule` required? Decided at the bar (build 7), replacing build 6's "optional": yes, in code mode, as the one
      defect (a practice's rule id, else a short name no other finding of that lens on that file has). An empty rule
      left only the file as identity, so two problems on one file shared a key. A finding with no rule (SPECS_CHECK, an
      older report's) is keyed by its words and never matched by file.
- [x] What a match by rule and file carries. Decided at the bar (build 7): the count, not the answer. Only a finding the
      lens names `again`, or a carried one, goes to the person as answered. A new finding that takes an answered key
      goes to the build as "not answered" (its count) with the earlier answer named as not its own, rather than as
      "New." with a fresh key: a fresh key would let a lens that rewords an answered finding without `again` restart
      its count every round.
- [x] Who writes `{"answers": []}` when the bar sent nothing. Decided at the bar (build 7): code, the build block's
      after action (`factory lenses --answers`), not the agent; the skills no longer ask for it.
- [x] Can a finding matched by rule and file reach the person before the build had it? Decided by the person at the
      merge question (build 8): no, whatever the identity. `route` caps a `matched` finding's count at `bound` - 1, so
      it goes to the build until its lens names it `again`; a lens that never does is ended by the engine's "nothing
      changed" rule and the run's budget, no new guard. The closed rule list is not built.
- [x] When does code keep the empty answers file? Decided by the person at the merge question (build 8): only when the
      bar sent this build nothing since its last send, from the run's record (`owed_answers`); with keys sent and no
      file, the build's check fails naming them, so the same session answers them and no review round or count is
      spent. The engine stand-in build now answers the keys the bar sent it (`fixed`; `same` keeps the empty list it
      had, so nothing it reads changes).
- [ ] Should the build's check also fail an `answers.json` that answers none of the keys the bar sent it (the
      review, build 9)? Recommended: no. Today the check fails only a build that kept no file (`keep_answers`); a file
      that leaves keys out sends them back as "not answered" with the bar's next round, the path the ask names, and a
      partial file may be honest (the build answered what it could). Failing it too would be a second path to the same
      outcome, as the question above on a file off its shape says. Add it if runs show builds writing empty files.
- [ ] Split? Recommended: no. The task is one capability over the files in the table, and its parts (key, answers,
      routing, setting) do not work apart.
- [ ] The engine scenario `test_a_build_that_answers_a_finding_in_its_build_md_has_the_review_judge_the_answer`
      (`engine/tests/test_scenarios.py`, not in the Files table) had its stand-in build answer in `build.md` prose
      only, the contract this design retires, so its bar now sent the finding back as not answered and the run never
      reached the merge question. Recommended, and done in the build: the stand-in also answers each finding by the
      key the bar lists, in `answers.json` (`stands`), as the updated build skills say. Nothing else in the scenario
      changed, and it passes.
