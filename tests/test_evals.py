"""The factory plugin's eval cases (plugins/factory/evals/, run by `claude plugin eval`) and the test tier that runs them.
The cases are paid runs of a real agent, so this reads them and runs none: each is a case the command can load, names a
skill the plugin has and, when that skill is a flow step's, asks for the step's result in the words of
agentresult.SCHEMA and grades it; and the `evals`
tier of this repo's .factory.toml selects them for a change to a skill, a flow or a block, and spends nothing in CI.
Run: python3 -m unittest discover -s tests -p 'test_evals.py'"""

import os
import re
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

import isolation  # noqa: F401,E402 — the user's state is never touched (tests/isolation.py)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins" / "factory"))

from sfactory import agentresult, config  # noqa: E402

PLUGIN = ROOT / "plugins" / "factory"
EVALS = PLUGIN / "evals"
PROMPT_KEYS = {"schema_version", "name", "description", "tags", "plugins", "runs", "expected_outcome", "model",
               "max_turns", "timeout_seconds", "allowed_tools", "disallowed_tools", "append_system_prompt", "env"}
GRADER_TYPES = {"regex", "tool_order", "tool_used", "file_exists", "llm", "baseline"}


def frontmatter(path: Path) -> tuple[dict[str, str], str]:
    """(top-level key -> its raw value, the body) of a Markdown file with `---` frontmatter."""
    text = path.read_text()
    found = re.match(r"---\n(.*?)\n---\n?(.*)", text, re.S)
    if not found:
        raise AssertionError(f"{path}: no frontmatter")
    keys = dict(re.findall(r"^([a-z_]+):\s*(.*)$", found[1], re.M))
    return keys, found[2]


def cases() -> list[Path]:
    return sorted(p.parent for p in EVALS.glob("*/prompt.md"))


def tag_problems(prompt: Path, skills: set[str]) -> list[str]:
    """What is wrong with a case's `skill:` tags (evals/README.md): the skill its prompt calls is not among them, or one
    names no skill of the plugin."""
    keys, body = frontmatter(prompt)
    tags = re.findall(r"skill:([a-z-]+)", keys.get("tags", ""))
    called = re.match(r"/factory:([a-z-]+)", body.strip())
    problems = [] if called and called[1] in tags else [
        "tag the case with the skill its prompt calls: skill:<name> (evals/README.md)"]
    return problems + [f"skill:{t} names no skill the plugin has" for t in sorted(set(tags) - skills)]


def step_skills() -> set[str]:
    """The skills a flow step runs: each one some shipped block names as its `skill`. A step ends with a result the
    engine reads; any other skill (a lens, run as a subagent of a review) answers its caller in its own way."""
    blocks = (tomllib.loads(p.read_text()) for p in (PLUGIN / "sdlc" / "blocks").glob("*.toml"))
    return {b["skill"] for b in blocks if b.get("skill")}


def words(text: str) -> str:
    return " ".join(text.replace("''", "'").split())


class TheCases(unittest.TestCase):
    def test_there_are_cases_and_both_answers_are_asked_for(self):
        found = cases()
        self.assertTrue(found, "the suite holds at least one case")
        tags = {c.name: frontmatter(c / "prompt.md")[0].get("tags", "") for c in found}
        self.assertTrue(any("done" in t for t in tags.values()), tags)
        self.assertTrue(any("blocked" in t for t in tags.values()), tags)

    def test_each_case_loads_and_runs_a_skill_the_plugin_has(self):
        skills = {p.parent.name for p in (PLUGIN / "skills").glob("*/SKILL.md")}
        for case in cases():
            with self.subTest(case.name):
                keys, body = frontmatter(case / "prompt.md")
                self.assertLessEqual(set(keys), PROMPT_KEYS)
                said = re.match(r"/factory:([a-z-]+)", body.strip())
                self.assertTrue(said, "the prompt starts with the skill's command, as a flow step's does")
                self.assertIn(said[1], skills)
                scaffold = re.search(r"scaffold_script:\s*(\S+)", (case / "case.yaml").read_text())
                self.assertTrue(scaffold and (case / scaffold[1]).is_file())

    def test_each_case_is_tagged_with_the_skills_it_reads(self):
        skills = {p.parent.name for p in (PLUGIN / "skills").glob("*/SKILL.md")}
        for case in cases():
            with self.subTest(case.name):
                self.assertEqual(tag_problems(case / "prompt.md", skills), [])

    def test_a_case_without_the_tag_of_the_skill_it_calls_is_refused(self):
        skills = {p.parent.name for p in (PLUGIN / "skills").glob("*/SKILL.md")}
        with tempfile.TemporaryDirectory() as tmp:
            prompt = Path(tmp) / "prompt.md"
            prompt.write_text("---\ndescription: 'a new case'\ntags: [done]\n---\n/factory:quick-change 41\n")
            self.assertEqual(tag_problems(prompt, skills),
                             ["tag the case with the skill its prompt calls: skill:<name> (evals/README.md)"])
            prompt.write_text("---\ndescription: 'a new case'\ntags: [done, skill:quick-change, skill:no-such]\n---\n"
                              "/factory:quick-change 41\n")
            self.assertEqual(tag_problems(prompt, skills), ["skill:no-such names no skill the plugin has"])

    def test_each_case_of_a_steps_skill_asks_for_the_result_in_the_schemas_words_and_grades_it(self):
        props = agentresult.SCHEMA["properties"]
        steps = step_skills()
        self.assertTrue(steps, "the shipped blocks name the skills their steps run")
        for case in cases():
            with self.subTest(case.name):
                keys, body = frontmatter(case / "prompt.md")
                if re.match(r"/factory:([a-z-]+)", body.strip())[1] not in steps:
                    continue
                told = words(keys.get("append_system_prompt", ""))
                for said in (props["status"]["description"], props["question"]["description"]):
                    self.assertIn(words(said), told)
                graders = {p.stem: frontmatter(p)[0] for p in (case / "graders").glob("*.md")}
                self.assertTrue(all(g.get("type") in GRADER_TYPES for g in graders.values()), graders)
                self.assertFalse([n for n, g in graders.items() if g["type"] in ("llm", "baseline")],
                                 "graders that call a judge cost more; these are all free")
                tag = "done" if "done" in keys.get("tags", "") else "blocked"
                self.assertIn(f"result-{tag}", graders)

    def test_a_case_of_a_skill_no_step_runs_asks_for_no_step_result(self):
        """A lens is a review's subagent: it ends with its `Looked at:` line, and no flow reads a result from it. Asked
        for a step's result as well, it has two last lines to write and drops one of them about one run in five (27
        Dec: 3 of 16 runs), which fails the case on a contract the skill does not have."""
        steps = step_skills()
        asked = []
        for case in cases():
            keys, body = frontmatter(case / "prompt.md")
            if re.match(r"/factory:([a-z-]+)", body.strip())[1] in steps:
                continue
            asked.append(case.name)
            with self.subTest(case.name):
                self.assertNotIn("append_system_prompt", keys)
                self.assertFalse(re.search(r"\b(done|blocked)\b", keys.get("tags", "")), keys.get("tags"))
                self.assertFalse(sorted(p.name for p in (case / "graders").glob("result-*.md")))
        self.assertTrue(asked, "the suite holds a case of a lens")

    def test_a_practice_lens_case_is_given_what_the_practices_command_prints(self):
        """A lens in a real review runs `factory practices show <practice>` and reads all it prints: the digest and the
        design checks, which say which breach is blocking. A case grants no Bash, so its scaffold writes that output,
        by the same code, and the prompt names the file. Left to find the practice's files itself the lens read the
        checks in 6 of 16 runs, and judged the severity wrong in 6 of the other 10 (27 Dec)."""
        shown = "factory-practices-show-principles.txt"
        for case in cases():
            keys, body = frontmatter(case / "prompt.md")
            if not body.strip().startswith("/factory:lens-practice"):
                continue
            with self.subTest(case.name), tempfile.TemporaryDirectory() as tmp:
                self.assertIn(f"`{shown}`", body)
                done = subprocess.run(["sh", str(case / "scaffold.sh")], cwd=tmp, capture_output=True, text=True)
                self.assertEqual(done.returncode, 0, done.stderr)
                printed = subprocess.run(["sh", str(PLUGIN / "launch"), "sfactory", "practices", "show", "principles"],
                                         cwd=tmp, env={**os.environ, "FACTORY_CODE": str(PLUGIN)},
                                         capture_output=True, text=True, check=True).stdout
                self.assertEqual((Path(tmp) / shown).read_text(), printed)
                self.assertIn("## Design checks", printed)
                self.assertIn("principles.no-magic-values", printed)
                tracked = subprocess.run(["git", "ls-files"], cwd=tmp, capture_output=True, text=True).stdout.split()
                self.assertIn(shown, tracked)  # part of the repo the lens starts on, as the design is

    def test_the_result_graders_read_what_the_engine_reads(self):
        done = frontmatter(next(EVALS.glob("*/graders/result-done.md")))[0]["pattern"].strip("'")
        blocked = frontmatter(next(EVALS.glob("*/graders/result-blocked.md")))[0]["pattern"].strip("'").replace("''", "'")
        last = lambda text: agentresult.FORMATS["text"](text).answer  # noqa: E731
        for text, pattern, want in (
                ('All set.\n{"status": "done"}', done, "done"),
                ('I cannot tell.\n{"status": "blocked", "question": "Which table is the source of revenue?"}', blocked, "blocked")):
            self.assertTrue(re.search(pattern, text), text)
            self.assertEqual(last(text).status, want)
        self.assertFalse(re.search(blocked, '{"status": "blocked", "question": ""}'))  # the engine refuses it too
        self.assertIsNone(last('{"status": "blocked", "question": ""}'))

    def test_the_magic_value_graders_tell_a_finding_from_a_clean_report(self):
        def pattern(case: str, grader: str) -> str:
            raw = frontmatter(EVALS / case / "graders" / f"{grader}.md")[0]["pattern"]
            return raw.strip("'").replace("''", "'")
        flagged = pattern("magic-value-design-with-a-poll-is-blocking", "verdicts")
        clean = pattern("magic-value-design-waiting-on-an-event-is-clean", "verdicts")
        reported = pattern("magic-value-design-waiting-on-an-event-is-clean", "lens-reported")
        finding = ("Looked at: docs/designs/9-resume-failed-runs/design.md against the principles practice.\n"
                   "- [blocking] docs/designs/9-resume-failed-runs/design.md: principles.no-magic-values: a poll every "
                   "10 minutes stands in for the run.failed event\n"
                   '{"status": "done"}')
        minor = ("Looked at: the design.\n- [minor] docs/designs/9-resume-failed-runs/design.md: "
                 "principles.no-magic-values: the cause is not named\n{\"status\": \"done\"}")
        quiet = 'No findings.\n\nLooked at: docs/designs/9-resume-failed-runs/design.md, docs/flows/\n{"status": "done"}'
        silent = 'No findings.\n{"status": "done"}'
        # a finding is of the rule its line names as its rule id (`- [severity] <place>: <rule id>: ...`), not of a
        # rule its place or its words mention: both lines below were real answers of 27 Dec, on the clean design
        named_in_place = ("- [major] Principles (one-owner, no-magic-values, code-over-agent): principles.one-owner: "
                          "the run log is not said to record resume attempts\n\nLooked at: the design.")
        place_is_the_answer = ("- [major] Technical Design / principles.no-magic-values: principles.one-owner: what the "
                               "run log holds is not said\n\nLooked at: the design.")
        other_rule_blocks = ("- [blocking] Technical Design: principles.generic: it names a project; see also "
                             "principles.no-magic-values\n\nLooked at: the design.")
        quoted_place = ("- [blocking] Technical Design, \"every 10 minutes (`RETRY_EVERY = 600`)\": "
                        "principles.no-magic-values: a poll stands in for the event\n\nLooked at: the design.")
        no_place = "- [minor] principles.no-magic-values: what counts as the same cause is not said\n\nLooked at: the design."
        # a minor is a nit, and never sends a design back: the clean design fails on a blocking finding of any rule
        # or a major one of this rule (a reviewer files some nit under this rule's id about one run in ten)
        major = ("- [major] Technical Design: principles.no-magic-values: the retry limit is chosen with no reason\n\n"
                 "Looked at: the design.")
        # regex graders run as JavaScript regexes with no flags; these patterns mean the same under Python's re
        for text, matches in ((finding, (flagged, reported)), (minor, (clean, reported)), (major, (reported,)),
                              (quiet, (clean, reported)), (silent, (clean,)),
                              (named_in_place, (clean, reported)), (place_is_the_answer, (clean, reported)),
                              (other_rule_blocks, (reported,)), (quoted_place, (flagged, reported)),
                              (no_place, (clean, reported))):
            with self.subTest(text):
                for each in (flagged, clean, reported):
                    self.assertEqual(bool(re.search(each, text)), each in matches, each)


class TheTier(unittest.TestCase):
    def setUp(self):
        self.cfg = config.load(ROOT)
        self.tier = next((t for t in self.cfg.verify_tiers if t.name == "evals"), None)
        self.assertIsNotNone(self.tier, "this repo declares an `evals` tier")

    def names(self, *paths: str) -> list[str]:
        return [t.name for t in config.tiers_for(self.cfg, list(paths))]

    def test_a_change_to_what_its_cases_read_runs_the_evals(self):  # as the selection reads them (sfactory/evalselect.py)
        for path in ("plugins/factory/skills/quick-change/SKILL.md", "plugins/factory/evals/x/prompt.md",
                     "plugins/factory/evals/README.md", "plugins/factory/sfactory/agentresult.py"):
            with self.subTest(path):
                self.assertIn("evals", self.names(path))

    def test_a_change_elsewhere_does_not(self):  # a flow or a block is read by no case
        for path in ("engine/engine/ops.py", "plugins/factory/sfactory/flow.py", "docs/factory-toml.md",
                     "plugins/factory/sdlc/flows/quick-change.json", "plugins/factory/sdlc/blocks/quick-change.toml"):
            with self.subTest(path):
                self.assertNotIn("evals", self.names(path))

    def test_it_runs_the_plugins_suite_and_spends_nothing_in_ci(self):
        [command] = self.tier.commands
        self.assertRegex(command, r"^test -n \"\$CI\" \|\| PYTHONPATH=plugins/factory python3 -m sfactory evals run -- "
                                  r"claude plugin eval plugins/factory ")
        for flag in ("--max-cost-usd", "--no-publish", "--trust-plugin", "--scaffold"):
            self.assertIn(flag, command)


if __name__ == "__main__":
    unittest.main()
