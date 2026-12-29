"""The Temporal SDK and server the engine runs on are pinned exactly: what a run waits on (Updates, Activity pause,
continue-as-new onto the current build, the visibility attributes the health read lists) is what these versions do, so
neither moves without a reviewed change that runs the tests against them. Those tests start the dev server at the CLI
version the compose file pins beside the server's tag (`x-dev-server`, through tests/devserver.py): the SDK can name a
CLI version, never the server's, so test_flow_wait's
`Pauses.test_these_tests_run_on_the_pinned_server_which_lists_a_paused_step_by_its_pause_info` fails when the server
that CLI embeds is not the compose tag below; here the CLI pin is held to an exact release, read once or refused."""

from __future__ import annotations

import contextlib
import io
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests import devserver

ENGINE = Path(__file__).resolve().parents[1]
SERVER_IMAGES = ("temporalio/server", "temporalio/admin-tools")  # the server and the tools that set up its schema


class Pins(unittest.TestCase):
    def test_the_sdk_is_pinned_with_an_exact_version(self):
        lines = [line.split("#")[0].strip() for line in (ENGINE / "requirements.lock").read_text().splitlines()]
        [pin] = [line for line in lines if re.match(r"temporalio\b", line)]
        self.assertRegex(pin, r"^temporalio==\d+\.\d+\.\d+$")

    def test_the_server_and_its_admin_tools_are_exact_tags_and_the_same_version(self):
        text = (ENGINE / "infra" / "docker-compose.yml").read_text()
        tags = {image: set(re.findall(rf"image:\s*{re.escape(image)}:(\S+)", text)) for image in SERVER_IMAGES}
        for image, found in tags.items():
            self.assertTrue(found, f"{image} is not in the compose file")
            for tag in found:
                self.assertRegex(tag, r"^\d+\.\d+\.\d+$", f"{image}:{tag} is not an exact version")
        self.assertEqual(len(set().union(*tags.values())), 1, tags)  # the schema tools match the server they set up

    def test_the_tests_dev_server_is_an_exact_cli_release(self):
        self.assertRegex(devserver.pinned(), r"^v\d+\.\d+\.\d+$")  # never `default` or `latest`, which move


class DevServerPin(unittest.TestCase):
    def test_a_compose_file_without_exactly_one_pin_is_refused_never_guessed(self):
        for text in ("services: {}\n", "x-dev-server: v1.2.3\nx-dev-server: v1.2.4\n"):
            with self.subTest(text=text), tempfile.TemporaryDirectory() as tmp:
                compose = Path(tmp) / "docker-compose.yml"
                compose.write_text(text)
                with mock.patch.object(devserver, "COMPOSE", compose), \
                        self.assertRaisesRegex(RuntimeError, "must pin the tests' dev server once"):
                    devserver.pinned()

    def test_the_command_takes_provision_or_check_and_says_its_usage_otherwise(self):
        for argv in ([], ["fetch"], ["check", "--dev-server", "v9.9.9"]):
            with self.subTest(argv=argv), mock.patch.object(devserver.binaries, "main") as kit:
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    self.assertEqual(devserver.main(argv), 2)
                self.assertIn("usage: python -m tests.devserver provision | check", err.getvalue())
                kit.assert_not_called()
        with mock.patch.object(devserver.binaries, "main", return_value=0) as kit:
            self.assertEqual(devserver.main(["check"]), 0)
        kit.assert_called_once_with(["check", "--dev-server", devserver.pinned()])


if __name__ == "__main__":
    unittest.main()
