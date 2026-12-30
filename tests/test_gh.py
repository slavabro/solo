"""sfactory/gh.py: the one wrapper of the gh command line drops gh's hints for people from what it captures."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

import isolation  # noqa: F401 — the user's state is never touched (tests/isolation.py)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "factory"))

from sfactory import gh  # noqa: E402

HINT = ("hint: if you need to wait for this pull request to be reviewed, merged, or closed before continuing, use "
        "this instead of polling:\n    gh event listen --resource https://github.com/o/r/pull/7 --event x\n"
        "  - It prints the first event as a JSON line on stdout and exits; run it again to wait for the next one.\n"
        "  - See `gh event listen --help` for other event types.\n")


class WithoutHintsTest(unittest.TestCase):
    def test_a_hint_and_its_indented_lines_go_and_everything_else_stays(self):
        said = f"https://github.com/o/r/pull/7\n{HINT}NOT MERGED #7: FIX\n"
        self.assertEqual(gh.without_hints(said), "https://github.com/o/r/pull/7\nNOT MERGED #7: FIX\n")
        self.assertEqual(gh.without_hints(HINT.rstrip("\n")), "")  # one at the very end, without its newline

    def test_gits_hints_and_a_word_hint_in_a_log_are_not_ghs(self):
        git = "hint: Updates were rejected because the remote contains work\nhint: that you do not have locally.\n"
        log = "test_hint: ok\n    hint: indented, in a traceback\n"
        self.assertEqual(gh.without_hints(git), git)
        self.assertEqual(gh.without_hints(log), log)

    def test_a_refusal_is_what_github_said_not_the_hint_after_it(self):
        def runner(argv, **kw):
            return subprocess.CompletedProcess(argv, 1, "", "GraphQL: Could not resolve to a PullRequest\n" + HINT)
        with self.assertRaisesRegex(gh.GhError, "Could not resolve to a PullRequest$"):
            gh.run(Path("."), "pr", "view", "7", runner=runner)

    def test_call_drops_hints_from_both_streams(self):
        def runner(argv, **kw):
            self.assertEqual((kw["env"]["GH_PROMPT_DISABLED"], kw["env"]["NO_COLOR"]), ("1", "1"))
            return subprocess.CompletedProcess(argv, 0, "7\n" + HINT, HINT)
        done = gh.call(Path("."), "pr", "view", runner=runner)
        self.assertEqual((done.stdout, done.stderr), ("7\n", ""))


class EveryTest(unittest.TestCase):
    def test_a_list_is_asked_again_for_more_while_it_comes_back_full(self):
        rows, asked = list(range(250)), []

        def read(limit):
            asked.append(limit)
            return rows[:limit]
        self.assertEqual(gh.every(read), rows)
        self.assertEqual(asked, [gh.PER_PAGE, 2 * gh.PER_PAGE, 4 * gh.PER_PAGE])
        self.assertEqual(gh.every(lambda limit: [1, 2]), [1, 2])  # one short read: all there is

    def test_a_list_newest_first_is_read_back_to_what_is_wanted_and_no_further(self):
        rows, asked = list(range(4 * gh.PER_PAGE, 0, -1)), []  # newest first
        wanted = rows[gh.PER_PAGE + gh.PER_PAGE // 2]  # in the second page

        def read(limit):
            asked.append(limit)
            return rows[:limit]
        got = gh.every(read, until=lambda got: got[-1] < wanted)
        self.assertEqual(got, rows[:2 * gh.PER_PAGE])  # the read that reached past it, whole
        self.assertEqual(asked, [gh.PER_PAGE, 2 * gh.PER_PAGE])


class OpenPullRequestsTest(unittest.TestCase):
    def test_every_open_pull_request_is_read_however_many(self):
        from sfactory import designscope

        prs = [{"number": n, "title": "t", "headRefName": f"b{n}", "files": []} for n in range(150)]

        def answer(cmd, **kw):
            limit = int(cmd[cmd.index("--limit") + 1])
            return subprocess.CompletedProcess(cmd, 0, json.dumps(prs[:limit]), "")
        with mock.patch.object(subprocess, "run", side_effect=answer):
            got, why = designscope.open_prs(Path("."))
        self.assertEqual((len(got), why), (150, ""))


class ApiAllTest(unittest.TestCase):
    def pages(self, items, asked):
        def run(cmd, **kw):
            path = cmd[cmd.index("GET") + 1]
            asked.append(path)
            page = int(path.rsplit("page=", 1)[1])
            return subprocess.CompletedProcess(cmd, 0, json.dumps(items[(page - 1) * gh.PER_PAGE:page * gh.PER_PAGE]), "")
        return run

    def test_a_list_is_read_page_by_page_to_the_last(self):
        asked = []
        got = gh.api_all(Path("."), "repos/{owner}/{repo}/pulls?state=closed", run_=self.pages(list(range(230)), asked))
        self.assertEqual(got, list(range(230)))
        self.assertEqual(asked[-1], f"repos/{{owner}}/{{repo}}/pulls?state=closed&per_page={gh.PER_PAGE}&page=3")

    def test_it_stops_at_the_first_page_past_what_is_wanted(self):
        asked = []
        got = gh.api_all(Path("."), "x", until=lambda page: page[-1] >= 150, run_=self.pages(list(range(1000)), asked))
        self.assertEqual((len(got), len(asked)), (200, 2))

    def test_a_last_page_that_comes_back_full_goes_on_to_a_short_one(self):
        """The first answer says 200, and the list grew to 230 while it was read: page 2 comes back full, so page 3
        is asked, and every item is kept once."""
        items = [{"id": i} for i in range(230)]
        asked = []

        def get(path):
            asked.append(path)
            page = int(path.rsplit("page=", 1)[1])
            return {"total_count": 200, "items": items[(page - 1) * gh.PER_PAGE:page * gh.PER_PAGE]}
        got = gh.api_all(Path("."), "x", "items", get=get)
        self.assertEqual(got, items)
        self.assertIn(f"x?per_page={gh.PER_PAGE}&page=3", asked)

    def test_a_list_past_the_forges_cap_asks_no_page_past_it_and_is_read_once(self):
        """A filtered list says 1500 but the forge gives 1,000 of it (`most`): pages 1 to 10 are asked once each, and
        the cap is not taken as a list that changed while read."""
        items = [{"id": i} for i in range(1000)]
        asked = []

        def get(path):
            asked.append(path)
            page = int(path.rsplit("page=", 1)[1])
            return {"total_count": 1500, "items": items[(page - 1) * gh.PER_PAGE:page * gh.PER_PAGE]}
        got = gh.api_all(Path("."), "x", "items", get=get, most=1000)
        self.assertEqual(got, items)
        self.assertEqual(sorted(int(a.rsplit("page=", 1)[1]) for a in asked), list(range(1, 11)))


class OnceTest(unittest.TestCase):
    def test_an_item_is_named_by_its_id_or_its_sha_and_one_with_neither_is_kept(self):
        commits = [{"sha": "a"}, {"sha": "b"}, {"sha": "a", "later": True}, {"name": "x"}, {"name": "x"}]
        self.assertEqual(gh.once(commits), [{"sha": "a"}, {"sha": "b"}, {"name": "x"}, {"name": "x"}])


class RulesetTest(unittest.TestCase):
    """A branch's ruleset is asked for, check then act: one found by its name makes none; a missing one is made once."""

    def forge(self, held: list[dict]):
        asked: list[tuple[str, str]] = []

        def runner(argv, **kw):
            method, path = argv[argv.index("-X") + 1], argv[argv.index("-X") + 2]
            asked.append((method, path))
            if method == "POST":
                made = json.loads(kw["input"])
                held.append({**made, "id": len(held) + 1})
                return subprocess.CompletedProcess(argv, 0, json.dumps(held[-1]), "")
            return subprocess.CompletedProcess(argv, 0, json.dumps(held), "")
        return runner, asked

    def test_a_ruleset_found_by_name_makes_none(self):
        runner, asked = self.forge([{"id": 9, "name": "factory/config"}])
        self.assertEqual(gh.ensure_ruleset(Path("."), "factory/config", run_=runner)["id"], 9)
        self.assertEqual([m for m, _ in asked], ["GET"])

    def test_a_missing_ruleset_is_made_once_guarding_deletion_and_non_fast_forward(self):
        held: list[dict] = []
        runner, asked = self.forge(held)
        made = gh.ensure_ruleset(Path("."), "factory/config", run_=runner)
        self.assertEqual([r["type"] for r in made["rules"]], ["deletion", "non_fast_forward"])
        self.assertEqual(made["conditions"]["ref_name"]["include"], ["refs/heads/factory/config"])
        gh.ensure_ruleset(Path("."), "factory/config", run_=runner)
        self.assertEqual([m for m, _ in asked], ["GET", "POST", "GET"])
        self.assertEqual(len(held), 1)

    def test_a_forge_without_rulesets_says_so(self):
        def runner(argv, **kw):
            return subprocess.CompletedProcess(argv, 1, "", "gh: Upgrade to GitHub Pro or make this repository public "
                                                            "to enable this feature. (HTTP 403)\n")
        with self.assertRaises(gh.NoRulesets):
            gh.ensure_ruleset(Path("."), "factory/config", run_=runner)


class MergedPullRequestsTest(unittest.TestCase):
    def test_merged_ones_are_read_past_any_search_cap_and_only_back_to_the_cursor(self):
        from sfactory import cost

        def pr(n, merged, updated):
            return {"number": n, "head": {"ref": f"b{n}"}, "merged_at": merged, "updated_at": updated}
        closed = [pr(n, f"2026-11-{30 - n // 100:02d}T00:00:00Z" if n % 2 == 0 else None,
                     f"2026-11-{30 - n // 100:02d}T00:00:00Z") for n in range(1500)]  # past search's 1,000
        asked = []

        def run(cmd, **kw):
            path = cmd[cmd.index("GET") + 1]
            asked.append(path)
            page = int(path.rsplit("page=", 1)[1])
            return subprocess.CompletedProcess(cmd, 0, json.dumps(closed[(page - 1) * 100:page * 100]), "")
        with mock.patch.object(gh, "run", side_effect=lambda root, *a, runner=None, **kw: json.loads(
                run(["gh", *a], **kw).stdout)):
            every = cost._gh_merged("/r", "")
            self.assertEqual(len(every), 750)  # every merged one, the closed-unmerged left out
            asked.clear()
            later = cost._gh_merged("/r", "2026-11-29T00:00:00Z")
        self.assertEqual({p["mergedAt"] for p in later}, {"2026-11-30T00:00:00Z", "2026-11-29T00:00:00Z"})
        self.assertEqual(len(asked), 3)  # pages back to the cursor, inclusive, and no further


if __name__ == "__main__":
    unittest.main()
