"""factory_runtime/testing/binaries.py: the Temporal test servers' executables live in one folder per user and are fetched
once, ahead, so a test (above all one inside an agent's box, which has its own temp folder and no route to the download host)
never downloads."""

from __future__ import annotations

import ast
import asyncio
import os
import re
import stat
import tempfile
import unittest
from importlib import metadata
from pathlib import Path
from unittest import mock

from factory_runtime.testing import binaries, servers

VERSION = metadata.version("temporalio")
KIT = Path(binaries.__file__).resolve().parents[1]  # factory_runtime: what the factory gives to products
PIN = "v1.2.3"  # a consumer's dev server: the CLI release its tests name, as the engine's tests name theirs
OTHER = "v4.5.6"  # another repo on the same machine, pinned to another server


class Folder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"XDG_CACHE_HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)
        self.dev, self.test_server = binaries.expected(PIN)

    def make(self, path: Path, script: str = "#!/bin/sh\nexit 0\n") -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(script)
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return path


class Where(Folder):
    def test_the_folder_is_per_user_under_the_cache_home(self):
        self.assertEqual(binaries.directory(), self.home / "factory-runtime" / "temporal")
        with mock.patch.dict(os.environ, {"XDG_CACHE_HOME": ""}):
            self.assertEqual(binaries.directory(), Path("~/.cache").expanduser() / "factory-runtime" / "temporal")

    def test_the_two_executables_are_named_as_the_sdk_names_them(self):
        self.assertEqual([p.name for p in binaries.expected(PIN)],
                         [f"temporal-{PIN}", f"temporal-test-server-sdk-python-{VERSION}"])
        self.assertEqual([p.name for p in binaries.expected()],  # no version named: the SDK's own `default`
                         [f"temporal-sdk-python-{VERSION}", f"temporal-test-server-sdk-python-{VERSION}"])

    def test_the_dev_server_is_started_at_the_version_its_caller_names_and_the_kit_names_none(self):
        for given, want in ((None, None), (PIN, PIN)):
            with self.subTest(given=given):
                seen = {}

                async def fake(**kwargs):
                    seen.update(kwargs)
                    return mock.Mock()

                async def passthrough(start_it):
                    return await start_it()

                with mock.patch.object(servers.WorkflowEnvironment, "start_local", side_effect=fake), \
                        mock.patch.object(servers, "guarded", passthrough):
                    asyncio.run(servers.local_env(**({"dev_server_download_version": given} if given else {})))
                self.assertEqual(seen.get("dev_server_download_version"), want)  # None: the SDK's own default

    def test_the_kit_has_no_version_of_its_own(self):
        """The factory gives the kit to every product and it reads no product's config: a server version written in it
        would be one consumer's, imposed on the rest."""
        version = re.compile(r"\bv?\d+\.\d+\.\d+\b")
        found = [f"{path.relative_to(KIT.parent)}:{node.lineno} {node.value!r}"
                 for path in sorted(KIT.rglob("*.py"))
                 for node in ast.walk(ast.parse(path.read_text()))
                 if isinstance(node, ast.Constant) and isinstance(node.value, str) and version.search(node.value)]
        self.assertEqual(found, [], "a version is its caller's argument, never a constant of the kit")

    def test_the_test_environments_give_the_sdk_that_folder_and_a_caller_may_choose_another(self):
        for name, start in (("local_env", "start_local"), ("time_skipping_env", "start_time_skipping")):
            for given, want in ((None, str(binaries.directory())), ("/elsewhere", "/elsewhere")):
                with self.subTest(env=name, given=given):
                    seen = {}

                    async def fake(**kwargs):
                        seen.update(kwargs)
                        return mock.Mock()

                    async def passthrough(start_it):
                        return await start_it()

                    with mock.patch.object(servers.WorkflowEnvironment, start, side_effect=fake), \
                            mock.patch.object(servers, "guarded", passthrough):
                        extra = {"download_dest_dir": given} if given else {}
                        asyncio.run(getattr(servers, name)(**extra))
                    self.assertEqual(seen["download_dest_dir"], want)


    def test_a_machine_with_no_folder_yet_gets_it_made_before_the_sdk_is_asked_to_download_into_it(self):
        self.assertFalse(binaries.directory().exists())  # a fresh machine, as CI is
        seen = {}

        async def fake(**kwargs):
            seen["existed"] = Path(kwargs["download_dest_dir"]).is_dir()  # the SDK fails with "No such file" if it is not there
            return mock.Mock()

        async def passthrough(start_it):
            return await start_it()

        with mock.patch.object(servers.WorkflowEnvironment, "start_local", side_effect=fake), \
                mock.patch.object(servers, "guarded", passthrough):
            asyncio.run(servers.local_env())
        self.assertTrue(seen["existed"])


class Check(Folder):
    def test_a_missing_executable_is_named_with_the_command_that_fetches_it(self):
        found = binaries.check(PIN)
        self.assertEqual(len(found), 2)
        self.assertIn(str(self.dev), found[0])
        self.assertIn(f"binaries provision --dev-server {PIN}`", found[0])
        self.assertIn("binaries provision`", binaries.check()[0])  # the SDK's default needs no version named

    def test_present_and_runnable_is_clean(self):
        self.make(self.dev)
        self.make(self.test_server)
        self.assertEqual(binaries.check(PIN), [])
        self.assertEqual(len(binaries.check(OTHER)), 1)  # the probe asks for the version it is given, not one of its own

    def test_present_but_not_runnable_from_here_is_named(self):
        self.make(self.dev)
        self.make(self.test_server)
        with mock.patch.object(binaries.subprocess, "run", side_effect=PermissionError("operation not permitted")):
            found = binaries.check(PIN)
        self.assertEqual(len(found), 2)
        self.assertIn("cannot be run from here", found[0])


class Provision(Folder):
    def started(self, present: list[Path], dev_server: str = PIN):
        """Run provision with a fake SDK: the servers it starts are recorded, and each leaves its executable behind."""
        for path in present:
            self.make(path)
        calls = []
        self.versions = []
        dev = binaries.expected(dev_server)[0]

        def fake(kind: str, path: Path):
            async def start(**kwargs):
                calls.append((kind, kwargs["download_dest_dir"]))
                if kind == "dev":
                    self.versions.append(kwargs["dev_server_download_version"])
                self.make(path)
                env = mock.Mock()
                env.shutdown = mock.AsyncMock()
                return env
            return start

        with mock.patch.object(servers.WorkflowEnvironment, "start_local", side_effect=fake("dev", dev)), \
                mock.patch.object(servers.WorkflowEnvironment, "start_time_skipping", side_effect=fake("test", self.test_server)):
            asyncio.run(binaries.provision(dev_server))
        return calls

    def test_a_machine_that_has_both_starts_nothing(self):
        self.assertEqual(self.started([self.dev, self.test_server]), [])

    def test_only_what_is_missing_is_fetched_into_the_users_folder(self):
        self.assertEqual(self.started([self.dev]), [("test", str(binaries.directory()))])
        self.assertEqual(binaries.check(PIN), [])

    def test_a_fresh_machine_fetches_both_and_the_dev_server_at_the_version_named(self):
        self.assertEqual([k for k, _ in self.started([])], ["dev", "test"])
        self.assertEqual(self.versions, [PIN])
        self.assertEqual([k for k, _ in self.started([], binaries.DEFAULT)], ["dev"])  # the test server is there now
        self.assertEqual(self.versions, [binaries.DEFAULT])

    def test_old_sdk_versions_are_pruned_and_every_pinned_or_current_download_is_kept(self):
        old = [self.make(binaries.directory() / "temporal-sdk-python-0.0.1"),
               self.make(binaries.directory() / "temporal-test-server-sdk-python-0.0.1")]
        kept = [self.make(binaries.directory() / f"temporal-sdk-python-{VERSION}"),  # the SDK's `default`, another caller's
                self.make(binaries.directory() / "temporal-v0.0.1"),  # a pin of a repo this one does not know
                self.make(binaries.directory() / "temporal-notes.txt")]  # not a download: never touched
        self.started([self.dev, self.test_server])
        self.assertEqual([p.exists() for p in old], [False, False])
        self.assertEqual([p.exists() for p in kept], [True, True, True])
        self.assertTrue(self.dev.exists() and self.test_server.exists())

    def test_a_second_consumer_pinned_to_another_version_keeps_its_executable_and_its_probe(self):
        theirs = binaries.expected(OTHER)
        for path in theirs:
            self.make(path)
        self.assertEqual(binaries.check(OTHER), [])
        self.started([])  # the engine's provision, at its own pin
        self.assertTrue(theirs[0].exists())
        self.assertEqual(binaries.check(OTHER), [])
        self.assertEqual(binaries.check(PIN), [])

    def test_main_checks_and_provisions_and_says_what_is_wrong(self):
        self.assertEqual(binaries.main(["check", "--dev-server", PIN]), 1)
        self.assertEqual(binaries.main(["nonsense"]), 2)
        self.assertEqual(binaries.main(["check", "--dev-server", ""]), 2)
        self.make(self.dev)
        self.make(self.test_server)
        self.assertEqual(binaries.main(["check", "--dev-server", PIN]), 0)
        self.assertEqual(binaries.main(["check"]), 1)  # the SDK's default dev server is another file


if __name__ == "__main__":
    unittest.main()
