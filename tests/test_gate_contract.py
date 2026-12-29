"""The review gate only reports, and its report is data built by code: `review.json` (sfactory/lenses.py `REPORT`) is
written by `factory lenses --report` from each planned lens's answer file, after the step's check (`factory lenses
--check-lens`, the block's default) held every lens the plan runs to an answer, so a gate that falls short goes back to
its own session as any failing check does, by any executor. The bar step after it (`factory step bar`) holds the report
to the bar: each finding at it is routed by its key, back to the build through its `on_fail` until the build answered
it by that key (answers.json) or it reached `[review] finding_returns`, and only then to the person at the merge
question. The factory renders the PR's block; no markdown an agent wrote is
parsed. And the principle the order keeps: every head the merge question is asked about passed review and CI as it is.
Seen live (24 Dec): the gate said done 146 s in, "before any lens reported"; the same day a blocking fix the gate made
went to main unread.
Run: python3 -m unittest discover -s tests -p 'test_gate_contract.py'"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins" / "factory"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sfactory import brief, config, flow, lenses, outputs, runlog  # noqa: E402
from shipped import shipped_project  # noqa: E402
from test_reentry import Session  # noqa: E402

FINDING = {"lenses": ["code"], "severity": "major", "place": "engine/flows.py", "finding": "a hang could end interrupted",
           "fix": "count only a sleep after the last beat", "rule": "hang-ends-interrupted"}
MINOR = {**FINDING, "lenses": ["testing"], "severity": "minor", "place": "tests/x.py", "finding": "a nit", "fix": ""}
REPORTED = {
    "head": "abc1234", "base": "def5678", "review": "full", "why": "this is the first review",
    "lenses": [{"name": "code", "reported": True, "attempt": 1}, {"name": "architect", "reported": True, "carried": True,
                                                                  "attempt": 1},
               {"name": "designer", "reported": True}, {"name": "testing", "reported": True}],
    "findings": [FINDING, MINOR],
}
CLEAN = {**REPORTED, "findings": [MINOR]}
KEPT = {**FINDING, "id": "K", lenses.SAME: True}  # a finding at the bar with its key, held from one review to the next
# (SAME: the lens names it `again`, so the build's answer to K is this finding's)
NEW = {**FINDING, "id": "N", "place": "engine/other.py", "finding": "new"}  # one a later review raises first


def of_head(repo: Path, report: dict) -> dict:
    """The report as the gate writes it: of the head it read (its check holds the work to it)."""
    return {**report, "head": outputs.head(repo)[:7]}


EARLY = {"lenses": [{"name": "code", "reported": False, "why": "launched, no answer yet"},
                    {"name": "architect", "reported": False}], "findings": []}


class Contract(unittest.TestCase):
    def test_an_answer_off_its_shape_is_named(self):
        said = lenses.answer_problems({"findings": [{"severity": "high", "place": ""}]})
        for part in ("`severity` is one of", "`place` says it", "`finding` says it", "`looked_at` says"):
            self.assertTrue(any(part in line for line in said), (part, said))
        self.assertEqual(lenses.answer_problems({"findings": [], "looked_at": "the diff"}), [])
        self.assertIn("`findings` is a list", lenses.answer_problems({"findings": "none"})[0])
        again = lenses.answer_problems({"findings": [{**FINDING, "again": 3}], "looked_at": "the diff"})
        self.assertEqual(again, ["finding 1: `again` is text"])

    def test_the_bar_splits_the_findings_and_always_holds_blocking(self):
        self.assertEqual(lenses.bar_of("major"), ("blocking", "major"))
        self.assertEqual(lenses.bar_of(""), ("blocking",))
        self.assertEqual(lenses.at_bar(REPORTED, ("blocking", "major")), [FINDING])
        self.assertEqual(lenses.below_bar(REPORTED, ("blocking", "major")), [MINOR])
        self.assertEqual(lenses.lines([FINDING, MINOR]), [
            "- [code, major] `engine/flows.py`: a hang could end interrupted. Fix: count only a sleep after the last beat.",
            "- [testing, minor] `tests/x.py`: a nit."])

    def test_the_block_is_rendered_from_the_report_alone(self):
        block = lenses.render(REPORTED, ("blocking", "major"), ran_at={"code": 1, "architect": 1})
        self.assertTrue(block.startswith("## Review gate\n\nReviewed `abc1234` against `def5678`. Full, because this is "
                                         "the first review. The bar: every finding in the change, and blocking, "
                                         "major anywhere."), block)
        for line in ("- code: ran at attempt 1: 1 finding (0 blocking, 1 major, 0 minor)",
                     "- architect: carried forward from attempt 1: no findings",
                     "Request changes: findings at the bar remain.", "### At the bar", "### Left, filed",
                     "- [testing, minor] `tests/x.py`: a nit."):
            self.assertIn(line, block)
        self.assertIn("Approve: no finding at the bar.", lenses.render(CLEAN, ("blocking", "major")))

    def test_which_attempt_each_lens_ran_at_comes_from_the_run_not_the_report(self):
        # the report says what each lens found; when it ran is the run's record: an agent's `attempt` is not read
        block = lenses.render(REPORTED, ("blocking", "major"), ran_at={"code": 2, "architect": 1})
        self.assertIn("- code: ran at attempt 2: 1 finding", block)
        self.assertIn("- architect: carried forward from attempt 1: no findings", block)
        bare = lenses.render(REPORTED, ("blocking", "major"))  # outside a run: no attempts to name
        self.assertIn("- code: ran: 1 finding", bare)
        self.assertIn("- architect: carried forward: no findings", bare)
        self.assertEqual(lenses.ran_at([(1, REPORTED), (2, {**REPORTED, "lenses": [
            {"name": "code", "reported": True}, {"name": "architect", "reported": True, "carried": True}]})]),
            {"code": 2, "designer": 1, "testing": 1})  # architect never ran in these: it carries no attempt

    def test_a_reason_that_ends_its_sentence_is_not_given_a_second_period(self):
        block = lenses.render({**REPORTED, "review": "incremental", "why": "the build moved forward."}, ("blocking",))
        self.assertIn("Incremental, because the build moved forward. The bar", block)

    def test_a_finding_in_the_change_is_at_the_bar_whatever_its_severity(self):
        # the files the change touched are fixed in the change; outside them, the bar's severities still go back
        ours = {**MINOR, "scope": lenses.CHANGE}
        theirs = {**MINOR, "place": "tests/y.py", "scope": lenses.OUTSIDE}
        broken = {**FINDING, "scope": lenses.OUTSIDE}
        report = {**REPORTED, "findings": [ours, theirs, broken]}
        self.assertEqual(lenses.at_bar(report, ("blocking", "major")), [ours, broken])
        self.assertEqual(lenses.below_bar(report, ("blocking", "major")), [theirs])

    def test_a_place_is_read_as_paths_whatever_the_reviewer_wrote_around_them(self):
        self.assertEqual(lenses.places("engine/a.py:512 versus engine/b.py:283-290"), ["engine/a.py", "engine/b.py"])
        self.assertEqual(lenses.places("`engine/a.py` sweep (may_begin)"), ["engine/a.py"])
        self.assertEqual(lenses.places("./tests/t.py:~401"), ["tests/t.py"])
        self.assertEqual(lenses.places("the whole design"), [])

    def test_the_files_a_finding_names_decide_its_scope_from_the_diff(self):
        changed = {"a.py", "new.py", "gone.py"}
        known = {"a.py", "new.py", "old.py"}

        def scope(place: str) -> str:
            return lenses.scope_of({"place": place}, changed, known)
        self.assertEqual(scope("a.py:11"), lenses.CHANGE)  # a file the change touched
        self.assertEqual(scope("a.py"), lenses.CHANGE)  # with no line
        # a line decides nothing: reviewers count lines in the diff's own text as often as in the file (seen live, 27
        # Dec: `evalselect.py:604-613` for a new file of 86 lines, sent outside the change that wrote it)
        self.assertEqual(scope("new.py:604-613"), lenses.CHANGE)
        self.assertEqual(scope("a.py:40"), lenses.CHANGE)
        self.assertEqual(scope("gone.py:3"), lenses.CHANGE)  # a deleted file is the change's
        self.assertEqual(scope("old.py:3"), lenses.OUTSIDE)  # a file the change did not touch
        self.assertEqual(scope("old.py:3; a.py:12"), lenses.CHANGE)  # any file of the change is enough
        self.assertEqual(scope("the error handling"), lenses.CHANGE)  # no path code can read: never left unread
        self.assertEqual(scope("nothere.py:3"), lenses.CHANGE)  # a path the repo does not hold: no reading

    def test_the_change_is_read_from_git_as_the_paths_it_touched(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def git(*args: str) -> str:
                return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=root,
                                      check=True, capture_output=True, text=True).stdout.strip()
            git("init", "-q", "-b", "main")
            for name in ("kept.py", "edited.py", "gone.py"):
                (root / name).write_text("one\n")
            git("add", "."), git("commit", "-qm", "base")
            base = git("rev-parse", "HEAD")
            (root / "edited.py").write_text("two\n"), (root / "new.py").write_text("x\n"), (root / "gone.py").unlink()
            git("add", "-A"), git("commit", "-qm", "change")
            head = git("rev-parse", "HEAD")
            self.assertEqual(lenses.touched(root, base, head), {"edited.py", "new.py", "gone.py"})
            self.assertIsNone(lenses.touched(root, "no-such-commit", head))
            report = {"base": base, "head": head, "findings": [{"place": "new.py:900"}, {"place": "kept.py:1"}]}
            self.assertEqual([f["scope"] for f in lenses.scoped(report, root)["findings"]], [lenses.CHANGE, lenses.OUTSIDE])

    def test_findings_left_open_at_the_bar_lead_the_block(self):
        open_lines = lenses.routed(lenses.route([FINDING], {}, {}, 0), 0)
        block = lenses.render(REPORTED, ("blocking", "major"), open_lines=open_lines)
        self.assertLess(block.index("**Open at the bar:**"), block.index("**Lenses:**"))
        self.assertLess(block.index(open_lines[0]), block.index("**Lenses:**"))
        self.assertNotIn("### At the bar", block)

    def test_each_finding_is_routed_by_its_key(self):
        a, b, c = ({**FINDING, "id": k, lenses.SAME: True} for k in ("a", "b", "c"))
        stands = {"answer": "stands", "why": "the hang is bounded by the beat."}

        def table(bound: int, sent: dict) -> list[tuple[str, str, str, int]]:
            return [(r.key, r.to, r.why, r.sent) for r in lenses.route([a, b, c], sent, {"a": stands}, bound)]
        # answered: the person's, whatever its count; unanswered: the build's while its own sends are under the bound,
        # whatever round it was first raised in, the person's at it
        self.assertEqual(table(2, {}), [("a", lenses.PERSON, lenses.ANSWERED, 0), ("b", lenses.BUILD, lenses.NEW, 0),
                                        ("c", lenses.BUILD, lenses.NEW, 0)])
        self.assertEqual(table(2, {"a": 1, "b": 1}), [
            ("a", lenses.PERSON, lenses.ANSWERED, 1), ("b", lenses.BUILD, lenses.UNANSWERED, 1),
            ("c", lenses.BUILD, lenses.NEW, 0)])
        self.assertEqual(table(2, {"a": 1, "b": 2, "c": 1}), [  # c first raised a round after b: it has its own sends
            ("a", lenses.PERSON, lenses.ANSWERED, 1), ("b", lenses.PERSON, lenses.BOUND, 2),
            ("c", lenses.BUILD, lenses.UNANSWERED, 1)])
        self.assertEqual(table(2, {"b": 2, "c": 2}), [("a", lenses.PERSON, lenses.ANSWERED, 0),
                                                      ("b", lenses.PERSON, lenses.BOUND, 2),
                                                      ("c", lenses.PERSON, lenses.BOUND, 2)])
        self.assertEqual(table(1, {"b": 1}), [("a", lenses.PERSON, lenses.ANSWERED, 0),
                                              ("b", lenses.PERSON, lenses.BOUND, 1), ("c", lenses.BUILD, lenses.NEW, 0)])
        self.assertEqual(table(0, {}), [("a", lenses.PERSON, lenses.ANSWERED, 0), ("b", lenses.PERSON, lenses.NEW, 0),
                                        ("c", lenses.PERSON, lenses.NEW, 0)])
        head = "[code, major] `engine/flows.py`: a hang could end interrupted. Fix: count only a sleep after the last beat."
        said = lenses.routed(lenses.route([a, b, c], {"b": 1, "c": 2}, {"a": stands}, 3), 3)
        self.assertEqual(said, [
            f"- `a` {head} Still held after the build answered it (stands): the hang is bounded by the beat.",
            f"- `b` {head} Not answered: it went to the build 1 time before.",
            f"- `c` {head} Not answered: it went to the build 2 times before."])
        self.assertEqual(lenses.routed(lenses.route([b], {"b": 2}, {}, 2), 2), [
            f"- `b` {head} At the bound: it went to the build 2 times and was never answered "
            "(`[review] finding_returns` = 2)."])
        # two answered, one at the bound: worked out by hand from the table above
        self.assertEqual(lenses.counted(lenses.route([a, b, c], {"b": 2, "c": 2}, {"a": stands, "b": stands}, 2)),
                         "2 answered and still held, 1 at the bound")
        self.assertEqual(lenses.counted(lenses.route([b, c], {"b": 1}, {}, 2)), "1 new, 1 not answered")
        self.assertIn("New: the bound (`[review] finding_returns` = 0) sends nothing to the build.",
                      lenses.routed(lenses.route([b], {}, {}, 0), 0)[0])
        self.assertTrue(lenses.routed(lenses.route([b], {}, {}, 2), 2)[0].endswith(" New."))
        self.assertEqual(lenses.key(FINDING), lenses.finding_id(FINDING))  # no id: its digest
        self.assertEqual(lenses.key(a), "a")

    def test_an_answer_goes_to_the_person_only_with_the_finding_the_lens_named_again(self):
        # a finding keyed by what it is about, with no `again`, keeps the key's count but not its answer: the build
        # answered another finding, so this one goes to the build while under the bound, the answer named beside it
        fixed = {"answer": "fixed", "why": "guarded in a.py:3."}
        named, about = {**FINDING, "id": "a", lenses.SAME: True}, {**FINDING, "id": "a"}
        self.assertEqual([(r.to, r.why) for r in lenses.route([named], {"a": 1}, {"a": fixed}, 2)],
                         [(lenses.PERSON, lenses.ANSWERED)])
        routes = lenses.route([about], {"a": 1}, {"a": fixed}, 2)
        self.assertEqual([(r.to, r.why, r.sent, r.answer) for r in routes], [(lenses.BUILD, lenses.UNANSWERED, 1, fixed)])
        self.assertTrue(lenses.routed(routes, 2)[0].endswith(
            "Matched by rule and file to an earlier finding that went to the build 1 time; the review did not name it "
            "again, so it goes to the build before it can reach the person. The build's answer on its key (fixed: "
            "guarded in a.py:3) was to an earlier finding the review did not name again, so it is not this finding's."))
        self.assertEqual([(r.to, r.why) for r in lenses.route([about], {}, {"a": fixed}, 2)],
                         [(lenses.BUILD, lenses.NEW)])

    def test_no_finding_held_by_rule_and_file_alone_reaches_the_person_before_the_build_had_it(self):
        # the key's count is inherited up to bound - 1: at the key's bound, it goes to the build once more, and it
        # reaches the person only once its lens names it `again` (the build has had it then)
        fixed = {"answer": "fixed", "why": "guarded in a.py:3."}
        about = {**FINDING, "id": "a"}
        self.assertTrue(lenses.matched(about))
        for bound in (1, 2, 3):
            for n in (bound, bound + 1):
                with self.subTest(bound=bound, sent=n):
                    self.assertEqual([(r.to, r.why, r.sent) for r in lenses.route([about], {"a": n}, {"a": fixed}, bound)],
                                     [(lenses.BUILD, lenses.UNANSWERED, n)])
        self.assertEqual([(r.to, r.why) for r in lenses.route([about], {}, {}, 0)], [(lenses.PERSON, lenses.NEW)])
        named = {**about, lenses.SAME: True}
        self.assertFalse(lenses.matched(named))
        self.assertEqual([(r.to, r.why) for r in lenses.route([named], {"a": 2}, {}, 2)], [(lenses.PERSON, lenses.BOUND)])
        said = lenses.routed(lenses.route([about], {"a": 2}, {"a": fixed}, 2), 2)[0]
        self.assertIn("Matched by rule and file to an earlier finding that went to the build 2 times; the review did not "
                      "name it again, so it goes to the build before it can reach the person.", said)
        self.assertNotIn("never answered", said)
        # one with no rule is keyed by its words, so it is that finding: the answer on its key is its own, and it
        # reaches the person as answered and still held, under the bound or at it, never as an earlier finding's
        bare = {**FINDING, "rule": "", "id": "w"}
        self.assertFalse(lenses.matched(bare))
        for n in (1, 2):
            with self.subTest(sent=n):
                routes = lenses.route([bare], {"w": n}, {"w": fixed}, 2)
                self.assertEqual([(r.to, r.why, r.answer) for r in routes], [(lenses.PERSON, lenses.ANSWERED, fixed)])
                said = lenses.routed(routes, 2)[0]
                self.assertTrue(said.endswith("Still held after the build answered it (fixed): guarded in a.py:3."), said)
                self.assertNotIn("earlier finding", said)

    def test_a_count_that_holds_an_earlier_findings_sends_says_so_at_the_bound(self):
        # A went to the build twice and was answered fixed; B took A's key by rule and file, went once, and was left
        # unanswered; named `again` now, B is at the key's bound: the line says the count holds A's sends and A's
        # answer, never "never answered" (the key was answered, for A)
        fixed = {"answer": "fixed", "why": "guarded in a.py:3."}
        b = {**FINDING, "id": "a", lenses.SAME: True}
        routes = lenses.route([b], {"a": 3}, {}, 2, {"a": fixed})
        self.assertEqual([(r.to, r.why, r.sent, r.answer) for r in routes], [(lenses.PERSON, lenses.BOUND, 3, fixed)])
        said = lenses.routed(routes, 2)[0]
        self.assertTrue(said.endswith(
            "At the bound: its key went to the build 3 times, counting the sends of an earlier finding on it that the "
            "build answered (fixed: guarded in a.py:3) and the review did not name again; this finding has no answer of "
            "its own (`[review] finding_returns` = 2)."), said)
        self.assertNotIn("never answered", said)
        # under the bound, the answer given before the last send is named as the earlier finding's, and routes nothing
        routes = lenses.route([b], {"a": 3}, {}, 4, {"a": fixed})
        self.assertEqual([(r.to, r.why) for r in routes], [(lenses.BUILD, lenses.UNANSWERED)])
        self.assertTrue(lenses.routed(routes, 4)[0].endswith(
            "Not answered: it went to the build 3 times before. The build's answer on its key (fixed: guarded in a.py:3) "
            "was to an earlier finding the review did not name again, so it is not this finding's."))

    def test_a_finding_with_no_rule_that_joins_one_matched_by_rule_and_file_stays_matched(self):
        # a ruleless finding of one lens with the same words as another lens's finding that holds key a by rule and
        # file alone: merged, it keeps that rule, so the answer on a (another finding's) never reaches the person
        fixed = {"answer": "fixed", "why": "guarded in a.py:3."}
        ruleless = {**FINDING, "lenses": ["architect"], "rule": ""}
        about = {**FINDING, "id": "a"}
        for order in ([ruleless, about], [about, ruleless]):
            with self.subTest(first=order[0]["lenses"]):
                [one] = lenses.merged(order, ["code", "architect"])
                self.assertEqual((one["id"], one["rule"]), ("a", FINDING["rule"]))
                self.assertTrue(lenses.matched(one))
                self.assertEqual([(r.to, r.why) for r in lenses.route([one], {"a": 1}, {"a": fixed}, 2)],
                                 [(lenses.BUILD, lenses.UNANSWERED)])

    def test_a_findings_key_is_what_it_is_about_not_its_words_or_lines(self):
        first = {**FINDING, "place": "engine/flows.py:40-42", "rule": "Correctness"}
        key = lenses.fingerprint(first, set())
        moved = {**first, "place": "`engine/flows.py:88` (beat)", "finding": "an interrupted end can follow a hang",
                 "rule": " correctness "}
        self.assertEqual(lenses.about(moved), lenses.about(first))  # reworded, its lines moved, its rule respelled
        self.assertEqual(lenses.fingerprint(moved, set()), key)
        other_rule = {**first, "rule": "tests"}
        self.assertNotEqual(lenses.fingerprint(other_rule, set()), key)  # two rules in one file: two keys
        self.assertNotEqual(lenses.fingerprint({**first, "lenses": ["architect"]}, set()), key)  # another lens's
        self.assertNotEqual(lenses.fingerprint({**first, "place": "engine/other.py:40"}, set()), key)  # another file
        second = lenses.fingerprint(moved, {key})  # a second of one kind in one report: its own key
        self.assertNotIn(second, (key, lenses.fingerprint(moved, {key, second})))
        self.assertEqual(lenses.about({**FINDING, "place": "the whole change"}),
                         ("hang-ends-interrupted", "the whole change"))
        # a re-run lens: `again` first (a hint), then what it calls new is an earlier finding about the same rule and
        # file; each earlier key once, another lens's never, and a made-up `again` is dropped
        earlier = [{**first, "id": "K"}, {**other_rule, "id": "T"}, {**first, "lenses": ["architect"], "id": "A"}]
        mine = [f for f in earlier if "code" in f["lenses"]]
        said = [{**moved, "lenses": None, "finding": "said new, same rule and file"},
                {**other_rule, "finding": "the test, reworded", "again": "T"},
                {**first, "finding": "a second of its kind", "again": "nope"},
                {**first, "place": "engine/flows.py:1", "rule": "security", "again": "A"}]
        got = lenses._keyed(said, "code", mine)
        self.assertEqual([f.get("id") for f in got], ["K", "T", None, None])
        self.assertEqual([f.get(lenses.SAME) for f in got], [None, True, None, None])  # only `again` makes it SAME
        self.assertTrue(all(f["lenses"] == ["code"] for f in got))

    def test_a_finding_with_no_rule_is_never_matched_by_its_file_and_a_code_lens_must_name_one(self):
        # two problems on one file with no rule: neither is the other, in one report or across rounds
        bare = {**FINDING, "rule": "", "place": "engine/flows.py:3"}
        other = {**bare, "place": "engine/flows.py:9", "finding": "another problem"}
        self.assertNotEqual(lenses.fingerprint(bare, set()), lenses.fingerprint(other, set()))  # its words, not its file
        self.assertEqual(lenses.fingerprint(bare, set()), lenses.fingerprint(dict(bare), set()))  # the same each time
        self.assertEqual([f.get("id") for f in lenses._keyed([other], "code", [{**bare, "id": "B"}])], [None])
        # a code lens's finding names its defect; a design lens's has none to name
        said = {"findings": [{k: v for k, v in FINDING.items() if k not in ("rule", "lenses")}], "looked_at": "the diff"}
        self.assertEqual(lenses.answer_problems(said, code=True), ["finding 1: `rule` says it"])
        self.assertEqual(lenses.answer_problems(said), [])
        self.assertEqual(lenses.answer_problems({**said, "findings": [{**said["findings"][0], "rule": " "}]}, code=True),
                         ["finding 1: `rule` says it"])

    def test_the_bound_is_the_setting_else_one_per_cause(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def bound(text: str) -> config.Config:
                return config.parse(root, text, root / ".factory.toml")
            for text, want in (("", len(config.BAR_SENDS_BACK)), ("[review]\nfinding_returns = 0\n", 0),
                               ("[review]\nfinding_returns = 5\n", 5)):
                with self.subTest(text=text):
                    cfg = bound(text)
                    self.assertEqual(cfg.review.returns(), want)
                    self.assertEqual(config.in_force(cfg, "review.finding_returns"), want)  # the settings read's value
        self.assertEqual((lenses.NEW, lenses.UNANSWERED), config.BAR_SENDS_BACK)  # the causes route sends back for
        self.assertIn("review.finding_returns", config.declared())

    def test_findings_merge_by_place_and_words_and_a_key_only_joins_them(self):
        carried = {**FINDING, "id": "K"}  # a carried lens's finding, with its key
        same = {**FINDING, "lenses": ["architect"], "finding": "A hang could end  interrupted."}  # the same, no key
        one = lenses.merged([carried, same], ["code", "architect"])
        self.assertEqual([(f["id"], f["lenses"]) for f in one], [("K", ["code", "architect"])])
        self.assertEqual([(f.get("id"), f["lenses"]) for f in lenses.merged([same, carried], ["code", "architect"])],
                         [("K", ["code", "architect"])])  # whichever comes first
        again = {**FINDING, "lenses": ["architect"], "place": "engine/flows.py:9", "finding": "reworded", "id": "K"}
        self.assertEqual([f["lenses"] for f in lenses.merged([carried, again], ["code", "architect"])],
                         [["code", "architect"]])  # one key: one finding, though worded apart
        other = {**same, "id": "J"}
        self.assertEqual(sorted(f["id"] for f in lenses.merged([carried, other], ["code", "architect"])), ["J", "K"])

    def test_a_finding_named_again_stays_so_when_another_lens_words_it_the_same(self):
        # a lens earlier in the plan's order reports the same words with no key: the one finding they make is the one
        # the lens named `again`, in either order, so the build's answer to K goes to the person, not back to the build
        same = {**FINDING, "lenses": ["architect"], "finding": "A hang could end  interrupted."}
        named = {**FINDING, "id": "K", lenses.SAME: True}
        for findings in ([same, named], [named, same]):
            with self.subTest(first=findings[0]["lenses"]):
                [one] = lenses.merged(findings, ["architect", "code"])
                self.assertEqual((one["id"], one.get(lenses.SAME), one["lenses"]), ("K", True, ["architect", "code"]))

    def test_only_a_code_review_asks_a_lens_for_again(self):
        self.assertIn('"again"', lenses.answer_shape("code"))
        self.assertIn('"rule"', lenses.answer_shape("code"))
        self.assertNotIn("again", lenses.answer_shape("design"))
        self.assertNotIn('"rule"', lenses.answer_shape("design"))
        for mode in ("code", "design"):
            self.assertTrue(json.loads(lenses.answer_shape(mode)))  # one JSON object either way

    def test_answers_are_read_by_key_and_off_their_shape_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / lenses.ANSWERS

            def read(answers: object) -> tuple[dict, list[str]]:
                path.write_text(json.dumps({"answers": answers}))
                return lenses.read_answers(path)
            good = {"key": "k1", "answer": "fixed", "why": "guarded in a.py:3. "}
            self.assertEqual(read([good]), ({"k1": {"answer": "fixed", "why": "guarded in a.py:3."}}, []))
            for bad, said in (({"answer": "fixed", "why": "x"}, "answer 1: `key` names the finding"),
                              ({"key": "k2", "answer": "maybe", "why": "x"}, "answer 1 (k2): `answer` is one of fixed, stands"),
                              ({"key": "k3", "answer": "stands", "why": " "}, "answer 1 (k3): `why` says it")):
                with self.subTest(bad=bad):
                    self.assertEqual(read([bad]), ({}, [said]))
            self.assertEqual(read([good, {"key": "k2"}])[0], {"k1": {"answer": "fixed", "why": "guarded in a.py:3."}})
            self.assertEqual(read("all fixed"), ({}, ["`answers` is a list of objects"]))
            path.write_text("all fixed")
            self.assertIn("is not JSON", lenses.read_answers(path)[1][0])
            path.unlink()
            self.assertEqual(lenses.read_answers(path), ({}, [f"there is no {lenses.ANSWERS} in {tmp}"]))

    def test_a_rerun_lens_sees_its_findings_with_keys_and_the_builds_answers(self):
        answered, silent = {**FINDING, "id": "k1"}, {**FINDING, "id": "k2", "finding": "another", "rule": "tests"}
        earlier = {"lenses": [{"name": "code", "reported": True}], "findings": [answered, silent, MINOR]}
        rereview = {"review": "incremental", "since": "abc", "words": "", "author": "build.md",
                    "answers": {"k1": {"answer": "stands", "why": "bounded by the beat."}}}
        told = lenses._again("code", rereview, earlier)
        self.assertIn("- `k1` [code, major] `engine/flows.py`: a hang could end interrupted. Fix: count only a sleep "
                      "after the last beat. Rule: hang-ends-interrupted. The build: stands, bounded by the beat.", told)
        self.assertIn("- `k2` [code, major] `engine/flows.py`: another. Fix: count only a sleep after the last beat. "
                      "Rule: tests. The build gave no answer to it.", told)
        self.assertNotIn("a nit", told)  # another lens's finding
        self.assertIn("with `again`: its key, and its rule as before (only a finding you name by `again` is the one "
                      "the build answered", told)
        self.assertIn("The build's report of its round is `build.md`.", told)
        self.assertNotIn("answered them in", told)  # the answers are beside each finding, not in build.md
        design = lenses._again("code", {**rereview, "mode": "design"}, earlier)
        self.assertNotIn("`k1`", design)
        self.assertNotIn("again`", design)
        self.assertIn("- [code, major] `engine/flows.py`: a hang could end interrupted.", design)
        self.assertIn("The author answered them in `build.md`.", design)


class WithFactory(Session):
    """A session whose step commands and checks run `factory` from this checkout."""

    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"PATH": f"{ROOT / 'home' / 'bin'}{os.pathsep}{os.environ['PATH']}"})
        env.start()  # the check is `factory lenses`, from this checkout
        self.addCleanup(env.stop)


class GateStep(WithFactory):
    """Through the real flow: the shipped gate step (`factory:review-code`) is planned by code before its agent starts,
    and after the agent says it is done its check holds every planned lens to an answer, then code builds the report.
    A lens the agent never launched goes back to the same session by name; no prose the agent wrote is read."""

    def gate(self, answered: bool, block: str = "## Review gate\n\nAll four lenses reported.\n") -> tuple[str, dict, dict]:
        run_id = self.start("gate")
        self.agent(run_id, "build", **{"code.py": "x = 1\n"})
        began = flow.begin(self.p, run_id, "gate")
        self.assertTrue(began["ok"], began)
        out = Path(began["out"])
        (out / "review-gate.md").write_text(block)
        plan = json.loads((out / lenses.PLAN).read_text())  # written by the step's `before`, never by the agent
        if answered:
            for e in plan["lenses"]:
                Path(e["answer"]).write_text(json.dumps({"findings": [FINDING] if e["name"] == "code" else [],
                                                         "looked_at": "the diff"}))
        return run_id, plan, flow.check(self.p, run_id, "gate")

    def test_the_gate_has_its_plan_and_checks_by_its_block_whatever_flow_runs_it(self):
        entry = {e["id"]: e for e in flow.plan(self.p, "gate")}["gate"]
        self.assertEqual([a["run"] for a in entry["before"]], ['factory lenses --plan "$FACTORY_OUT"'])
        self.assertEqual([a["run"] for a in entry["after"]], ['factory lenses --check-lens "$FACTORY_OUT"',
                                                              'factory lenses --report "$FACTORY_OUT"'])
        self.assertIn(lenses.REPORT, entry["makes"])

    def test_the_shipped_gate_reads_the_builds_answers_so_nothing_changed_counts_them(self):
        # a build that answers anew changes what the gate reads (flow._reads): the engine's "nothing changed" sees it
        project = shipped_project()
        for process in ("feature-delivery", "quick-change"):
            with self.subTest(process=process):
                steps = {e["id"]: e for e in flow.plan(project, process)}
                self.assertEqual(steps["gate"]["inputs"]["answers"], {"from": "build", "file": lenses.ANSWERS})
                self.assertIn(lenses.ANSWERS, steps["build"]["makes"])
                # code keeps it when the agent kept none (the bar sent nothing): one of the build's after actions
                self.assertIn('factory lenses --answers "$FACTORY_OUT"', [a["run"] for a in steps["build"]["after"]])

    def test_code_keeps_an_empty_answers_file_when_the_build_kept_none_and_leaves_the_builds_own(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            said: list[str] = []
            self.assertEqual(lenses.main(["--answers", str(out)], config.load(self.repo), said.append), 0)
            self.assertEqual(json.loads((out / lenses.ANSWERS).read_text()), {"answers": []})
            self.assertEqual(lenses.read_answers(out / lenses.ANSWERS), ({}, []))  # no answer, and on its shape
            own = json.dumps({"answers": [{"key": "K", "answer": "fixed", "why": "guarded"}]})
            (out / lenses.ANSWERS).write_text(own)
            self.assertEqual(lenses.main(["--answers", str(out)], config.load(self.repo), said.append), 0)
            self.assertEqual((out / lenses.ANSWERS).read_text(), own)  # the build's, as it wrote it
            (out / lenses.ANSWERS).write_text("")  # an empty file is not made (flow: `makes`)
            lenses.keep_answers(out)
            self.assertEqual(json.loads((out / lenses.ANSWERS).read_text()), {"answers": []})

    def test_a_gate_whose_lenses_did_not_answer_goes_back_to_its_session_naming_them(self):
        _, plan, checked = self.gate(False)  # the prose says all is well; no lens answered
        self.assertFalse(checked["ok"])
        for name in sum(plan["batches"], []):
            self.assertIn(f"{name}: no answer at", checked["feedback"])

    def test_a_gate_whose_every_lens_answered_ends_ok_with_the_report_code_built(self):
        run_id, plan, checked = self.gate(True)
        self.assertTrue(checked["ok"], checked)
        self.assertTrue(flow.end(self.p, run_id, "gate", "ok", checked=True)["ok"])
        self.assertEqual(runlog.get(run_id).steps[-1].result, "ok")
        report = json.loads((outputs.folder(run_id, "gate", 1) / lenses.REPORT).read_text())
        self.assertEqual([e["name"] for e in report["lenses"]], [e["name"] for e in plan["lenses"]])
        self.assertEqual([(f["lenses"], f["place"]) for f in report["findings"]], [(["code"], FINDING["place"])])

    def test_the_report_says_where_each_finding_is_from_the_diff_the_lenses_read(self):
        run_id = self.start("gate")
        self.agent(run_id, "build", **{"code.py": "x = 1\ny = 2\n"})
        began = flow.begin(self.p, run_id, "gate")
        out = Path(began["out"])
        (out / "review-gate.md").write_text("## Review gate\n")
        said = [{**FINDING, "place": "code.py:2", "finding": "on the change"},
                {**FINDING, "place": ".factory.toml:1", "finding": "on a file the change left alone"},
                {**FINDING, "place": "the whole change", "finding": "no place code can read"}]
        for e in json.loads((out / lenses.PLAN).read_text())["lenses"]:
            Path(e["answer"]).write_text(json.dumps({"findings": said if e["name"] == "code" else [],
                                                     "looked_at": "the diff"}))
        self.assertTrue(flow.check(self.p, run_id, "gate")["ok"])
        report = json.loads((out / lenses.REPORT).read_text())
        self.assertEqual({f["finding"]: f["scope"] for f in report["findings"]},
                         {"on the change": lenses.CHANGE, "on a file the change left alone": lenses.OUTSIDE,
                          "no place code can read": lenses.CHANGE})

    def test_a_finding_reported_again_keeps_its_key(self):
        run_id = self.start("gate")
        self.agent(run_id, "build", **{"code.py": "x = 1\n"})
        began = flow.begin(self.p, run_id, "gate")
        self.assertTrue(began["ok"], began)
        out = Path(began["out"])
        (out / "review-gate.md").write_text("## Review gate\n")
        plan = json.loads((out / lenses.PLAN).read_text())
        other = next(e["name"] for e in plan["lenses"] if e["name"] != "code")
        theirs = {**FINDING, "place": "engine/theirs.py", "finding": "their own"}
        for e in plan["lenses"]:
            said = [FINDING] if e["name"] == "code" else [theirs] if e["name"] == other else []
            Path(e["answer"]).write_text(json.dumps({"findings": said, "looked_at": "the diff"}))
        self.assertTrue(flow.check(self.p, run_id, "gate")["ok"])
        self.assertTrue(flow.end(self.p, run_id, "gate", "ok", checked=True)["ok"])
        first = json.loads((out / lenses.REPORT).read_text())
        key = next(f["id"] for f in first["findings"] if f["lenses"] == ["code"])
        their_key = next(f["id"] for f in first["findings"] if f["lenses"] == [other])
        self.assertFalse(flow.execute(self.p, run_id, "bar")["ok"])  # at the bar: back to the build
        began = flow.begin(self.p, run_id, "build")  # it changes the code and answers the code lens's finding by key
        (self.repo / "code.py").write_text("x = 2\n")
        (Path(began["out"]) / lenses.ANSWERS).write_text(json.dumps({"answers": [
            {"key": key, "answer": "stands", "why": "the beat bounds it"}]}))
        self.assertTrue(flow.end(self.p, run_id, "build", "ok")["ok"])
        began = flow.begin(self.p, run_id, "gate")
        self.assertTrue(began["ok"], began)
        out = Path(began["out"])
        (out / "review-gate.md").write_text("## Review gate\n")
        plan = json.loads((out / lenses.PLAN).read_text())
        self.assertEqual(plan["review"], "incremental")
        code = next(e for e in plan["lenses"] if e["name"] == "code")
        self.assertTrue(code["rerun"])  # it had a finding at the bar
        # the build's answer reaches the lens that raised it, beside the finding and its key, from the run's record
        prompt = Path(code["prompt"]).read_text()
        self.assertIn(f"- `{key}` [code, major] `engine/flows.py`: a hang could end interrupted. Fix: count only a "
                      "sleep after the last beat. Rule: hang-ends-interrupted. The build: stands, the beat bounds it.",
                      prompt)
        self.assertIn(lenses.answer_shape("code"), prompt)  # the planned code lens is asked for `rule` and `again`
        self.assertIn('"again"', prompt)
        reworded = {**FINDING, "finding": "an interrupted end can follow a hang", "again": key}
        twice = {**FINDING, "place": "engine/flows.py:9", "finding": "the same hang, said again", "again": key}
        borrowed = {**FINDING, "place": "engine/theirs.py", "finding": "borrowed", "again": their_key}
        made_up = {**FINDING, "place": "engine/other.py", "finding": "another", "again": "nope"}
        for e in plan["lenses"]:
            if e["rerun"]:
                said = [reworded, twice, borrowed, made_up] if e["name"] == "code" else []
                Path(e["answer"]).write_text(json.dumps({"findings": said, "looked_at": "the diff"}))
        self.assertTrue(flow.check(self.p, run_id, "gate")["ok"])
        report = json.loads((out / lenses.REPORT).read_text())
        by = {f["finding"]: f for f in report["findings"] if f["lenses"] == ["code"]}
        self.assertEqual(by["an interrupted end can follow a hang"]["id"], key)  # the earlier key, though reworded
        owns = ("the same hang, said again",  # a second finding naming a key one before it took: kept, its own
                "borrowed",  # a key another lens raised is not this lens's to carry
                "another")  # a key it made up
        for own in owns:
            with self.subTest(own=own):
                self.assertNotIn(by[own]["id"], (key, their_key))
        self.assertEqual(len({by[own]["id"] for own in owns}), len(owns))  # each its own key
        self.assertEqual([f["finding"] for f in report["findings"] if f.get(lenses.SAME)],
                         ["an interrupted end can follow a hang"])  # only the one named `again` carries its answer
        self.assertTrue(all(f.get(lenses.SAME) in (None, True) for f in report["findings"]), report["findings"])

    def test_a_finding_reworded_and_moved_with_no_again_keeps_its_key(self):
        run_id = self.start("gate")
        self.agent(run_id, "build", **{"code.py": "x = 1\n"})
        began = flow.begin(self.p, run_id, "gate")
        out = Path(began["out"])
        (out / "review-gate.md").write_text("## Review gate\n")
        hang = {**FINDING, "place": "code.py:1", "rule": "correctness"}
        name = {**FINDING, "place": "code.py:1", "rule": "naming", "finding": "x says nothing"}
        for e in json.loads((out / lenses.PLAN).read_text())["lenses"]:
            Path(e["answer"]).write_text(json.dumps({"findings": [hang, name] if e["name"] == "code" else [],
                                                     "looked_at": "the diff"}))
        self.assertTrue(flow.check(self.p, run_id, "gate")["ok"])
        self.assertTrue(flow.end(self.p, run_id, "gate", "ok", checked=True)["ok"])
        first = {f["rule"]: f["id"] for f in json.loads((out / lenses.REPORT).read_text())["findings"]}
        self.assertNotEqual(first["correctness"], first["naming"])  # two rules in one file: two keys
        self.assertFalse(flow.execute(self.p, run_id, "bar")["ok"])
        self.agent(run_id, "build", **{"code.py": "\n\nx = 2\n"})  # the lines move; no answers
        began = flow.begin(self.p, run_id, "gate")
        out = Path(began["out"])
        (out / "review-gate.md").write_text("## Review gate\n")
        plan = json.loads((out / lenses.PLAN).read_text())
        reworded = {**hang, "place": "code.py:3", "finding": "an interrupted end can follow a hang"}  # no `again`
        for e in plan["lenses"]:
            if e["rerun"]:
                Path(e["answer"]).write_text(json.dumps({"findings": [reworded] if e["name"] == "code" else [],
                                                         "looked_at": "the diff"}))
        self.assertTrue(flow.check(self.p, run_id, "gate")["ok"])
        found = json.loads((out / lenses.REPORT).read_text())["findings"]
        self.assertEqual([(f["finding"], f["id"], f.get(lenses.SAME)) for f in found if f["lenses"] == ["code"]],
                         [("an interrupted end can follow a hang", first["correctness"], None)])  # its count, no answer

    def test_a_new_finding_of_a_rule_the_build_answered_on_that_file_goes_to_the_build_not_the_person(self):
        # round 1 raises A and the build answers it fixed; round 2's lens finds B, a new problem it gives A's rule on
        # that file, and no `again`: B goes to the build (the build never had it), not to the person with A's answer
        run_id = self.start("gate")
        self.agent(run_id, "build", **{"code.py": "x = 1\n"})
        began = flow.begin(self.p, run_id, "gate")
        out = Path(began["out"])
        (out / "review-gate.md").write_text("## Review gate\n")
        a = {**FINDING, "place": "code.py:1", "rule": "correctness"}
        for e in json.loads((out / lenses.PLAN).read_text())["lenses"]:
            Path(e["answer"]).write_text(json.dumps({"findings": [a] if e["name"] == "code" else [],
                                                     "looked_at": "the diff"}))
        self.assertTrue(flow.check(self.p, run_id, "gate")["ok"])
        self.assertTrue(flow.end(self.p, run_id, "gate", "ok", checked=True)["ok"])
        key = json.loads((out / lenses.REPORT).read_text())["findings"][0]["id"]
        self.assertFalse(flow.execute(self.p, run_id, "bar")["ok"])  # A: new, to the build
        began = flow.begin(self.p, run_id, "build")
        (self.repo / "code.py").write_text("x = 2\n")
        (Path(began["out"]) / lenses.ANSWERS).write_text(json.dumps({"answers": [
            {"key": key, "answer": "fixed", "why": "x is guarded now"}]}))
        self.assertTrue(flow.end(self.p, run_id, "build", "ok")["ok"])
        began = flow.begin(self.p, run_id, "gate")
        out = Path(began["out"])
        (out / "review-gate.md").write_text("## Review gate\n")
        b = {**a, "place": "code.py:1", "finding": "x is read before it is set"}  # new: no `again`
        for e in json.loads((out / lenses.PLAN).read_text())["lenses"]:
            if e["rerun"]:
                Path(e["answer"]).write_text(json.dumps({"findings": [b] if e["name"] == "code" else [],
                                                         "looked_at": "the diff"}))
        self.assertTrue(flow.check(self.p, run_id, "gate")["ok"])
        self.assertTrue(flow.end(self.p, run_id, "gate", "ok", checked=True)["ok"])
        done = flow.execute(self.p, run_id, "bar")
        self.assertFalse(done["ok"])  # B is the build's
        said = done["hooks"][-1]["excerpt"]
        self.assertIn(f"- `{key}` [code, major] `code.py:1`: x is read before it is set.", said)
        self.assertIn("Matched by rule and file to an earlier finding that went to the build 1 time; the review did not "
                      "name it again, so it goes to the build before it can reach the person. The build's answer on its "
                      "key (fixed: x is guarded now) was to an earlier finding the review did not name again, so it is "
                      "not this finding's.", said)
        self.assertNotIn("Still held", said)
        self.assertEqual(flow.advance(self.p, runlog.get(run_id))["step"]["id"], "build")

    def gated(self, run_id: str, findings: list[dict], files: dict[str, str]) -> dict:
        """One round of the real gate: the code lens reports `findings` (the others nothing), then the bar runs."""
        began = flow.begin(self.p, run_id, "gate")
        self.assertTrue(began["ok"], began)
        out = Path(began["out"])
        (out / "review-gate.md").write_text("## Review gate\n")
        for e in json.loads((out / lenses.PLAN).read_text())["lenses"]:
            if e["rerun"]:
                Path(e["answer"]).write_text(json.dumps({"findings": findings if e["name"] == "code" else [],
                                                         "looked_at": "the diff"}))
        self.assertTrue(flow.check(self.p, run_id, "gate")["ok"])
        self.assertTrue(flow.end(self.p, run_id, "gate", "ok", checked=True)["ok"])
        files.update(report=json.loads((out / lenses.REPORT).read_text()))
        return flow.execute(self.p, run_id, "bar")

    def test_a_new_finding_of_a_key_at_its_bound_goes_to_the_build_never_the_person(self):
        # the review's round 3 (build 7): A went to the build twice, then was fixed and answered; B is new, with A's
        # rule and file and no `again`, so it takes A's key and A's count, at the bound: it goes to the build anyway
        self.assertEqual(config.load(self.repo).review.returns(), 2)
        run_id = self.start("gate")
        self.agent(run_id, "build", **{"code.py": "x = 1\n"})
        a = {**FINDING, "place": "code.py:1", "rule": "correctness"}
        seen: dict = {}
        self.assertFalse(self.gated(run_id, [a], seen)["ok"])  # round 1: A new, to the build
        key = seen["report"]["findings"][0]["id"]
        self.agent(run_id, "build", **{"code.py": "x = 2\n"})  # no answer
        self.assertFalse(self.gated(run_id, [{**a, "again": key}], seen)["ok"])  # round 2: A not answered, sent again
        began = flow.begin(self.p, run_id, "build")
        (self.repo / "code.py").write_text("x = 3\n")
        (Path(began["out"]) / lenses.ANSWERS).write_text(json.dumps({"answers": [
            {"key": key, "answer": "fixed", "why": "x is guarded now"}]}))
        self.assertTrue(flow.end(self.p, run_id, "build", "ok")["ok"])
        b = {**a, "finding": "x is read before it is set"}  # round 3: A is gone, B is new
        done = self.gated(run_id, [b], seen)
        self.assertEqual([(f["id"], f.get(lenses.SAME)) for f in seen["report"]["findings"]], [(key, None)])
        self.assertFalse(done["ok"])  # B is the build's
        said = done["hooks"][-1]["excerpt"]
        self.assertIn(f"- `{key}` [code, major] `code.py:1`: x is read before it is set.", said)
        self.assertIn("Matched by rule and file to an earlier finding that went to the build 2 times; the review did not "
                      "name it again, so it goes to the build before it can reach the person.", said)
        self.assertNotIn("At the bound", said)
        self.assertEqual(flow.advance(self.p, runlog.get(run_id))["step"]["id"], "build")  # never the person
        # round 4: the build leaves B unanswered and the lens names B `again`: B is at the key's bound, whose count
        # holds A's two sends and A's answer, and the person reads that, never "never answered"
        self.agent(run_id, "build", **{"code.py": "x = 4\n"})  # no answer
        done = self.gated(run_id, [{**b, "again": key}], seen)
        self.assertTrue(done["ok"], done)
        block = (outputs.folder(run_id, "bar", [s for s in runlog.get(run_id).steps if s.step == "bar"][-1].attempt)
                 / "review-gate.md").read_text()
        self.assertIn(f"- `{key}` [code, major] `code.py:1`: x is read before it is set. Fix: count only a sleep after "
                      "the last beat. At the bound: its key went to the build 3 times, counting the sends of an earlier "
                      "finding on it that the build answered (fixed: x is guarded now) and the review did not name "
                      "again; this finding has no answer of its own (`[review] finding_returns` = 2).", block)
        self.assertNotIn("never answered", block)
        self.assertEqual(flow.advance(self.p, runlog.get(run_id))["step"]["id"], "approve-merge")

    def test_a_build_the_bar_sent_findings_to_that_keeps_no_answers_fails_naming_them(self):
        # code keeps the empty list only when the bar sent this build nothing; sent K and left no file, the build step's
        # own check fails naming K, so the same session answers it: no review round, no count on K
        run_id = self.start("kept-answers")
        began = flow.begin(self.p, run_id, "build")
        (self.repo / "code.py").write_text("x = 1\n")
        self.assertTrue(flow.check(self.p, run_id, "build")["ok"])  # the bar sent nothing yet
        self.assertEqual(json.loads((Path(began["out"]) / lenses.ANSWERS).read_text()), {"answers": []})
        self.assertTrue(flow.end(self.p, run_id, "build", "ok", checked=True)["ok"])
        began = flow.begin(self.p, run_id, "gate")
        (Path(began["out"]) / lenses.REPORT).write_text(json.dumps(of_head(self.repo, {**REPORTED, "findings": [KEPT]})))
        self.assertTrue(flow.end(self.p, run_id, "gate", "ok", checked=True)["ok"])
        self.assertFalse(flow.execute(self.p, run_id, "bar")["ok"])  # K to the build
        self.assertEqual(flow.advance(self.p, runlog.get(run_id))["step"]["id"], "build")
        began = flow.begin(self.p, run_id, "build")
        (self.repo / "code.py").write_text("x = 2\n")
        checked = flow.check(self.p, run_id, "build")
        self.assertFalse(checked["ok"])
        self.assertIn("the review's bar sent this build 1 finding to answer by key: `K`", checked["feedback"])
        self.assertFalse((Path(began["out"]) / lenses.ANSWERS).exists())  # no empty file stands in for the answer
        (Path(began["out"]) / lenses.ANSWERS).write_text(json.dumps({"answers": [
            {"key": "K", "answer": "fixed", "why": "guarded"}]}))
        self.assertTrue(flow.check(self.p, run_id, "build")["ok"])  # the same session answered: the check passes
        self.assertEqual([s.step for s in runlog.get(run_id).steps].count("gate"), 1)  # no review round spent


class Bar(WithFactory):
    """Through the real flow: the bar step holds the gate's report to the bar and routes each finding at it by its key.
    One the build has not answered fails it, and its `on_fail` sends it back to the build, listed by key; one the build
    answered (answers.json) that the review still holds, or one at the bound, passes open at the head of the block, and
    the run goes on to the merge question. It renders the block and what is left, and changes nothing."""

    def reviewed(self, run_id: str, report: dict) -> dict:
        began = flow.begin(self.p, run_id, "gate")
        self.assertTrue(began["ok"], began)
        (Path(began["out"]) / lenses.REPORT).write_text(json.dumps(of_head(self.repo, report)))
        self.assertTrue(flow.end(self.p, run_id, "gate", "ok", checked=True)["ok"])  # the report as given, not built
        self.assertEqual(flow.advance(self.p, runlog.get(run_id))["step"]["id"], "bar")
        return flow.execute(self.p, run_id, "bar")

    def kept(self, run_id: str, name: str) -> str:
        row = [s for s in runlog.get(run_id).steps if s.step == "bar"][-1]
        return (outputs.folder(run_id, "bar", row.attempt) / name).read_text()

    def left(self, run_id: str) -> list[list[str]]:
        """The finding lines of each task the bar kept for later (tasks.json), as one title of the run says them."""
        kept = json.loads(self.kept(run_id, "tasks.json"))["tasks"]
        self.assertTrue(all(t["title"].startswith("Left by the review of ") for t in kept), kept)
        self.assertTrue(all(t["body"].endswith(f"Left by the review of run `{run_id}`.\n") for t in kept), kept)
        return [t["body"].split("\n\n")[0].splitlines() for t in kept]

    def test_nothing_at_the_bar_passes_and_renders_the_block_and_what_is_left(self):
        run_id = self.start("gate")
        self.agent(run_id, "build", **{"code.py": "x = 1\n"})
        done = self.reviewed(run_id, CLEAN)
        self.assertTrue(done["ok"], done)
        self.assertEqual(self.kept(run_id, "review-gate.md"),  # each lens that ran, at the gate's one attempt
                         lenses.render(of_head(self.repo, CLEAN), ("blocking", "major"),
                                       ran_at={"code": 1, "designer": 1, "testing": 1}))
        self.assertEqual(self.left(run_id), [lenses.lines([MINOR])])
        self.assertEqual(flow.advance(self.p, runlog.get(run_id))["step"]["id"], "approve-merge")

    def answered(self, run_id: str, files: dict[str, str], answers: list[dict]) -> None:
        """The build sent findings: it changes the work and keeps its answers by key (lenses.ANSWERS)."""
        began = flow.begin(self.p, run_id, "build")
        self.assertTrue(began["ok"], began)
        for name, text in files.items():
            (self.repo / name).write_text(text)
        (Path(began["out"]) / lenses.ANSWERS).write_text(json.dumps({"answers": answers}))
        self.assertTrue(flow.end(self.p, run_id, "build", "ok")["ok"])

    def test_a_new_finding_after_the_builds_round_goes_to_the_build_not_the_person(self):
        # task 789: four findings new in the last review reached the person, never before the build
        run_id = self.start("gate")
        self.agent(run_id, "build", **{"code.py": "x = 1\n"})
        done = self.reviewed(run_id, {**REPORTED, "findings": [KEPT, MINOR]})
        self.assertFalse(done["ok"])
        self.assertIn("- `K` [code, major] `engine/flows.py`: a hang could end interrupted.", done["hooks"][-1]["excerpt"])
        self.assertEqual(flow.advance(self.p, runlog.get(run_id))["step"]["id"], "build")
        self.answered(run_id, {"code.py": "x = 2\n"}, [{"key": "K", "answer": "stands", "why": "the beat bounds it"}])
        done = self.reviewed(run_id, {**REPORTED, "findings": [KEPT, NEW, MINOR]})  # K still held, N first seen
        self.assertFalse(done["ok"])
        said = done["hooks"][-1]["excerpt"]
        self.assertIn("1 finding at the review's bar for the build", said)
        self.assertIn("- `N` [code, major] `engine/other.py`: new. Fix: count only a sleep after the last beat. New.",
                      said)
        self.assertNotIn("`K`", said)  # answered: the person's, not the build's
        self.assertEqual(flow.advance(self.p, runlog.get(run_id))["step"]["id"], "build")
        self.answered(run_id, {"code.py": "x = 3\n"}, [{"key": "N", "answer": "fixed", "why": "guarded"}])
        done = self.reviewed(run_id, {**REPORTED, "findings": [KEPT, MINOR]})
        self.assertTrue(done["ok"], done)
        self.assertIn("1 answered and still held", done["outputs"]["summary"])
        block = self.kept(run_id, "review-gate.md")
        self.assertTrue(block.startswith("## Review gate\n\n**Open at the bar:**"), block)
        self.assertIn("- `K` [code, major] `engine/flows.py`: a hang could end interrupted. Fix: count only a sleep "
                      "after the last beat. Still held after the build answered it (stands): the beat bounds it.", block)
        self.assertEqual(self.left(run_id), [lenses.lines([MINOR])])  # only what is outside the change and below
        self.assertEqual(flow.advance(self.p, runlog.get(run_id))["step"]["id"], "approve-merge")

    def test_the_gates_own_finding_the_build_answered_reaches_the_person_as_still_held(self):
        # the gate's own SPECS_CHECK finding has no rule: code builds it from the same words every round, so its key is
        # its words and it is that finding, though no lens can name it `again`; answered `stands`, it is the person's
        spec = {"lenses": [lenses.SPECS_CHECK], "severity": "major", "place": "specs/flow.md `the-bar`",
                "finding": "the change edits tests/test_x.py, which this requirement cites as its proof, and leaves the "
                           "requirement as it was",
                "fix": "say in the requirement what the test now proves, or why it still proves it as written"}
        spec = {**spec, "id": lenses.fingerprint(spec, set())}
        self.assertFalse(lenses.matched(spec))
        run_id = self.start("gate")
        self.agent(run_id, "build", **{"code.py": "x = 1\n"})
        done = self.reviewed(run_id, {**REPORTED, "findings": [spec]})
        self.assertFalse(done["ok"])  # new: the build's
        self.answered(run_id, {"code.py": "x = 2\n"},
                      [{"key": spec["id"], "answer": "stands", "why": "the test still proves it as written"}])
        done = self.reviewed(run_id, {**REPORTED, "findings": [spec]})  # the same finding, built again by code
        self.assertTrue(done["ok"], done)
        self.assertIn("1 answered and still held", done["outputs"]["summary"])
        block = self.kept(run_id, "review-gate.md")
        self.assertIn(f"- `{spec['id']}` [specs check, major] `specs/flow.md `the-bar``", block)
        self.assertIn("Still held after the build answered it (stands): the test still proves it as written.", block)
        self.assertNotIn("earlier finding", block)
        self.assertEqual(flow.advance(self.p, runlog.get(run_id))["step"]["id"], "approve-merge")

    def bound(self) -> int:
        """The bar's bound in force for this project (`[review] finding_returns`, else derived)."""
        return config.load(self.repo).review.returns()

    def test_a_finding_the_build_did_not_answer_goes_back_as_not_answered(self):
        # task 786: one finding the build never answered cost a person's round
        bound = self.bound()
        self.assertGreaterEqual(bound, 2, "the default sends a finding back new, then not answered")
        run_id = self.start("gate")
        self.agent(run_id, "build", **{"code.py": "x = 1\n"})
        self.assertFalse(self.reviewed(run_id, {**REPORTED, "findings": [KEPT]})["ok"])
        for n in range(1, bound):
            self.agent(run_id, "build", **{"code.py": f"x = {n + 1}\n"})  # no answers.json
            done = self.reviewed(run_id, {**REPORTED, "findings": [KEPT]})
            self.assertFalse(done["ok"])
            self.assertIn(f"Not answered: it went to the build {n} time{'s' if n != 1 else ''} before.",
                          done["hooks"][-1]["excerpt"])
            run = runlog.get(run_id)
            self.assertEqual(flow.advance(self.p, run)["step"]["id"], "build")  # not a question to the person
            self.assertEqual(flow.asks_again(run), "")
        self.agent(run_id, "build", **{"code.py": "x = 0\n"})  # again no answer
        done = self.reviewed(run_id, {**REPORTED, "findings": [KEPT]})
        self.assertTrue(done["ok"], done)  # at the bound
        self.assertIn("- `K` [code, major] `engine/flows.py`: a hang could end interrupted. Fix: count only a sleep "
                      f"after the last beat. At the bound: it went to the build {bound} times and was never answered "
                      f"(`[review] finding_returns` = {bound}).",
                      self.kept(run_id, "review-gate.md"))
        self.assertEqual(flow.advance(self.p, runlog.get(run_id))["step"]["id"], "approve-merge")

    def test_a_finding_first_raised_in_a_later_round_has_its_own_sends(self):
        # the round cap the review held: a finding raised in round 2 had one send, one raised in round 3 none
        self.assertEqual(self.bound(), 2, "the default: new, then not answered")
        late = {**FINDING, "id": "L", "place": "engine/late.py", "finding": "raised in round 3"}
        run_id = self.start("gate")
        self.agent(run_id, "build", **{"code.py": "x = 1\n"})
        self.assertFalse(self.reviewed(run_id, {**REPORTED, "findings": [KEPT]})["ok"])  # round 1: K new
        self.answered(run_id, {"code.py": "x = 2\n"}, [{"key": "K", "answer": "stands", "why": "the beat bounds it"}])
        done = self.reviewed(run_id, {**REPORTED, "findings": [KEPT, NEW]})  # round 2: N first raised
        self.assertFalse(done["ok"])
        self.assertIn("- `N` [code, major] `engine/other.py`: new. Fix: count only a sleep after the last beat. New.",
                      done["hooks"][-1]["excerpt"])
        self.agent(run_id, "build", **{"code.py": "x = 3\n"})  # N left unanswered
        again = {**NEW, lenses.SAME: True}  # the lens names N `again` from here on
        done = self.reviewed(run_id, {**REPORTED, "findings": [KEPT, again, late]})  # round 3: L first raised
        self.assertFalse(done["ok"])
        said = done["hooks"][-1]["excerpt"]
        self.assertIn("2 findings at the review's bar for the build", said)
        self.assertIn("- `N` [code, major] `engine/other.py`: new. Fix: count only a sleep after the last beat. Not "
                      "answered: it went to the build 1 time before.", said)
        self.assertIn("- `L` [code, major] `engine/late.py`: raised in round 3. Fix: count only a sleep after the last "
                      "beat. New.", said)  # to the build, not the person
        self.assertNotIn("`K`", said)
        self.assertEqual(flow.advance(self.p, runlog.get(run_id))["step"]["id"], "build")
        self.answered(run_id, {"code.py": "x = 4\n"}, [{"key": "L", "answer": "stands", "why": "late is never read"}])
        done = self.reviewed(run_id, {**REPORTED, "findings": [KEPT, again, {**late, lenses.SAME: True}]})  # round 4
        self.assertTrue(done["ok"], done)  # the person sees each only answered and held, or at its own bound
        self.assertIn("2 answered and still held, 1 at the bound", done["outputs"]["summary"])
        block = self.kept(run_id, "review-gate.md")
        self.assertIn("`K` [code, major] `engine/flows.py`: a hang could end interrupted. Fix: count only a sleep after "
                      "the last beat. Still held after the build answered it (stands): the beat bounds it.", block)
        self.assertIn("`N` [code, major] `engine/other.py`: new. Fix: count only a sleep after the last beat. At the "
                      "bound: it went to the build 2 times and was never answered (`[review] finding_returns` = 2).",
                      block)
        self.assertIn("`L` [code, major] `engine/late.py`: raised in round 3. Fix: count only a sleep after the last "
                      "beat. Still held after the build answered it (stands): late is never read.", block)
        self.assertNotIn("New", block.split("Reviewed `")[0])
        self.assertEqual(flow.advance(self.p, runlog.get(run_id))["step"]["id"], "approve-merge")

    def test_after_the_person_sends_the_work_back_each_finding_counts_again(self):
        run_id = self.start("gate")
        self.agent(run_id, "build", **{"code.py": "x = 1\n"})
        self.assertFalse(self.reviewed(run_id, {**REPORTED, "findings": [KEPT]})["ok"])
        self.answered(run_id, {"code.py": "x = 2\n"}, [{"key": "K", "answer": "stands", "why": "the beat bounds it"}])
        self.assertTrue(self.reviewed(run_id, {**REPORTED, "findings": [KEPT]})["ok"])  # answered: the person's
        self.assertEqual(flow.advance(self.p, runlog.get(run_id))["step"]["id"], "approve-merge")
        flow.answer(self.p, run_id, "approve-merge", "changes", who="p", person=True, note="handle the hang")
        self.agent(run_id, "build", **{"code.py": "x = 3\n"})
        done = self.reviewed(run_id, {**REPORTED, "findings": [KEPT]})  # the counts and answers start again
        self.assertFalse(done["ok"])
        self.assertIn("after the last beat. New.", done["hooks"][-1]["excerpt"])
        self.assertEqual(flow.advance(self.p, runlog.get(run_id))["step"]["id"], "build")

    def test_answers_off_their_shape_are_no_answer_and_named(self):
        run_id = self.start("gate")
        self.agent(run_id, "build", **{"code.py": "x = 1\n"})
        self.assertFalse(self.reviewed(run_id, {**REPORTED, "findings": [KEPT]})["ok"])
        self.answered(run_id, {"code.py": "x = 2\n"}, [{"key": "K", "answer": "maybe", "why": "unsure"}])
        done = self.reviewed(run_id, {**REPORTED, "findings": [KEPT]})
        self.assertFalse(done["ok"])
        said = done["hooks"][-1]["excerpt"]
        self.assertIn("Not answered: it went to the build 1 time before.", said)
        self.assertIn("answers.json of build (attempt 2): answer 1 (K): `answer` is one of fixed, stands", said)

    def test_a_minor_finding_on_the_changes_own_lines_goes_back_and_one_elsewhere_is_left(self):
        run_id = self.start("gate")
        self.agent(run_id, "build", **{"code.py": "x = 1\n"})
        ours = {**MINOR, "place": "code.py:1", "finding": "name x for what it holds", "scope": lenses.CHANGE}
        theirs = {**MINOR, "scope": lenses.OUTSIDE}
        done = self.reviewed(run_id, {**CLEAN, "findings": [ours, theirs]})
        self.assertFalse(done["ok"])
        self.assertIn("`code.py:1`: name x for what it holds", done["hooks"][-1]["excerpt"])
        self.assertEqual(self.left(run_id), [lenses.lines([theirs])])

    def test_the_block_names_the_attempt_each_lens_ran_at_from_the_runs_record(self):
        run_id = self.start("gate")
        self.agent(run_id, "build", **{"code.py": "x = 1\n"})
        first = {**REPORTED, "lenses": [{"name": n, "reported": True} for n in ("code", "architect", "testing")]}
        self.assertFalse(self.reviewed(run_id, first)["ok"])  # at the bar: back to the build
        self.agent(run_id, "build", **{"code.py": "x = 2\n"})
        again = {**CLEAN, "lenses": [{"name": "code", "reported": True, "attempt": 1},  # the agent's word is not read
                                     {"name": "architect", "reported": True, "carried": True},
                                     {"name": "testing", "reported": True, "carried": True}]}
        done = self.reviewed(run_id, again)
        self.assertTrue(done["ok"], done)
        block = self.kept(run_id, "review-gate.md")
        self.assertIn("- code: ran at attempt 2: no findings", block)
        self.assertIn("- architect: carried forward from attempt 1: no findings", block)


class MergeBrief(WithFactory):
    """The merge question says how many of the gate's lenses reported, from the report the gate kept."""

    def test_the_gate_line_counts_the_lenses_that_reported_and_the_findings(self):
        run_id = self.start("gate")
        self.agent(run_id, "build", **{"code.py": "x = 1\n"})
        began = flow.begin(self.p, run_id, "gate")
        (Path(began["out"]) / lenses.REPORT).write_text(json.dumps(REPORTED))
        flow.end(self.p, run_id, "gate", "ok", checked=True)
        run = runlog.get(run_id)
        view = brief.FACTS["tests_ci"](rec=brief.record(run), run=run, plan=flow.plan(self.p, "gate"),
                                       kept=brief._kept(self.p, run))  # the Tests and CI view of the merge's brief
        self.assertIn("- Review gate: 4 of 4 lenses reported (code, architect, designer, testing); findings: 1 major, "
                      "1 minor", view["text"])

    def test_a_gate_line_says_which_lenses_did_not_report(self):
        self.assertEqual(brief.gate_line(EARLY), "Review gate: 0 of 2 lenses reported; no report from code, architect; "
                                                 "no findings")


class NoProseIsParsed(unittest.TestCase):
    """The principle: the factory reads the gate's typed report, and nothing parses the markdown an agent wrote."""

    def test_the_markdown_readers_and_the_gate_special_cases_are_gone(self):
        for module, names in ((lenses, ("reports", "unreported", "bar_fixes", "unread", "gate_problem", "GATE_BLOCK",
                                        "check_report", "report_problems", "report_shape")),
                              (flow, ("gate_contract", "gate_again"))):
            for name in names:
                self.assertFalse(hasattr(module, name), f"{module.__name__}.{name}")
        agent = (ROOT / "engine" / "engine" / "activities" / "agent.py").read_text()
        self.assertNotIn("_gate_broken", agent)


if __name__ == "__main__":
    unittest.main()
