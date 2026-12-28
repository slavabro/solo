"""The images a start carries (engine/attachments.py), unit tier: what is accepted (by the bytes' signature), how a
value and the CLI's files are read, the names they are kept under, what the run's record says of them, where the run
keeps them, and the room a start has for them under the server's payload limit."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from factory_runtime.temporal import TemporalSettings

from engine import attachments
from engine.factory import outputs
from engine.models import FlowInput, FlowRef, Image

# the smallest heads each accepted type is told by, and a body after them
PNG = b"\x89PNG\r\n\x1a\n" + b"p" * 40
JPEG = b"\xff\xd8\xff\xe0" + b"j" * 40
GIF = b"GIF89a" + b"g" * 40
WEBP = b"RIFF" + (44).to_bytes(4, "little") + b"WEBPVP8 " + b"w" * 32
WAV = b"RIFF" + (44).to_bytes(4, "little") + b"WAVEfmt " + b"a" * 32  # a RIFF that is not an image


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


def value(*items: tuple[str, bytes]) -> str:
    return json.dumps([{"name": n, "data": b64(raw)} for n, raw in items])


def image(name: str, raw: bytes = PNG) -> Image:
    return Image(name=name, type=attachments.kind_of(raw), data=b64(raw))


def start(**over: object) -> FlowInput:
    base: dict[str, object] = dict(ref=FlowRef(repo="/r", project_id="o/r", process="task-intake"), target="project",
                                   trigger="manual", data={"action": "task.capture", "ask": "match this screen"})
    return FlowInput(**{**base, **over})  # type: ignore[arg-type]


class Accepted(unittest.TestCase):
    def test_each_type_is_told_by_its_bytes_and_anything_else_is_refused(self):
        for raw, kind in ((PNG, "image/png"), (JPEG, "image/jpeg"), (GIF, "image/gif"), (WEBP, "image/webp")):
            self.assertEqual(attachments.kind_of(raw), kind)
            [got] = attachments.parse(value(("x", raw)))
            self.assertEqual(got.type, kind)
        for raw in (WAV, b"plain words", b""):
            self.assertEqual(attachments.kind_of(raw), "")
        with self.assertRaises(ValueError) as caught:
            attachments.parse(value(("sound.webp", WAV)))
        self.assertIn("sound.webp: only PNG, JPEG, GIF and WebP", str(caught.exception))

    def test_the_bytes_say_the_type_not_the_name(self):
        [got] = attachments.parse(value(("shot.jpg", PNG)))
        self.assertEqual((got.name, got.type, got.data), ("shot.jpg", "image/png", b64(PNG)))

    def test_a_bad_value_is_refused_in_words(self):
        for bad, said in (("not json", "not a list"), ('{"name": "a"}', "not a list"),
                          ('[{"name": "a"}]', "needs a name and its data"), ("[3]", "needs a name and its data"),
                          (json.dumps([{"name": "a.png", "data": "***"}]), "a.png: its data is not base64")):
            with self.assertRaises(ValueError) as caught:
                attachments.parse(bad)
            self.assertIn(said, str(caught.exception), bad)
        self.assertEqual(attachments.parse("  "), [])

    def test_one_bad_image_refuses_the_whole_value_naming_it(self):
        with self.assertRaises(ValueError) as caught:
            attachments.parse(value(("good.png", PNG), ("notes.txt", b"plain words")))
        self.assertIn("notes.txt", str(caught.exception))
        self.assertNotIn("good.png", str(caught.exception))

    def test_a_name_is_kept_without_its_folders(self):
        [got] = attachments.parse(value(("../../etc/shot.png", PNG)))
        self.assertEqual(got.name, "shot.png")

    def test_a_name_that_would_be_hidden_empty_or_hold_control_characters_is_made_safe(self):
        for given, kept in ((".png", "image.png"), ("", "image"), ("  ", "image"), ("a\x00b\nc.png", "abc.png"),
                            ("C:\\shots\\win.png", "win.png")):
            [got] = attachments.parse(value((given, PNG)))
            self.assertEqual(got.name, kept, repr(given))


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        env = mock.patch.dict(os.environ, {"FACTORY_ENGINE_STATE": str(self.base / "state")})
        env.start()
        self.addCleanup(env.stop)

    def test_the_cli_reads_files_into_the_value_and_refuses_one_it_cannot_read_naming_it(self):
        shot = self.base / "shot.jpg"
        shot.write_bytes(PNG)  # a PNG under a .jpg name
        [got] = attachments.parse(attachments.from_files([str(shot)]))
        self.assertEqual((got.name, got.type, base64.b64decode(got.data)), ("shot.jpg", "image/png", PNG))
        gone = str(self.base / "gone.png")
        with self.assertRaises(ValueError) as caught:
            attachments.from_files([str(shot), gone])
        self.assertIn(gone, str(caught.exception))

    def test_names_are_distinct_on_a_case_insensitive_disk_and_carry_their_types_suffix(self):
        for given in (["shot.png", "shot.png", "shot-2.png"], ["Shot.PNG", "shot.png"], ["a.png", "a.png", "a.png"],
                      ["", "x"], ["photo.jpg", "photo.jpg"]):
            images = [image(n) for n in given]
            made = attachments.names(images, 255)
            self.assertEqual(len(made), len(images), given)
            self.assertEqual(len({m.casefold() for m in made}), len(made), made)
            self.assertTrue(all(m.endswith(".png") for m in made), made)  # every image here is a PNG
        self.assertEqual(attachments.names([image("photo.jpg", GIF)], 255), ["photo.gif"])
        self.assertEqual(attachments.names([image(".png")], 255), ["image.png"])  # never a hidden file

    def test_a_long_name_is_cut_to_the_disks_limit_leaving_room_for_the_suffix_and_the_counter(self):
        long = "é" * 200 + ".png"  # 400 bytes of stem in UTF-8: over any file-name limit
        images = [image(long), image(long), image(long, GIF)]
        made = attachments.names(images, 255)
        self.assertEqual(len({m.casefold() for m in made}), 3, made)
        self.assertTrue(all(len(m.encode()) <= 255 for m in made), [len(m.encode()) for m in made])
        self.assertEqual([m.rsplit(".", 1)[1] for m in made], ["png", "png", "gif"])
        attachments.keep("r-long", images)  # the disk takes every name `keep` makes
        self.assertEqual(len(list(outputs.given_images("r-long").iterdir())), 3)

    def test_the_run_keeps_one_file_per_image_in_its_own_folder_and_none_when_given_none(self):
        images = [image("shot.png", PNG), image("Shot.PNG", PNG), image("shot-2.png", JPEG)]
        attachments.keep("r-1", images)
        folder = outputs.given_images("r-1")
        kept = sorted(folder.iterdir())
        self.assertEqual(len(kept), len(images))
        self.assertEqual(sorted(f.read_bytes() for f in kept), sorted([PNG, PNG, JPEG]))
        self.assertTrue(folder.is_relative_to(outputs.root() / "r-1"))
        attachments.keep("r-2", [])
        self.assertFalse(outputs.given("r-2").exists())

    def test_the_record_says_names_types_and_sizes_never_the_bytes(self):
        images = [image("shot.png", PNG), image("photo.jpg", JPEG)]
        said = attachments.summary(images)
        self.assertEqual(json.loads(said), [{"name": "shot.png", "type": "image/png", "size": len(PNG)},
                                            {"name": "photo.jpg", "type": "image/jpeg", "size": len(JPEG)}])
        self.assertNotIn(b64(PNG), said)


class Room(unittest.TestCase):
    def test_the_room_is_the_servers_error_size_less_the_start_without_images(self):
        big = 10 ** 7
        rest = big - attachments.room(start(), TemporalSettings(task_queue="q", error_bytes=big))
        self.assertGreater(rest, 0)
        for error, room in ((rest, 0), (max(1, rest - 1), 0), (1, 0), (rest + 1000, 1000)):
            self.assertEqual(attachments.room(start(), TemporalSettings(task_queue="q", error_bytes=error)), room,
                             error)
        settings = TemporalSettings(task_queue="q", error_bytes=rest + 1000)
        self.assertEqual(attachments.room(start(images=[image("a.png")]), settings), 1000)  # images are not counted
        longer = start(data={"action": "task.capture", "ask": "match this screen" + "!" * 100})
        self.assertEqual(attachments.room(longer, settings), 900)  # the words take their room

    def test_a_start_over_the_servers_error_size_is_measured_as_the_client_sends_it(self):
        with_images = start(images=[image("a.png")])
        self.assertGreater(asyncio.run(attachments.over(with_images, TemporalSettings(task_queue="q", error_bytes=10))),
                           0)
        self.assertLessEqual(asyncio.run(attachments.over(with_images, TemporalSettings(task_queue="q"))), 0)

    def test_the_refusal_names_the_largest_image_and_the_room_as_a_file_size(self):
        images = [image("small.png", PNG), image("Screenshot 09.14.png", PNG + b"x" * 300)]
        # 2,000,000 bytes of base64 hold 2,000,000 * 3 // 4 = 1,500,000 raw bytes; / 1,048,576 = 1.43 → "1.4 MB"
        said = attachments.too_big(images, 2_000_000)
        self.assertEqual(said, "Screenshot 09.14.png does not fit: the images may be about 1.4 MB in all, with the "
                               "words. Use a smaller or cropped image.")

    def test_the_screens_words_are_these_with_the_name_left_for_its_script(self):
        words = attachments.words(2_000_000)
        self.assertEqual(words.room, "1.4 MB")
        self.assertEqual(words.too_big.replace("{name}", "big.png"),
                         attachments.too_big([image("big.png")], 2_000_000))
        with self.assertRaises(ValueError) as caught:
            attachments.parse(value(("notes.txt", b"plain words")))
        self.assertEqual(words.wrong_type.replace("{name}", "notes.txt"), f"{caught.exception}.")


if __name__ == "__main__":
    unittest.main()
