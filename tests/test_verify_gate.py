"""The project's tests and their one runner (`factory verify`, sfactory/gate.py): the groups (`[[verify.tier]]`, the
gate `[verify] commands`), the two words a step asks with (`tiers`, `scope`), the plan, the run of each group in a
machine test slot, and the record a step keeps (`tiers.md`), read from the group's JUnit report. Every group's command
here is a `python3 -c` line that writes what the test reads, never a real test tool.
Run: python3 -m unittest discover -s tests -p 'test_verify_gate.py'"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "factory"))

from sfactory import config, gate, sdlc  # noqa: E402

TOML = '''[verify]
commands = ["true", "touch gate-ran"]

[[verify.tier]]
name = "unit"
when = ["**"]
commands = ["touch tier-ran"]
'''
# what a group's command tells: the three names a run sets, written where the test reads them
TELL = ("python3 -c \"import json, os; open('told.json', 'w').write(json.dumps({k: os.environ.get(k) for k in "
        "('FACTORY_SCOPE', 'FACTORY_BASE', 'FACTORY_TIER')}))\"")
ONE_FAILS = """<testsuites><testsuite tests="2">
<testcase classname="t.Case" name="test_good" time="0.5"/>
<testcase classname="t.Case" name="test_bad" time="0.5"><failure message="AssertionError: 1 != 2"/></testcase>
</testsuite></testsuites>"""
# a tool that writes its report and fails, as a script in the fixture repo (`write_report.py`)
WRITE_REPORT = "python3 write_report.py && exit 1"
REPORTER = ("import pathlib\np = pathlib.Path('out/reports')\np.mkdir(parents=True, exist_ok=True)\n"
            f"(p / 't.xml').write_text({ONE_FAILS!r})\n")
GROUPS = '''[verify]
commands = ["true"]

[[verify.tier]]
name = "unit"
changed = "echo unit-changed"
commands = ["echo unit-all"]

[[verify.tier]]
name = "types"
when = ["engine/**"]
commands = ["echo types"]

[[verify.tier]]
name = "evals"
cost = "paid"
when = ["skills/**"]
commands = ["echo evals"]
'''


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout.strip()


class Repo(unittest.TestCase):
    """A fixture repository: `main` with one commit, and a branch `work` off it."""

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "config", "user.email", "t@example.com")
        git(self.root, "config", "user.name", "t")
        (self.root / "README.md").write_text("x\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "start")
        self.start = git(self.root, "rev-parse", "HEAD")
        git(self.root, "checkout", "-qb", "work")

    def cfg(self, text: str = TOML) -> config.Config:
        (self.root / ".factory.toml").write_text(text)
        return config.load(self.root)

    def run_it(self, cfg: config.Config, *argv: str) -> tuple[int, list[str]]:
        said: list[str] = []
        return gate.main(list(argv), cfg, said.append), said

    def step(self, **inputs: str) -> tuple[Path, mock._patch]:
        """A flow step's folder, and its environment: the folder and the step's inputs."""
        out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        env = {"FACTORY_OUT": str(out), **{f"FACTORY_IN_{k.upper()}": v for k, v in inputs.items()}}
        return out, mock.patch.dict(os.environ, env)


class Words(unittest.TestCase):
    def test_left_out_is_every_free_group_at_scope_changed(self):
        self.assertEqual(gate.asked(), gate.Ask((), gate.CHANGED))
        self.assertEqual(gate.asked("all", ""), gate.Ask((), gate.CHANGED))
        self.assertEqual(gate.asked("  ", " all "), gate.Ask((), gate.ALL))

    def test_names_split_on_commas_and_spaces(self):
        self.assertEqual(gate.asked("gate, unit  types").names, ("gate", "unit", "types"))
        self.assertEqual(gate.asked("evals").words(), "tiers evals, scope changed")
        self.assertEqual(gate.asked().words(), "tiers all, scope changed")


class Problems(Repo):
    def test_an_unknown_group_and_an_unknown_scope_are_each_said_with_what_is_known(self):
        found = gate.problems(self.cfg(GROUPS), gate.asked("unit nope", "some"))
        self.assertEqual(len(found), 2, found)
        self.assertIn("no tier `nope`: the project's tiers are gate, unit, types, evals", found[0])
        self.assertIn("scope is one of changed, all, not `some`", found[1])

    def test_all_beside_a_name_is_refused_and_a_sound_ask_has_none(self):
        cfg = self.cfg(GROUPS)
        self.assertIn(gate.ALONE, gate.problems(cfg, gate.Ask(("all", "unit"), "all")))
        self.assertEqual(gate.together(["all", "gate"]), [gate.ALONE])
        self.assertEqual(gate.together(["all"]) + gate.together(["gate", "unit"]), [])
        self.assertEqual(gate.problems(cfg, gate.asked("gate evals", "all")), [])

    def test_an_unknown_word_on_the_command_line_exits_2(self):
        code, said = self.run_it(self.cfg(GROUPS), "--tiers", "nope", "--list")
        self.assertEqual(code, 2)
        self.assertIn("no tier `nope`", said[0])


class Plan(Repo):
    def names(self, planned: list[gate.Planned]) -> list[tuple[str, tuple[str, ...]]]:
        return [(p.tier.name, p.commands) for p in planned]

    def test_all_leaves_a_paid_group_out_naming_it_runs_it_and_the_gate_runs_first(self):
        cfg = self.cfg(GROUPS)
        every = gate.plan(cfg, gate.asked("", "all"), ["skills/x.md"])
        self.assertEqual([p.tier.name for p in every], ["gate", "unit", "types"])
        self.assertEqual(self.names(gate.plan(cfg, gate.asked("evals", "all"), ["x"])), [("evals", ("echo evals",))])

    def test_at_changed_a_group_with_a_changed_command_runs_it_and_a_when_group_the_change_misses_says_why(self):
        planned = gate.plan(self.cfg(GROUPS), gate.asked(), ["plugins/x.py"])
        self.assertEqual(self.names(planned), [("gate", ("true",)), ("unit", ("echo unit-changed",)), ("types", ())])
        self.assertEqual(planned[2].why, "the change touches none of its paths (engine/**)")

    def test_a_when_group_the_change_touches_runs_whole(self):
        planned = gate.plan(self.cfg(GROUPS), gate.asked("types"), ["engine/a.py"])
        self.assertEqual(self.names(planned), [("types", ("echo types",))])

    def test_when_git_cannot_tell_every_group_asked_runs_at_all(self):
        planned = gate.plan(self.cfg(GROUPS), gate.asked(), None)
        self.assertEqual(self.names(planned), [("gate", ("true",)), ("unit", ("echo unit-all",)),
                                               ("types", ("echo types",))])

    def test_whole_lists_each_groups_whole_commands_and_never_a_changed_one(self):
        whole = gate.whole(self.cfg(GROUPS))
        self.assertEqual(whole, ["true", "echo unit-all", "echo types", "echo evals"])
        self.assertNotIn("echo unit-changed", whole)

    def test_may_run_is_every_command_of_the_groups_asked_at_either_scope(self):
        cfg = self.cfg(GROUPS)
        self.assertEqual(gate.may_run(cfg, gate.asked()), ["true", "echo unit-all", "echo unit-changed", "echo types"])
        self.assertEqual(gate.may_run(cfg, gate.asked("evals")), ["echo evals"])


class LineAsks(unittest.TestCase):
    def test_a_runner_line_is_read_with_its_flags_or_the_steps_inputs(self):
        self.assertEqual(gate.line_asks("factory verify --tiers gate", {}), gate.Ask(("gate",), gate.CHANGED))
        self.assertEqual(gate.line_asks("factory verify --tiers 'gate unit' --scope all", {}),
                         gate.Ask(("gate", "unit"), gate.ALL))
        self.assertEqual(gate.line_asks("factory verify --step", {"tiers": "evals", "scope": "all"}),
                         gate.Ask(("evals",), gate.ALL))
        self.assertEqual(gate.line_asks("factory verify", {"tiers": "evals"}), gate.Ask((), gate.CHANGED))

    def test_a_line_that_does_not_run_the_runner_asks_nothing(self):
        for line in ("echo factory verify", "factory lenses --answers x", "factory verify 'unclosed",
                     "factory verify --fast", "cd sub && factory verify --tiers gate"):
            with self.subTest(line=line):
                self.assertIsNone(gate.line_asks(line, {}))

    def test_the_retired_flag_runs_as_the_gate_and_is_said_with_what_to_write(self):
        self.assertEqual(gate.line_asks("factory verify --no-tiers", {}), gate.Ask(("gate",), gate.CHANGED))
        self.assertEqual(gate.line_problems("factory verify --no-tiers"),
                         ([], ["`--no-tiers` is retired: write `--tiers gate`"]))

    def test_a_line_code_cannot_read_is_refused_and_one_it_can_has_no_problem(self):
        for line, says in (("factory verify --fast", "`factory verify` has no `--fast`"),
                           ("factory verify && echo done", "has no `&&` `echo` `done`"),
                           ("cd sub && factory verify --tiers gate", "is the action's whole line")):
            with self.subTest(line=line):
                refused, _ = gate.line_problems(line)
                self.assertEqual(len(refused), 1, refused)
                self.assertIn(says, refused[0])
        for line in ("factory verify --tiers gate --scope all", "factory verify --step", "make lint"):
            with self.subTest(line=line):
                self.assertEqual(gate.line_problems(line), ([], []))


class Run(Repo):
    def test_the_told_names_are_the_scope_the_merge_base_and_in_a_step_the_tier(self):
        cfg = self.cfg(f'[verify]\ncommands = []\n\n[[verify.tier]]\nname = "unit"\ncommands = [{json.dumps(TELL)}]\n')
        (self.root / "new.py").write_text("x\n")
        self.assertEqual(self.run_it(cfg, "--tiers", "unit", "--scope", "all")[0], 0)
        told = json.loads((self.root / "told.json").read_text())
        self.assertEqual(told, {"FACTORY_SCOPE": "all", "FACTORY_BASE": self.start, "FACTORY_TIER": None})
        out, env = self.step(tiers="unit")
        with env:
            self.assertEqual(self.run_it(cfg, "--step")[0], 0)
        told = json.loads((self.root / "told.json").read_text())
        self.assertEqual(told, {"FACTORY_SCOPE": "changed", "FACTORY_BASE": self.start, "FACTORY_TIER": "unit"})

    def test_the_record_names_each_failing_test_from_the_report_and_a_stale_report_is_gone(self):
        cfg = self.cfg(f'[verify]\ncommands = ["true"]\n\n[[verify.tier]]\nname = "unit"\n'
                       f'commands = [{json.dumps(WRITE_REPORT)}]\nreport = "out/reports"\n')
        (self.root / "write_report.py").write_text(REPORTER)
        (self.root / "out/reports").mkdir(parents=True)
        (self.root / "out/reports/stale.xml").write_text('<testsuite><testcase classname="old" name="gone"/></testsuite>')
        out, env = self.step(tiers="unit", scope="all")
        with env:
            code, said = self.run_it(cfg, "--step")
        self.assertEqual(code, 1)
        record = (out / gate.KEPT).read_text()
        self.assertIn("- unit, at scope all: did not pass in", record)
        self.assertIn("; 2 tests, 1 failed, 0 skipped (its report kept as unit.report)", record)
        self.assertIn("    - t.Case.test_bad: AssertionError: 1 != 2", record)
        self.assertNotIn("old.gone", record)
        self.assertFalse((self.root / "out/reports/stale.xml").exists())
        self.assertTrue((out / "unit.report" / "t.xml").exists())
        self.assertEqual(said[-2], record)  # the record printed last, before the verdict
        self.assertEqual(said[-1], "FAILS: unit: t.Case.test_bad: AssertionError: 1 != 2")  # it ends on the first failure

    def test_only_the_reports_are_removed_and_kept_and_a_folder_git_tracks_is_refused(self):
        cfg = self.cfg(f'[verify]\ncommands = []\n\n[[verify.tier]]\nname = "unit"\n'
                       f'commands = [{json.dumps(WRITE_REPORT)}]\nreport = "out/reports"\n')
        (self.root / "write_report.py").write_text(REPORTER)
        (self.root / "out/reports").mkdir(parents=True)
        (self.root / "out/reports/notes.txt").write_text("the person's own\n")
        out, env = self.step(tiers="unit", scope="all")
        with env:
            self.assertEqual(self.run_it(cfg, "--step")[0], 1)
        self.assertEqual((self.root / "out/reports/notes.txt").read_text(), "the person's own\n")
        self.assertEqual(sorted(p.name for p in (out / "unit.report").iterdir()), ["t.xml"])
        git(self.root, "add", "out/reports/notes.txt")
        with env:
            code, said = self.run_it(cfg, "--step")
        self.assertEqual(code, 2)
        self.assertIn("its report folder `out/reports` holds files git tracks", said[-1])

    def test_a_wait_for_the_machines_test_slot_says_whom_it_waits_behind_and_is_kept_apart(self):
        from sfactory import atonce

        cfg = self.cfg('[verify]\ncommands = []\n\n[[verify.tier]]\nname = "unit"\ncommands = ["true"]\n')
        out, env = self.step(tiers="unit")
        said: list[str] = []
        holding = atonce.held(gate.SLOT, 1, "run other")
        holding.__enter__()

        def tell(line: str) -> None:  # the slot comes back once the runner says it waits: the wait is ordered, not timed
            said.append(line)
            if "waits for a test slot" in line:
                holding.__exit__(None, None, None)

        with env, mock.patch.dict(os.environ, {"FACTORY_FLOW_RUN": "this"}):
            self.assertEqual(gate.main(["--step"], cfg, tell), 0)
        self.assertIn("unit: waits for a test slot ([at_once] tests = 1), held by run other", said)
        record = (out / gate.KEPT).read_text()
        self.assertIn("  - it waited ", record)
        self.assertIn(" for a test slot first, held by run other", record)

    def test_a_group_whose_tool_wrote_no_report_says_so_and_counts_nothing(self):
        cfg = self.cfg('[verify]\ncommands = []\n\n[[verify.tier]]\nname = "unit"\ncommands = ["true"]\n'
                       'report = "out/reports"\n')
        out, env = self.step(tiers="unit")
        with env:
            self.assertEqual(self.run_it(cfg, "--step")[0], 0)
        record = (out / gate.KEPT).read_text()
        self.assertIn("; its tool wrote no report", record)
        self.assertNotIn("0 tests", record)

    def test_a_failure_stops_its_group_not_the_step_and_the_code_is_the_first_failures(self):
        cfg = self.cfg('[verify]\ncommands = ["exit 3", "touch never"]\n\n[[verify.tier]]\nname = "unit"\n'
                       'commands = ["touch tier-ran"]\n')
        out, env = self.step()
        with env:
            code, said = self.run_it(cfg, "--step")
        self.assertEqual(code, 3)
        self.assertTrue((self.root / "tier-ran").exists())
        self.assertFalse((self.root / "never").exists())
        record = (out / gate.KEPT).read_text()
        self.assertIn("  - `touch never`: not reached, an earlier command did not pass", record)
        self.assertIn("- unit, at scope changed: passed in", record)
        self.assertEqual(said[-1], "FAILS: gate")

    def test_list_says_each_groups_commands_or_why_not_and_runs_nothing(self):
        (self.root / "plugins").mkdir()
        (self.root / "plugins/x.py").write_text("x\n")
        code, said = self.run_it(self.cfg(GROUPS), "--list")
        self.assertEqual(code, 0)
        self.assertEqual(said, ["gate: true", "unit: echo unit-changed",
                                "types: not run: the change touches none of its paths (engine/**)"])

    def test_step_runs_only_in_a_step(self):
        with mock.patch.dict(os.environ, {"FACTORY_OUT": ""}):
            code, said = self.run_it(self.cfg(), "--step")
        self.assertEqual(code, 2)
        self.assertIn("$FACTORY_OUT names its folder", said[0])

    def test_step_reads_the_steps_inputs_and_keeps_the_record(self):
        cfg = self.cfg()
        out, env = self.step(tiers="gate", scope="all")
        with env:
            code, said = self.run_it(cfg, "--step")
        self.assertEqual(code, 0, said)
        self.assertTrue((self.root / "gate-ran").exists())
        self.assertFalse((self.root / "tier-ran").exists())
        record = (out / gate.KEPT).read_text()
        self.assertTrue(record.startswith("Asked: tiers gate, scope all.\n"), record)
        self.assertIn("gate.1.log", record)
        self.assertTrue((out / "gate.1.log").exists())
        self.assertEqual(said[-1], "passes: 1 tier")

    def test_a_step_naming_a_group_the_project_does_not_declare_runs_nothing_for_it_and_says_so(self):
        # a flow the factory ships names `evals`, which a project may not have: by hand the name is refused
        cfg = self.cfg()
        out, env = self.step(tiers="evals")
        with env:
            code, said = self.run_it(cfg, "--step")
        self.assertEqual(code, 0, said)
        self.assertFalse((self.root / "gate-ran").exists())  # never read as `all`
        self.assertIn("- evals: not run: the project declares no tier of that name", (out / gate.KEPT).read_text())
        self.assertEqual(said[-1], "passes: 0 tiers")
        self.assertEqual(self.run_it(cfg, "--tiers", "evals")[0], 2)

    def test_a_project_that_states_no_gate_is_told_to(self):
        code, said = self.run_it(self.cfg('[repo]\ndefault_branch = "main"\n'), "--tiers", "gate")
        self.assertEqual(code, 1)
        self.assertIn("states no [verify] commands", said[0])


class GroupKeys(Repo):
    def test_a_groups_keys_are_read_and_when_left_out_is_every_path(self):
        [tier] = self.cfg('[verify]\ncommands = []\n\n[[verify.tier]]\nname = "unit"\ncommands = ["all"]\n'
                          'changed = "some"\ncost = "paid"\nreport = "dist/reports/"\n').verify_tiers
        self.assertEqual((tier.changed, tier.cost, tier.report, tier.when), ("some", config.PAID, "dist/reports", ["**"]))
        self.assertEqual((tier.at(config.SCOPE_CHANGED), tier.at(config.SCOPE_ALL)), (["some"], ["all"]))
        self.assertEqual(config.Tier("x", ["a", "b"]).at(config.SCOPE_CHANGED), ["a", "b"])  # no `changed`: whole

    def test_each_mistake_is_refused_naming_the_key(self):
        head = '[verify]\ncommands = []\n\n[[verify.tier]]\ncommands = []\n'
        for body, says in (('name = "gate"\n', "`gate` is a word of the runner"),
                           ('name = "all"\n', "`all` is a word of the runner"),
                           ('name = "u"\nreport = "/abs"\n', "report must be a folder in the repo"),
                           ('name = "u"\nreport = "../up"\n', "report must be a folder in the repo"),
                           ('name = "u"\nreport = "."\n', "report must be a folder in the repo"),
                           ('name = "u"\nreport = "./"\n', "report must be a folder in the repo"),
                           ('name = "u"\nreport = ""\n', "report must be a folder in the repo"),
                           ('name = "u"\ncost = "cheap"\n', "cost is free or paid"),
                           ('name = "u"\nchanged = ["x"]\n', "changed must be text"),
                           ('name = "u"\nsometimes = "x"\n', "unknown key sometimes")):
            with self.subTest(says=says), self.assertRaises(config.ConfigError) as caught:
                self.cfg(head + body)
            self.assertIn(says, str(caught.exception))


class RetiredTierKeys(Repo):
    """A project (or a run pinned to an older commit of one) that still says how to run some of a tier's tests."""

    OLD = TOML + 'top = "tests"\naffected = "cd tests && python -m unittest {modules}"\n'

    def test_it_loads_and_the_tier_is_what_it_was_without_them(self):
        self.assertEqual(self.cfg(self.OLD).verify_tiers, self.cfg(TOML).verify_tiers)

    def test_the_check_names_each_once(self):
        warnings = sdlc.check(self.cfg(self.OLD)).warnings
        for key in ("verify.tier.affected", "verify.tier.top"):
            said = [w for w in warnings if f"{key} is no longer read" in w]
            self.assertEqual(len(said), 1, warnings)


if __name__ == "__main__":
    unittest.main()
