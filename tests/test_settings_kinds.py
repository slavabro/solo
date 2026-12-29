"""A face never publishes a change itself (CLAUDE.md rule 9): every settings change is the `settings.change` flow's
step, through one registry of kinds (sfactory/settingskinds.py). Each kind keeps one contract: it touches only the
paths it names, refuses a bad field and a change that changes nothing, and says what it did. A retried step opens no
second PR."""

from __future__ import annotations

import dataclasses
import json
import re
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import isolation  # noqa: F401 — the user's state is never touched (tests/isolation.py)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins" / "factory"))

from sfactory import cli, config, configbranch, confighome, delivery, settingskinds  # noqa: E402
from sfactory import engine as engine_mod  # noqa: E402
from sfactory.ci import write as ci_write  # noqa: E402

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
TOML = """
[deploy]
record = "github-deployments"
order = ["staging", "production"]

[deploy.environments.staging]

[deploy.environments.production]
"""
TASKS = """[tracker]
kind = "github"
repo = "o/shop"

[[kinds]]
id = "feature"
department = "engineering"
"""
# per kind: (name, fields that change something, fields it refuses)
CASES = {
    "tasks": ("", {"kind.0.id": "bug", "kind.0.department": "quality"}, {"kind.0.id": "bug"}),
    "ci": ("", {"stall_minutes": "25"}, {"stall_minutes": "soon"}),
    "deploy-policy": ("", {"production.gate": "ask"}, {"production.nope": "x"}),
    "template": ("release-notes", {}, {"body": "anything"}),
    "verify": ("", {"commands": "make test\nmake lint"}, {"command": "make test"}),
    "executors": ("", {"runs_in": "engine session"}, {"runs_in": "engine ci"}),
    "support": ("", {"enabled": "yes", "max_handling": "3", "operations": "resume-run=ask rerun-ci=off"},
                {"max_sessions": "2"}),
    "dispatch": ("", {"max_parallel": "2", "ask_kinds": "product money"}, {"max_parallel": "many"}),
    "limits": ("", {"window": "30", "open_hours": "8"}, {"open_hours": "soon"}),
    "landing": ("", {"candidates": "2", "ask_after_repair": "always", "unasked": "quick-change"},
                {"candidates": "many"}),
    "practice": ("testing", {"addendum": "Owners: `tests/CLAUDE.md`.\nwaive: testing.one-tier — one tier here\n"},
                 {"addendum": "waive: testing.gone — x\n"}),
    "review": ("", {"lenses_at_once": "2"}, {"lenses_at_once": "many"}),
    "settings": ("", {"dispatch.max_parallel": "3", "merge.docs_only": "docs/**\n*.md", "agent.sandbox.local_binding": "yes"},
                 {"dispatch.max_parallel": "many"}),
    "endings": ("check.failed", {"says": "At {step}, “{check}” did not hold."}, {"says": "At {step}, {nowhere} said no."}),
}
# a stand-in `gh`: `pr list` shows the PR it opened (none at first); `pr create` fails once when told to
FAKE_GH = """
import json, sys
from pathlib import Path
state = Path(sys.argv[1])
args = sys.argv[2:]
calls = state / "calls.jsonl"
with calls.open("a") as f:
    f.write(json.dumps(args) + "\\n")
if args[:2] == ["pr", "list"]:
    branch = args[args.index("--head") + 1]
    opened = state / "opened.json"
    found = [p for p in (json.loads(opened.read_text()) if opened.is_file() else []) if p["branch"] == branch]
    print(json.dumps([{"url": p["url"], "title": p["title"]} for p in found]))
elif args[:2] == ["pr", "create"]:
    if (state / "fail-once").exists():
        (state / "fail-once").unlink()
        print("GraphQL: was submitted too quickly", file=sys.stderr)
        sys.exit(1)
    opened = state / "opened.json"
    prs = json.loads(opened.read_text()) if opened.is_file() else []
    url = f"https://github.com/o/shop/pull/{len(prs) + 7}"
    prs.append({"url": url, "title": args[args.index("--title") + 1], "branch": args[args.index("--head") + 1],
                "body": args[args.index("--body") + 1]})
    opened.write_text(json.dumps(prs))
    print(url)
"""


def git(*args: str, cwd: Path) -> str:
    return subprocess.run([*GIT, *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class Fixture(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        origin, self.repo = self.base / "origin.git", self.base / "shop"
        git("init", "-q", "--bare", "-b", "main", str(origin), cwd=self.base)
        git("init", "-q", "-b", "main", str(self.repo), cwd=self.base)
        (self.repo / ".factory.toml").write_text(TOML)
        (self.repo / ".factory").mkdir()
        (self.repo / ".factory/tasks.toml").write_text(TASKS)
        git("add", "-A", cwd=self.repo)
        git("commit", "-qm", "seed", cwd=self.repo)
        git("remote", "add", "origin", str(origin), cwd=self.repo)
        git("push", "-q", "origin", "main", cwd=self.repo)
        for key, value in (("user.name", "t"), ("user.email", "t@t"), ("commit.gpgsign", "false")):
            git("config", key, value, cwd=self.repo)
        self.state = self.base / "gh-state"
        self.state.mkdir()
        script = self.base / "fake_gh.py"
        script.write_text(FAKE_GH)
        self.gh = self.base / "gh"
        self.gh.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "{self.state}" "$@"\n')
        self.gh.chmod(0o755)
        self.cfg = config.load(self.repo)

    def creates(self) -> list[list[str]]:
        calls = self.state / "calls.jsonl"
        return [c for c in map(json.loads, calls.read_text().splitlines()) if c[:2] == ["pr", "create"]] \
            if calls.is_file() else []

    def changed(self, branch: str) -> set[str]:
        return set(git("diff", "--name-only", "origin/main", f"origin/{branch}", cwd=self.repo).split())


OPENS_A_PR = re.compile(r"\b(publish_change|_open_pr|publish_init|publish)\b(?=\()")  # flow.py's ways to open a PR
FLOW_EDITS_UNTIL_361 = {  # a flow edit made at a terminal (`factory sdlc set|init --pr`): a PR before the move, then the action
    ("plugins/factory/sfactory/sdlc.py", "publish"), ("plugins/factory/sfactory/sdlc.py", "publish_init"),
}


class NoFaceOpensAPrItself(unittest.TestCase):
    def test_only_the_flow_module_and_the_registry_open_a_pr_with_flow_edits_named_until_361(self):
        allowed = {ROOT / "plugins/factory/sfactory/flow.py", ROOT / "plugins/factory/sfactory/settingskinds.py",
                   ROOT / "plugins/factory/sfactory/flowsteps.py"}  # the flow-apply block: a flow's step, not a face
        found = {(str(p.relative_to(ROOT)), m.group(1)) for folder in ("plugins/factory/sfactory", "engine/engine")
                 for p in (ROOT / folder).rglob("*.py") if p not in allowed
                 for m in re.finditer(r"\b\w*flow\w*\." + OPENS_A_PR.pattern, p.read_text())}
        self.assertEqual(sorted(found - FLOW_EDITS_UNTIL_361), [],
                         "a face opens a PR by itself: start the settings.change action instead")
        self.assertEqual(sorted(FLOW_EDITS_UNTIL_361 - found), [], "an exception no longer needed: drop it")


class EveryKindKeepsOneContract(Fixture):
    def test_every_kind_has_a_case_here(self):
        # a new kind keeps the same contract; revert and move act on the config branch itself (ByHome)
        self.assertLessEqual(set(settingskinds.KINDS) - {"revert", "move"}, set(CASES))

    def test_each_kind_touches_only_its_paths_says_what_it_did_and_refuses_a_bad_field_and_no_change(self):
        for key, (name, fields, bad) in CASES.items():
            with self.subTest(key):
                made = settingskinds.publish(self.cfg, key, name, fields, f"run-{key}", gh=str(self.gh))
                self.assertTrue(made["url"].startswith("https://github.com/o/shop/pull/"))
                self.assertTrue(made["branch"].startswith(settingskinds.KINDS[key].prefix))
                self.assertTrue(made["branch"].endswith(f"-run-{key}"))
                title, body = self.creates()[-1][self.creates()[-1].index("--title") + 1], \
                    self.creates()[-1][self.creates()[-1].index("--body") + 1]
                self.assertTrue(title.strip() and body.strip())
                tree = self.base / f"tree-{key}"
                git("worktree", "add", "-q", "--detach", str(tree), "origin/main", cwd=self.repo)
                paths, _, _ = settingskinds.KINDS[key].change(self.cfg, name, fields)(tree)
                self.assertEqual(self.changed(made["branch"]), set(paths))  # what it touched is what it named
                with self.assertRaisesRegex(settingskinds.REFUSALS, "nothing to change"):  # applied again: a no-op
                    settingskinds.KINDS[key].change(self.cfg, name, fields)(tree)
                with self.assertRaises(settingskinds.KindError):
                    settingskinds.publish(self.cfg, key, name, bad, f"bad-{key}", gh=str(self.gh))
        self.assertEqual(git("worktree", "list", cwd=self.repo).count("\n"), len(CASES))  # its own trees are gone

    def test_an_unknown_kind_or_template_or_a_name_where_none_is_taken_is_refused(self):
        with self.assertRaisesRegex(settingskinds.KindError, "no kind of settings 'secrets'"):
            settingskinds.publish(self.cfg, "secrets", "", {}, "k", gh=str(self.gh))
        with self.assertRaisesRegex(settingskinds.KindError, "no factory template '../../etc'"):
            settingskinds.publish(self.cfg, "template", "../../etc", {}, "k", gh=str(self.gh))
        with self.assertRaisesRegex(settingskinds.KindError, "takes no name"):
            settingskinds.publish(self.cfg, "tasks", "x", {"designs": "d/{key}.md"}, "k", gh=str(self.gh))
        self.assertEqual(self.creates(), [])

    def test_an_executors_change_writes_the_project_default_and_refuses_what_no_executor_is(self):
        tree = self.base / "tree"
        git("worktree", "add", "-q", "--detach", str(tree), "origin/main", cwd=self.repo)
        paths, title, _ = settingskinds.KINDS["executors"].change(self.cfg, "", {"runs_in": "session"})(tree)
        self.assertEqual((paths, title), ([".factory.toml"], "sdlc: flows with no runs_in run in session"))
        self.assertEqual(config.load(tree).sdlc.runs_in, ["session"])
        for fields, said in (({"runs_in": "mars"}, "one or both of"), ({"runs_in": " "}, "one or both of"),
                             ({"runs_in": "engine", "default": "x"}, "takes only `runs_in`")):
            with self.subTest(fields), self.assertRaisesRegex(settingskinds.KindError, said):
                settingskinds.KINDS["executors"].change(self.cfg, "", fields)
        with self.assertRaisesRegex(settingskinds.KindError, "already says that"):
            settingskinds.KINDS["executors"].change(self.cfg, "", {"runs_in": "session"})(tree)

    def test_a_support_change_writes_what_support_reads_and_refuses_bad_values_in_words(self):
        tree = self.base / "tree"
        git("worktree", "add", "-q", "--detach", str(tree), "origin/main", cwd=self.repo)
        change = settingskinds.KINDS["support"].change
        paths, title, body = change(self.cfg, "", {"enabled": "yes", "operations": "resume-run=ask"})(tree)
        self.assertEqual((paths, title), ([".factory.toml"], "support: 2 settings"))
        self.assertIn('support.enabled = true\nsupport.operations.resume-run = "ask"', body)
        now = config.load(tree).support
        self.assertEqual((now.enabled, dict(now.modes)), (True, {"resume-run": "ask"}))
        self.assertEqual(change(self.cfg, "", {"enabled": "no"})(tree)[1], "support: support.enabled = false")
        self.assertFalse(config.load(tree).support.enabled)
        for fields, said in (({"enabled": "true"}, "yes or no"), ({"max_handling": "two"}, "whole number above 0"),
                             ({"max_handling": "0"}, "whole number above 0"), ({"max_handling": ""}, "whole number above 0"),
                             ({"operations": "resume-run=maybe"}, "id=mode"), ({"operations": "ask"}, "id=mode"),
                             ({"operations": "rerunci=off"}, "there is no operation rerunci"),
                             ({"flows": "x"}, "takes only"), ({}, "nothing to change")):
            with self.subTest(fields), self.assertRaisesRegex(settingskinds.REFUSALS, said):
                change(self.cfg, "", fields)(tree)

    def test_a_dispatch_change_writes_the_section_and_refuses_a_bad_number_level_and_key(self):
        tree = self.base / "tree"
        git("worktree", "add", "-q", "--detach", str(tree), "origin/main", cwd=self.repo)
        kind = settingskinds.KINDS["dispatch"]
        kind.change(self.cfg, "", {"max_parallel": "3", "auto_approve": "simple", "flows": ""})(tree)
        got = config.load(tree).dispatch
        self.assertEqual((got.max_parallel, got.auto_approve, got.flows), (3, "simple", []))
        kind.change(self.cfg, "", {"max_parallel": ""})(tree)  # empty: the project's own count goes, the machine's bounds it
        self.assertIsNone(config.load(tree).dispatch.max_parallel)
        for fields, said in (({"max_parallel": "0"}, "at least 1"), ({"max_parallel": "many"}, "whole number"),
                             ({"auto_approve": "complex"}, "auto_approve is simple, standard"),
                             ({"max_open": "2"}, "takes max_parallel"), ({}, "takes max_parallel")):
            with self.subTest(fields), self.assertRaisesRegex(settingskinds.REFUSALS, said):
                kind.change(self.cfg, "", fields)(tree)

    def test_how_many_lenses_a_review_runs_at_once_is_set_and_emptied_back_to_every_one(self):
        tree = self.base / "tree"
        git("worktree", "add", "-q", "--detach", str(tree), "origin/main", cwd=self.repo)
        kind = settingskinds.KINDS["review"]
        kind.change(self.cfg, "", {"lenses_at_once": "2"})(tree)
        self.assertEqual(config.load(tree).review.lenses_at_once, 2)
        kind.change(self.cfg, "", {"lenses_at_once": ""})(tree)
        self.assertIsNone(config.load(tree).review.lenses_at_once)
        with self.assertRaisesRegex(settingskinds.REFUSALS, "at least 1"):
            kind.change(self.cfg, "", {"lenses_at_once": "0"})(tree)

    def test_how_many_times_one_finding_goes_back_is_set_and_emptied_back_to_derived(self):
        tree = self.base / "tree"
        git("worktree", "add", "-q", "--detach", str(tree), "origin/main", cwd=self.repo)
        kind = settingskinds.KINDS["review"]
        kind.change(self.cfg, "", {"finding_returns": "0"})(tree)  # 0: nothing goes back, every finding is the person's
        self.assertEqual(config.load(tree).review.finding_returns, 0)
        kind.change(self.cfg, "", {"finding_returns": ""})(tree)
        self.assertIsNone(config.load(tree).review.finding_returns)
        for value in ("-1", "many"):
            with self.subTest(value), self.assertRaisesRegex(settingskinds.REFUSALS, "whole number"):
                kind.change(self.cfg, "", {"finding_returns": value})(tree)

    def test_a_settings_change_writes_any_one_value_setting_by_its_name_and_leaves_tables_and_other_forms(self):
        """The project's settings form: each `<section>.<key>` as its default's type, a list one item per line, an
        empty field back to the default; what holds already changes nothing; tables and CI's or the delivery policy's
        own settings are refused with where they change."""
        tree = self.base / "tree"
        git("worktree", "add", "-q", "--detach", str(tree), "origin/main", cwd=self.repo)
        change = settingskinds.KINDS["settings"].change
        paths, title, body = change(self.cfg, "", {"limits.window": "30", "landing.unasked": "quick-change\nfix",
                                                   "agent.sandbox.tls_service": "no", "look.widths": "390\n1280",
                                                   "dispatch.max_parallel": ""})(tree)  # empty, not written: as it holds
        got = config.load(tree)
        self.assertEqual((paths, title), ([".factory.toml"], "settings: 4 changes"))
        self.assertEqual((got.limits.window, got.landing.unasked, got.agent_sandbox.tls_service, got.look.widths),
                         (30, ["quick-change", "fix"], False, (390, 1280)))
        self.assertNotIn("dispatch", (tree / ".factory.toml").read_text())
        self.assertIn("- `limits.window`: default → 30", body)
        change(self.cfg, "", {"limits.window": ""})(tree)  # empty: the key goes, its default holds
        self.assertEqual(config.load(tree).limits.window, config.Limits().window)
        for fields, said in (({"ci.gate": "CI"}, "its own form sets it"), ({"deploy.release": "tags"}, "own form"),
                             ({"limits.nope": "1"}, "no such setting"),
                             ({"limits.window": "soon"}, "a whole number"), ({"agent.attribution": "maybe"}, "yes or no"),
                             ({"commits.style": "loud"}, "commits.style"), ({}, "at least one setting"),
                             ({"look.widths": "wide"}, "whole numbers")):
            with self.subTest(fields), self.assertRaisesRegex(settingskinds.REFUSALS, said):
                change(self.cfg, "", fields)(tree)
        with self.assertRaisesRegex(settingskinds.KindError, "nothing to change"):
            change(self.cfg, "", {"merge.hold_label": "hold"})(tree)

    def test_a_practice_addendum_is_written_checked_and_taken_out_when_empty(self):
        """A project's addendum to a factory practice, with its waivers: written to `<sdlc dir>/practices/<name>.md`,
        refused when the reader would refuse it, and removed when the form sends it empty."""
        tree = self.base / "tree"
        git("worktree", "add", "-q", "--detach", str(tree), "origin/main", cwd=self.repo)
        change = settingskinds.KINDS["practice"].change
        paths, title, body = change(self.cfg, "testing", {"addendum": "Owners: `tests/CLAUDE.md`.\n"})(tree)
        self.assertEqual((paths, title), ([".factory/practices/testing.md"], "practice: the project's addendum to testing"))
        self.assertEqual((tree / ".factory/practices/testing.md").read_text(), "Owners: `tests/CLAUDE.md`.\n")
        with self.assertRaisesRegex(settingskinds.KindError, "nothing to change"):
            change(self.cfg, "testing", {"addendum": "Owners: `tests/CLAUDE.md`.\n"})(tree)
        change(self.cfg, "testing", {"addendum": ""})(tree)
        self.assertFalse((tree / ".factory/practices/testing.md").exists())
        for name, fields, said in (("testing", {"addendum": "waive: testing.one-tier\n"}, "gives no reason"),
                                   ("nope", {"addendum": "x"}, "no practice `nope`"),
                                   ("testing", {"text": "x"}, "takes only `addendum`")):
            with self.subTest(said), self.assertRaisesRegex(settingskinds.REFUSALS, said):
                change(self.cfg, name, fields)(tree)

    def test_a_table_is_changed_as_its_toml_and_checked_before_it_is_written(self):
        """A table or an array of tables (config.TABLES): the field is its TOML, with its header; it replaces the
        table wherever the file had it, other keys keep their comments, an empty field takes it out, and what the
        reader refuses is refused before anything is written."""
        tree = self.base / "tree"
        git("worktree", "add", "-q", "--detach", str(tree), "origin/main", cwd=self.repo)
        (tree / ".factory.toml").write_text('[verify]\ncommands = ["true"]  # the gate\n\n[[verify.tier]]\nname = "a"\n'
                                            'when = ["a/**"]\ncommands = ["make a"]\n\n[worktree.env]\nA = "1"\n')
        change = settingskinds.KINDS["settings"].change
        _, title, body = change(self.cfg, "", {
            "verify.tier": '[[verify.tier]]\nname = "web"\nwhen = ["web/**"]\ncommands = ["make web"]\n',
            "worktree.env": "", "lens": '[[lens]]\nname = "data"\nskill = "factory:lens-code"\nmode = "code"\nwhen = ["data/**"]\n'})(tree)
        text = (tree / ".factory.toml").read_text()
        got = config.load(tree)
        self.assertEqual([(x.name, x.commands) for x in got.verify_tiers], [("web", ["make web"])])
        self.assertNotIn("[worktree.env]", (tree / ".factory.toml").read_text())
        self.assertIn('commands = ["true"]  # the gate', text)  # the rest as it was written
        self.assertEqual(title, "settings: 3 changes")
        self.assertIn("`verify.tier`", body)
        for fields, said in (({"verify.tier": '[verify.tier]\nfast = 3\n'}, "array of tables"),
                             ({"verify.tier": '[limits]\nwindow = 3\n'}, "give only verify.tier"),
                             ({"verify.tier": "[verify.tier\n"}, "TOML")):
            with self.subTest(fields), self.assertRaisesRegex(settingskinds.REFUSALS, said):
                change(self.cfg, "", fields)(tree)

    def test_a_table_as_the_form_shows_it_is_written_back_as_it_was_wherever_the_file_had_it(self):
        """tomledit.table_text and set_table: a table with tables under it, an array of tables, and a table the
        file wrote inline in its parent, each shown and written back to the same values."""
        from sfactory import tomledit
        cases = (("a.b", {"x": 1, "y": ["p", "q"], "deep": {"z": True}}), ("lens", [{"name": "n", "when": ["w/**"]}]))
        for name, value in cases:
            with self.subTest(name):
                path = tuple(name.split("."))
                shown = tomledit.table_text(path, value)
                out = tomledit.set_table('top = 1  # kept\n\n[a]\nb = { x = 0 }\nc = 2\n', path, shown)
                got = tomllib.loads(out)
                node = got
                for part in path:
                    node = node[part]
                self.assertEqual(node, value)
                self.assertIn("top = 1  # kept", out)
                self.assertEqual(got["a"]["c"], 2)

    def test_every_setting_is_one_the_settings_kind_writes_and_has_a_value_in_force(self):
        for name in config.declared():
            with self.subTest(name):
                config.in_force(self.cfg, name)  # every name resolves on Config
                self.assertEqual(settingskinds.writable(name), name not in {f"ci.{k}" for k in ci_write.FORM_KEYS}
                                 and name not in ("deploy.release", "repo.config"))  # CI's form; the policy; the move
        rows = {r["name"]: r for r in config.settings_shown(self.cfg, (self.repo / ".factory.toml").read_text())}
        self.assertEqual(set(rows), set(config.declared()))
        self.assertEqual(rows["deploy.record"]["written"], "github-deployments")
        self.assertIsNone(rows["limits.window"]["written"])
        self.assertEqual(rows["limits.window"]["value"], config.Limits().window)

    def test_a_tasks_change_reads_the_default_branch_not_the_checkout(self):
        (self.repo / ".factory/tasks.toml").write_text(TASKS.replace("engineering", "local-only"))  # never pushed
        made = settingskinds.publish(self.cfg, "tasks", "", {"designs": "docs/{key}.md"}, "k", gh=str(self.gh))
        shown = git("show", f"origin/{made['branch']}:.factory/tasks.toml", cwd=self.repo)
        self.assertIn('department = "engineering"', shown)
        self.assertIn('designs = "docs/{key}.md"', shown)


class AnEndingsChangeKeepsOnlyWhatChanged(unittest.TestCase):
    def test_fields_that_say_what_the_factory_says_are_not_written_and_a_kind_saying_nothing_goes(self):
        """The Desk's reword form sends every field; only those the person changed become the project's own, so a
        later correction of the factory's words still reaches the project (endingsources.factory_fields)."""
        from sfactory import endingsources

        factory = endingsources.factory_fields("check.failed")
        sent = {**factory, "says": "At {step}, a check we keep was not met."}
        text = settingskinds.endings_text("", "check.failed", sent)
        [entry] = tomllib.loads(text)["kind"]
        self.assertEqual(entry, {"id": "check.failed", "says": "At {step}, a check we keep was not met."})
        back = settingskinds.endings_text(text, "check.failed", factory)  # set back to the factory's words
        self.assertEqual(tomllib.loads(back).get("kind", []), [])


class ARetryOpensNoSecondPr(Fixture):
    def test_publishing_twice_under_one_key_returns_the_open_pr(self):
        first = settingskinds.publish(self.cfg, "ci", "", {"stall_minutes": "25"}, "run-1", gh=str(self.gh))
        again = settingskinds.publish(self.cfg, "ci", "", {"stall_minutes": "25"}, "run-1", gh=str(self.gh))
        self.assertEqual((again["url"], again["branch"]), (first["url"], first["branch"]))
        self.assertEqual(len(self.creates()), 1)

    def test_a_branch_pushed_without_its_pr_gets_only_the_pr(self):
        (self.state / "fail-once").write_text("")
        with self.assertRaisesRegex(settingskinds.KindError, "is pushed, but the PR could not be opened"):
            settingskinds.publish(self.cfg, "deploy-policy", "", {"production.gate": "ask"}, "run-2", gh=str(self.gh))
        branch = "factory/deploy-policy-run-2"
        pushed = git("rev-parse", f"origin/{branch}", cwd=self.repo)
        made = settingskinds.publish(self.cfg, "deploy-policy", "", {"production.gate": "ask"}, "run-2",
                                     gh=str(self.gh))
        git("fetch", "-q", "origin", cwd=self.repo)
        self.assertEqual(git("rev-parse", f"origin/{branch}", cwd=self.repo), pushed)  # nothing pushed again
        [create] = self.creates()[-1:]
        self.assertEqual(made["title"], "deploy(production): release gate → waits for your yes")
        self.assertIn("Only `.factory.toml` changes", create[create.index("--body") + 1])  # the body, from its commit


class ByHome(Fixture):
    """Once the project has moved, a change of how the factory works here is one commit on the config branch and no
    PR; what the code needs still opens a PR; a form mixing both is refused by their labels."""

    def setUp(self) -> None:
        super().setUp()
        self.forge = mock.patch("sfactory.gh.ensure_ruleset", self.ruleset)
        self.forge.start()
        self.addCleanup(self.forge.stop)
        self.rulesets: list[str] = []

    def ruleset(self, root, branch):
        if branch not in self.rulesets:
            self.rulesets.append(branch)
        return {"name": branch}

    def head(self) -> str:
        return git("rev-parse", f"refs/heads/{confighome.BRANCH}", cwd=self.base / "origin.git")

    def write_main(self, text: str) -> None:
        (self.repo / ".factory.toml").write_text(text)
        git("commit", "-qam", "settings", cwd=self.repo)
        git("push", "-q", "origin", "main", cwd=self.repo)

    def move(self, who: str = "pat", key: str = "run-move") -> dict[str, str]:
        made = settingskinds.publish(self.cfg, "move", "", {}, key, gh=str(self.gh), who=who, why="go live")
        self.cfg = config.load(self.repo)
        return made

    def test_factory_kinds_commit_live_and_verify_still_opens_a_pr(self):
        self.write_main(TOML + "\n[limits]\nwindow = 20\n")
        self.move()
        prs = len(self.creates())
        made = settingskinds.publish(self.cfg, "limits", "", {"window": "30"}, "run-l", gh=str(self.gh), who="pat",
                                     why="steadier")
        self.assertEqual((made["sha"], made["title"]), (self.head(), "limits.window: 20 → 30"))
        settingskinds.publish(self.cfg, "dispatch", "", {"max_parallel": "2"}, "run-d", gh=str(self.gh))
        self.assertEqual(len(self.creates()), prs)  # no PR for either
        self.assertEqual(config.load_committed(self.repo).dispatch.max_parallel, 2)
        made = settingskinds.publish(self.cfg, "verify", "", {"commands": "make test"}, "run-v", gh=str(self.gh))
        self.assertTrue(made["url"].startswith("https://github.com/o/shop/pull/"))
        self.assertEqual(len(self.creates()), prs + 1)

    def test_a_form_mixing_homes_is_refused_naming_both_by_their_labels(self):
        self.move()
        with self.assertRaises(settingskinds.KindError) as caught:
            settingskinds.publish(self.cfg, "settings", "", {"limits.window": "3", "verify.commands": "make"}, "run-x",
                                  gh=str(self.gh))
        said = str(caught.exception)
        self.assertIn(f"limits.window ({confighome.LABELS[confighome.FACTORY]})", said)
        self.assertIn(f"verify.commands ({confighome.LABELS[confighome.CODE]})", said)

    def test_a_file_kinds_home_is_its_files(self):
        self.assertEqual(settingskinds.home_of(self.cfg, settingskinds.KINDS["tasks"], "", {}), confighome.FACTORY)
        self.assertEqual(settingskinds.home_of(self.cfg, settingskinds.KINDS["template"], "release-notes", {}),
                         confighome.CODE)
        self.assertEqual(settingskinds.home_of(self.cfg, settingskinds.KINDS["verify"], "", {}), confighome.CODE)

    def test_the_move_carries_every_factory_key_and_file_once_and_reads_the_same_before_and_after(self):
        self.write_main(TOML + '\n[limits]\nwindow = 7\n\n[verify]\ncommands = ["make ci"]\n')
        before = config.load_committed(self.repo)
        made = self.move()
        self.assertEqual(made["sha"], self.head())
        branch = f"origin/{confighome.BRANCH}"
        settings = tomllib.loads(git("show", f"{branch}:.factory/{confighome.SETTINGS_FILE}", cwd=self.repo))
        self.assertEqual(settings, {"limits": {"window": 7}, "deploy": {
            "order": ["staging", "production"], "environments": {"staging": {}, "production": {}}}})  # each named
        self.assertEqual(git("show", f"{branch}:.factory/tasks.toml", cwd=self.repo), TASKS.strip())
        entry = configbranch.log(self.repo)[0]
        self.assertEqual((entry.kind, entry.who, set(entry.settings)), ("move", "pat", {"limits.window", "deploy.order"}))
        self.assertEqual(self.rulesets, [confighome.BRANCH])
        self.assertEqual(self.changed("factory/move-run-move"), {".factory.toml", ".factory/tasks.toml"})
        pr_code = git("show", "origin/factory/move-run-move:.factory.toml", cwd=self.repo)
        self.assertTrue(config.marked(pr_code), pr_code)  # the PR writes the code's own word that it has moved
        after = config.load_committed(self.repo)
        same = lambda c: dataclasses.replace(c, strays=(), explicit=frozenset(), repo_config="")  # noqa: E731
        self.assertEqual(same(after), same(before))
        self.assertEqual(config.lost(self.repo), confighome.BranchState(confighome.UNMARKED, confighome.unmarked()))
        pre = git("rev-parse", "origin/main", cwd=self.repo)
        git("push", "-q", "origin", "origin/factory/move-run-move:refs/heads/main", cwd=self.repo)  # the PR merges
        git("fetch", "-q", "origin", cwd=self.repo)
        self.assertIsNone(config.lost(self.repo))
        merged = config.load_committed(self.repo)
        self.assertEqual(merged.repo_config, confighome.BRANCH)
        self.assertEqual(same(merged), same(before))  # the pair reads the same, with the stray copies gone
        # the step run again, inside its run (pinned at the commit it started at, before the move): it checks the
        # default branch as just fetched with the branch, never the pin; one branch, one ruleset, one commit, one PR
        git("update-ref", f"{config.PIN}/run-move", pre, cwd=self.repo)
        read, at_ref = [], settingskinds.flow_mod.at_ref
        with mock.patch.dict("os.environ", {config.FLOW_RUN: "run-move"}), mock.patch.object(
                settingskinds.flow_mod, "at_ref", lambda root, rev: (read.append(rev), at_ref(root, rev))[1]):
            again = self.move()
        self.assertEqual(read, [config.Revision("origin/main", f"origin/{confighome.BRANCH}")])
        self.assertEqual((again["sha"], self.head(), len(self.rulesets), len(self.creates())),
                         (made["sha"], made["sha"], 1, 1))
        with self.assertRaisesRegex(settingskinds.KindError, "already moved on"):
            self.move(key="run-other")

    def test_a_move_whose_pr_was_closed_unmerged_is_the_historys_problem_until_the_default_branch_says_it(self):
        """The branch is there and the code never said it moved: every reader still reads the branch (one value at
        every moment), and the problem says so, naming what makes it right, until the default branch says it."""
        self.write_main(TOML + "\n[limits]\nwindow = 7\n")
        self.move()
        git("push", "-q", "origin", ":factory/move-run-move", cwd=self.repo)  # the PR closed, its branch deleted
        git("fetch", "-q", "--prune", "origin", cwd=self.repo)
        self.assertFalse(config.marked(config.text_at(self.repo, "origin/main")))
        self.assertEqual(config.revision(self.repo).config, f"origin/{confighome.BRANCH}")
        state = config.lost(self.repo)
        self.assertEqual(state, confighome.BranchState(confighome.UNMARKED, confighome.unmarked()))
        self.assertFalse(state.saves_refused or state.reads_refused)  # its saves still land, its reads go on
        self.assertIn("does not say the project has moved", state.words)
        self.assertIn("reopen it", state.words)
        self.assertEqual(config.load_committed(self.repo).limits.window, 7)
        settingskinds.publish(self.cfg, "limits", "", {"window": "9"}, "run-l", gh=str(self.gh))  # the writer agrees
        self.assertEqual(config.load_committed(self.repo).limits.window, 9)

    def test_a_revert_writes_back_one_change_and_the_move_is_not_undone(self):
        self.write_main(TOML + "\n[limits]\nwindow = 20\n")
        moved = self.move()
        made = settingskinds.publish(self.cfg, "limits", "", {"window": "30"}, "run-l", gh=str(self.gh))
        settingskinds.publish(self.cfg, "revert", made["sha"], {}, "run-r", gh=str(self.gh), who="sam", why="oops")
        self.assertEqual(config.load_committed(self.repo).limits.window, 20)
        entry = configbranch.log(self.repo)[0]
        self.assertEqual((entry.kind, entry.who, entry.settings), ("revert", "sam", ("limits.window",)))
        with self.assertRaisesRegex(settingskinds.KindError, "the move is not undone here"):
            settingskinds.publish(self.cfg, "revert", moved["sha"], {}, "run-r2", gh=str(self.gh))


    def test_an_environment_left_at_its_defaults_changes_its_gate_live_after_the_move(self):
        self.move()  # the fixture's two environments hold no key of their own: every value a default
        prs = len(self.creates())
        made = settingskinds.publish(self.cfg, "deploy-policy", "", {"staging.gate": "ask"}, "run-g", gh=str(self.gh),
                                     who="pat", why="look first")
        self.assertEqual(made["sha"], self.head())
        self.assertEqual(len(self.creates()), prs)  # live: no PR
        settings = tomllib.loads(git("show", f"origin/{confighome.BRANCH}:.factory/{confighome.SETTINGS_FILE}",
                                     cwd=self.repo))
        self.assertEqual(settings["deploy"]["environments"]["staging"], {"gate": "ask"})
        self.assertNotIn("record", settings["deploy"])  # the code's key stays in .factory.toml
        env = next(x for x in config.load_committed(self.repo).deploy.environments if x.name == "staging")
        self.assertEqual(env.gate, "ask")

    def test_a_deploy_kept_only_with_the_code_changes_live_too(self):
        self.write_main('[deploy]\nrecord = "github-deployments"\n\n[deploy.environments.staging]\n')
        self.move()
        made = settingskinds.publish(self.cfg, "deploy-policy", "", {"staging.gate": "ask"}, "run-g2",
                                     gh=str(self.gh))
        self.assertEqual(made["sha"], self.head())


class TheStep(Fixture):
    def run_step(self, data: dict[str, str]) -> tuple[str, list[dict[str, str]]]:
        run = SimpleNamespace(project=self.cfg.project, id="run-9", who="cli", executor="session")
        env = {f"FACTORY_DATA_{k.upper()}": v for k, v in data.items()}
        real = settingskinds.publish
        with mock.patch.object(settingskinds, "publish", lambda *a, **k: real(*a, **k, gh=str(self.gh))):  # the stand-in gh
            return cli.settings_change(self.cfg, run, env)

    def test_the_runs_kind_and_values_open_a_pr_under_the_runs_id(self):
        summary, links = self.run_step({"kind": "tasks", "values": json.dumps({"designs": "docs/{key}.md"})})
        self.assertEqual(summary, "Opened tasks: .factory/tasks.toml from the Desk")
        self.assertEqual(links, [{"label": "PR #7", "url": "https://github.com/o/shop/pull/7"}])
        self.assertEqual(self.changed("factory/tasks-settings-run-9"), {".factory/tasks.toml"})

    def test_on_a_moved_project_a_live_kind_commits_and_says_so_with_no_link(self):
        with mock.patch("sfactory.gh.ensure_ruleset", lambda root, branch: {"name": branch}):
            settingskinds.publish(self.cfg, "move", "", {}, "run-move", gh=str(self.gh), who="pat", why="go live")
        self.cfg = config.load(self.repo)
        prs = len(self.creates())
        with mock.patch.object(engine_mod, "reads_change", return_value=None):  # no engine serves it here
            summary, links = self.run_step({"kind": "limits", "values": json.dumps({"window": "12"}), "why": "w"})
        self.assertTrue(summary.startswith(f"{configbranch.COMMITTED} "), summary)
        self.assertIn("every run that starts now reads it", summary)
        self.assertEqual(links, [])
        self.assertEqual(len(self.creates()), prs)
        entry = configbranch.log(self.repo)[0]
        self.assertEqual((entry.kind, entry.run, entry.why, entry.settings), ("limits", "run-9", "w", ("limits.window",)))
        self.assertEqual(config.load_committed(self.repo).limits.window, 12)

    def step_main(self, data: dict[str, str]) -> tuple[int, dict]:
        """`factory step settings-change` as a flow runs it (cli.main, its run in the run log): its exit and result."""
        from sfactory import runlog

        run = runlog.start(self.cfg.project, str(self.repo), "settings-change", who="pat", executor="engine")
        result = self.base / "result.json"
        env = {"FACTORY_RUN": run.id, "FACTORY_RESULT": str(result),
               **{f"FACTORY_DATA_{k.upper()}": v for k, v in data.items()}}
        with mock.patch.dict("os.environ", env):
            code = cli.main(["--repo", str(self.repo), "step", "settings-change"])
        runlog.finish(run.id, "failed")  # what the engine does with the step's exit, not under test here
        return code, json.loads(result.read_text())

    def moved_branch_head(self) -> str:
        with mock.patch("sfactory.gh.ensure_ruleset", lambda root, branch: {"name": branch}):
            settingskinds.publish(self.cfg, "move", "", {}, "run-move", gh=str(self.gh), who="pat", why="go live")
        self.cfg = config.load(self.repo)
        return git("rev-parse", f"refs/heads/{confighome.BRANCH}", cwd=self.base / "origin.git")

    def test_a_push_lost_on_the_transport_exits_75_not_done_and_the_branch_is_unmoved(self):
        from sfactory import causes

        before = self.moved_branch_head()
        git("remote", "set-url", "--push", "origin", str(self.base / "nowhere.git"), cwd=self.repo)  # fetch still works
        code, result = self.step_main({"kind": "limits", "values": json.dumps({"window": "12"}), "why": "w"})
        self.assertEqual(code, causes.TEMPFAIL)  # the world's: the step's one rerun is safe under the run's key
        self.assertTrue(result["summary"].startswith("Not done: the push did not reach origin"), result)
        self.assertEqual(git("rev-parse", f"refs/heads/{confighome.BRANCH}", cwd=self.base / "origin.git"), before)

    def test_a_change_the_remote_refuses_exits_1_not_done_and_the_branch_is_unmoved(self):
        before = self.moved_branch_head()
        hook = self.base / "origin.git" / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\necho 'no pushes today' >&2\nexit 1\n")
        hook.chmod(0o755)
        code, result = self.step_main({"kind": "limits", "values": json.dumps({"window": "12"}), "why": "w"})
        self.assertEqual(code, 1)  # the change's own failure: no rerun lands it
        self.assertTrue(result["summary"].startswith("Not done: the remote refused the push"), result)
        self.assertEqual(git("rev-parse", f"refs/heads/{confighome.BRANCH}", cwd=self.base / "origin.git"), before)

    def test_values_that_are_not_an_object_of_text_fail_the_step_with_the_reason(self):
        for values, said in (("{", "not JSON"), ('["a"]', "a JSON object of text"), ('{"a": 1}', "of text")):
            with self.subTest(values), self.assertRaisesRegex(delivery.DeliveryError, said):
                self.run_step({"kind": "ci", "values": values})
        with self.assertRaisesRegex(delivery.DeliveryError, "no kind of settings 'nope'"):
            self.run_step({"kind": "nope"})


if __name__ == "__main__":
    unittest.main()
